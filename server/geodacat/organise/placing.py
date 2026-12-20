"""Places that users give to data which does not say where it is. Only the catalogue changes.

Either a coordinate system, which makes sense of the coordinates in the file, or an area drawn on
the map. The scanned place stays known and comes back when the user's place is removed.
"""

import json
import sqlite3
from collections import Counter
from functools import lru_cache
from typing import Any

import shapely
from pydantic import BaseModel
from pyproj.database import query_crs_info
from pyproj.enums import PJType
from shapely.geometry import Polygon

from geodacat.catalog import footprints
from geodacat.errors import Refused
from geodacat.geometry import place, reference, split_at_meridian
from geodacat.ids import now

Point = tuple[float, float]
MOST_CORNERS = 500
COMMON = ("EPSG:4326", "EPSG:3857")
NEAR = 3.0  # degrees


class CoordinateSystem(BaseModel):
    code: str
    name: str
    near: bool = False  # puts the data close to others from the same source


def native_corners(facts: dict[str, Any], width: int | None, height: int | None) -> list[Point]:
    """The corners in the coordinates of the file, as far as it has any."""
    if (turn := facts.get("transform")) and width and height:
        x, across, skew_x, y, skew_y, down = turn
        return [
            (x + c * across + r * skew_x, y + c * skew_y + r * down)
            for c, r in ((0, 0), (width, 0), (width, height), (0, height))
        ]
    if extent := facts.get("extent"):
        west, south, east, north = extent
        return [(west, south), (east, south), (east, north), (west, north)]
    return []


def put(
    db: sqlite3.Connection, datasets: list[int], crs: str | None, ring: list[Point] | None
) -> int:
    """Gives datasets a place, or takes the own one away when both are None. Those that state a
    place themselves are left alone. Returns how many changed."""
    if ring is not None:
        check_ring(ring)
    name = None
    if crs is not None:
        ref = reference(crs)
        if ref is None:
            raise Refused(f"{crs} is not a coordinate system on Earth.")
        name = ref.name
    changed = 0
    for row in db.execute(
        """SELECT d.id, d.facts, d.width, d.height, d.position, o.dataset_id AS has_own
           FROM json_each(?) j JOIN dataset d ON d.id = j.value
           LEFT JOIN own_place o ON o.dataset_id = d.id""",
        (json.dumps(datasets),),
    ).fetchall():
        if crs is None and ring is None:
            if row["has_own"]:
                db.execute("DELETE FROM own_place WHERE dataset_id = ?", (row["id"],))
                apply(db, row["id"])
                changed += 1
            continue
        if row["position"] == "located" or row["position"] == "none":
            continue
        status = "located"
        if crs is not None:
            corners = native_corners(json.loads(row["facts"]), row["width"], row["height"])
            found = place(corners, crs)
            if found.shape is None:
                continue  # there are no coordinates that the system could make sense of
            status = "located" if found.status == "placed" else "doubtful"
        db.execute(
            """INSERT INTO own_place (dataset_id, crs, crs_name, ring, position, changed_at)
               VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (dataset_id) DO UPDATE SET
                 crs = excluded.crs, crs_name = excluded.crs_name, ring = excluded.ring,
                 position = excluded.position, changed_at = excluded.changed_at""",
            (row["id"], crs, name, json.dumps(ring) if ring else None, status, now()),
        )
        apply(db, row["id"])
        changed += 1
    return changed


def check_ring(ring: list[Point]) -> None:
    if not 3 <= len(ring) <= MOST_CORNERS:
        raise Refused("An area needs at least three corners.")
    shape = Polygon(ring)
    if not shape.is_valid or shape.area == 0 or any(abs(y) > 90 or abs(x) > 540 for x, y in ring):
        raise Refused("This area crosses itself or has no extent.")


def apply(db: sqlite3.Connection, dataset_id: int) -> None:
    """Brings the footprint in step with the place that counts. Call it whenever the own place or
    the scanned facts change."""
    row = db.execute(
        """SELECT d.facts, d.width, d.height, d.crs_code, d.crs_wkt, o.crs, o.ring,
                  o.dataset_id AS has_own
           FROM dataset d LEFT JOIN own_place o ON o.dataset_id = d.id WHERE d.id = ?""",
        (dataset_id,),
    ).fetchone()
    if row is None:
        return
    if row["ring"]:
        shape = split_at_meridian(Polygon(json.loads(row["ring"])))
    else:
        corners = native_corners(json.loads(row["facts"]), row["width"], row["height"])
        found = place(corners, row["crs"] or row["crs_code"] or row["crs_wkt"])
        shape = found.shape
    footprints.store(db, dataset_id, shape)
    db.execute("UPDATE dataset SET outlined = 0 WHERE id = ?", (dataset_id,))
    # Drawn again, because the outline and the place of the picture on the map depend on it.
    db.execute(
        "UPDATE preview SET state = 'waiting', attempts = 0, corners = NULL WHERE dataset_id = ?",
        (dataset_id,),
    )


def after_scan(db: sqlite3.Connection, dataset_id: int) -> None:
    """A scan has just stored the scanned place. The user's place takes it back."""
    own = db.execute("SELECT 1 FROM own_place WHERE dataset_id = ?", (dataset_id,)).fetchone()
    if own:
        apply(db, dataset_id)


# ---------- help with choosing ----------


@lru_cache(maxsize=1)
def all_systems() -> list[tuple[str, str, str]]:
    kinds = [PJType.PROJECTED_CRS, PJType.GEOGRAPHIC_2D_CRS]
    found = query_crs_info(auth_name="EPSG", pj_types=kinds, allow_deprecated=False)
    return [(f"EPSG:{c.code}", c.name, f"{c.code} {c.name}".lower()) for c in found]


def search(text: str, limit: int = 30) -> list[CoordinateSystem]:
    """By code or by words of the name, shorter names first."""
    words = text.lower().replace("epsg:", " ").split()
    if not words:
        return []
    hits = [(code, name) for code, name, all_ in all_systems() if all(w in all_ for w in words)]
    exact = " ".join(words)
    hits.sort(key=lambda hit: (hit[0] != f"EPSG:{exact}", len(hit[1]), hit[1]))
    return [CoordinateSystem(code=code, name=name) for code, name in hits[:limit]]


def suggest(db: sqlite3.Connection, dataset_id: int, limit: int = 6) -> list[CoordinateSystem]:
    """Systems that this catalogue uses and that make sense of the coordinates. Those that put the
    data beside its neighbours on disk come first."""
    row = db.execute(
        """SELECT d.facts, d.width, d.height, a.source_id, a.folder_id FROM dataset d
           JOIN asset a ON a.id = d.asset_id WHERE d.id = ?""",
        (dataset_id,),
    ).fetchone()
    corners = native_corners(json.loads(row["facts"]), row["width"], row["height"]) if row else []
    if not corners:
        return []
    used: Counter[str] = Counter()
    for code, number in db.execute(
        "SELECT crs_code, count(*) FROM dataset WHERE crs_code IS NOT NULL GROUP BY 1"
    ):
        used[code] = number
    around = db.execute(
        """SELECT min(west), min(south), max(east), max(north) FROM (
             SELECT f.west, f.south, f.east, f.north FROM footprint_part f
             JOIN dataset d ON d.id = f.dataset_id JOIN asset a ON a.id = d.asset_id
             WHERE a.source_id = ? AND f.area < 400 ORDER BY a.folder_id <> ? LIMIT 300)""",
        (row["source_id"], row["folder_id"]),
    ).fetchone()
    known = [code for code, _ in used.most_common(60)]
    zones = [f"EPSG:{base + zone}" for base in (32600, 25800) for zone in range(28, 39)]
    found = []
    for code in dict.fromkeys([*known, *COMMON, *zones]):
        at = place(corners, code)
        ref = reference(code)
        if at.status != "placed" or at.shape is None or ref is None:
            continue
        if at.shape.area > 2000 and code in COMMON:
            continue
        near = around[0] is not None and at.shape.intersects(
            shapely.box(around[0] - NEAR, around[1] - NEAR, around[2] + NEAR, around[3] + NEAR)
        )
        if near or code in known or code in COMMON:
            found.append((not near, -used[code], CoordinateSystem(code=code, name=ref.name,
                                                                  near=bool(near))))  # fmt: skip
    found.sort(key=lambda item: item[:2])
    return [item[2] for item in found[:limit]]
