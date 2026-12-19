"""Questions the interface asks the catalogue. Reads only."""

import json
import sqlite3
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal

import shapely

Row = dict[str, Any]
Sort = Literal["name", "kind", "format", "crs", "size", "modified", "folder"]

ORDER = {
    "name": "d.name COLLATE NOCASE",
    "kind": "d.kind",
    "format": "d.format",
    "crs": "d.crs_code",
    "size": "a.size",
    "modified": "a.modified_at",
    "folder": "a.path",
}
FROM = """
    FROM dataset d JOIN asset a ON a.id = d.asset_id JOIN source s ON s.id = a.source_id
"""
ITEM = """
    d.uid, d.name, d.kind, d.format, d.layer, d.geometry_type, d.feature_count, d.width, d.height,
    d.band_count, d.pixel_size, d.crs_code, d.crs_name, d.placement, a.uid AS asset_uid, a.state,
    a.size, a.modified_at, a.path, s.id AS source_id, s.name AS source_name, s.online,
    coalesce(p.state, 'none') AS preview, p.made_at AS preview_version
"""


EXTENT = "min(f.west), min(f.south), max(f.east), max(f.north)"


def fold(text: str | None) -> str:
    """`Região` and `REGIAO` become the same."""
    parts = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in parts if not unicodedata.combining(c)).casefold()


@dataclass(frozen=True)
class Filters:
    source: int | None = None
    folder: int | None = None
    kinds: tuple[str, ...] = ()
    text: str = ""


def condition(db: sqlite3.Connection, filters: Filters) -> tuple[str, list[Any]]:
    parts: list[str] = ["d.present = 1"]
    values: list[Any] = []
    if filters.source is not None:
        parts.append("a.source_id = ?")
        values.append(filters.source)
    if filters.folder is not None:
        folder = db.execute(
            "SELECT source_id, path FROM folder WHERE id = ?", (filters.folder,)
        ).fetchone()
        if folder is None:
            return "0", []
        parts.append("a.source_id = ?")
        values.append(folder["source_id"])
        if folder["path"]:
            # Everything that starts with "path/": "0" is the sign after "/".
            parts.append("a.path >= ? AND a.path < ?")
            values += [folder["path"] + "/", folder["path"] + "0"]
    if filters.kinds:
        parts.append(f"d.kind IN ({', '.join('?' * len(filters.kinds))})")
        values += filters.kinds
    words = fold(filters.text).split()
    if words:
        db.create_function("fold", 1, fold, deterministic=True)
        for word in words:
            parts.append("instr(fold(s.name || '/' || a.path || ' ' || d.name), ?) > 0")
            values.append(word)
    return " AND ".join(parts), values


def datasets(
    db: sqlite3.Connection, filters: Filters, sort: Sort, descending: bool, offset: int, limit: int
) -> list[Row]:
    where, values = condition(db, filters)
    direction = "DESC" if descending else "ASC"
    rows = db.execute(
        f"""SELECT d.id, {ITEM} {FROM} LEFT JOIN preview p ON p.dataset_id = d.id
            WHERE {where} ORDER BY {ORDER[sort]} {direction}, d.id LIMIT ? OFFSET ?""",
        (*values, limit, offset),
    )
    return [dict(row) for row in rows]


def count(db: sqlite3.Connection, filters: Filters) -> dict[str, int]:
    """How many datasets of each kind match, apart from the choice of kinds itself."""
    everything = Filters(filters.source, filters.folder, (), filters.text)
    where, values = condition(db, everything)
    rows = db.execute(f"SELECT d.kind, count(*) {FROM} WHERE {where} GROUP BY d.kind", values)
    return dict(rows.fetchall())


def dataset(db: sqlite3.Connection, uid: str) -> Row | None:
    row = db.execute(
        f"""SELECT d.id, {ITEM}, d.asset_id, d.crs_wkt, d.facts, a.members, a.problem, a.read_at,
                   s.path AS source_path, p.partial AS preview_partial,
                   p.problem AS preview_problem
            {FROM} LEFT JOIN preview p ON p.dataset_id = d.id WHERE d.uid = ?""",
        (uid,),
    ).fetchone()
    if row is None:
        return None
    found = dict(row)
    found["facts"] = json.loads(found["facts"])
    found["members"] = json.loads(found["members"])
    extent = db.execute(
        f"SELECT {EXTENT} FROM footprint_part f WHERE f.dataset_id = ?", (found["id"],)
    ).fetchone()
    found["bounds"] = None if extent[0] is None else [float(v) for v in extent]
    found["siblings"] = [
        dict(r)
        for r in db.execute(
            """SELECT uid, name, kind FROM dataset
               WHERE asset_id = ? AND present = 1 AND id <> ? ORDER BY name LIMIT 200""",
            (found["asset_id"], found["id"]),
        )
    ]
    found["documents"] = [
        {**dict(r), "content": json.loads(r["content"])}
        for r in db.execute(
            "SELECT id, file, standard, content FROM document WHERE asset_id = ? ORDER BY file",
            (found["asset_id"],),
        )
    ]
    return found


@dataclass(frozen=True)
class Box:
    west: float
    south: float
    east: float
    north: float


def footprints(
    db: sqlite3.Connection, filters: Filters, view: Box | None, limit: int
) -> tuple[list[Row], int, list[float] | None]:
    """Footprints as GeoJSON features, how many there are, and the box around all of them."""
    where, values = condition(db, filters)
    tables = f"{FROM} JOIN footprint_part f ON f.dataset_id = d.id"
    around = None
    if view is None:
        found = db.execute(f"SELECT {EXTENT}, count(*) {tables} WHERE {where}", values).fetchone()
        total = int(found[4])
        around = None if found[0] is None else [float(v) for v in found[:4]]
    else:
        where += """ AND f.id IN (SELECT id FROM footprint_index
                     WHERE east >= ? AND west <= ? AND north >= ? AND south <= ?)"""
        values = [*values, view.west, view.east, view.south, view.north]
        total = int(db.execute(f"SELECT count(*) {tables} WHERE {where}", values).fetchone()[0])
    # Large ones first, so that small ones are drawn on top and can be clicked.
    rows = db.execute(
        f"""SELECT d.uid, d.name, d.kind, f.shape {tables} WHERE {where}
            ORDER BY (f.east - f.west) * (f.north - f.south) DESC LIMIT ?""",
        (*values, limit),
    ).fetchall()
    shapes = shapely.to_geojson(shapely.from_wkb([row["shape"] for row in rows])) if rows else []
    features = [
        {
            "type": "Feature",
            "geometry": json.loads(shape),
            "properties": {"uid": row["uid"], "name": row["name"], "kind": row["kind"]},
        }
        for row, shape in zip(rows, shapes, strict=True)
    ]
    return features, total, around


def sources(db: sqlite3.Connection) -> list[Row]:
    states: dict[int, dict[str, int]] = {}
    for source, state, number in db.execute(
        "SELECT source_id, state, count(*) FROM asset GROUP BY source_id, state"
    ):
        states.setdefault(source, {})[state] = number
    found_datasets = dict(
        db.execute(
            """SELECT a.source_id, count(*) FROM dataset d JOIN asset a ON a.id = d.asset_id
               WHERE d.present = 1 GROUP BY a.source_id"""
        ).fetchall()
    )
    to_draw = dict(
        db.execute(
            """SELECT a.source_id, count(*) FROM preview p JOIN dataset d ON d.id = p.dataset_id
               JOIN asset a ON a.id = d.asset_id
               WHERE p.state = 'waiting' AND a.state = 'current' AND d.present = 1
               GROUP BY a.source_id"""
        ).fetchall()
    )
    result = []
    for row in db.execute("SELECT * FROM source ORDER BY name COLLATE NOCASE, id").fetchall():
        source = dict(row)
        count_of = states.get(source["id"], {})
        run = db.execute(
            """SELECT started_at, finished_at, outcome, json_array_length(problems) AS unlisted
               FROM scan_run WHERE source_id = ? ORDER BY id DESC LIMIT 1""",
            (source["id"],),
        ).fetchone()
        result.append(
            source
            | {
                "include": json.loads(source["include"]),
                "exclude": json.loads(source["exclude"]),
                "assets": sum(count_of.values()) - count_of.get("not-spatial", 0),
                "datasets": found_datasets.get(source["id"], 0),
                "unreadable": count_of.get("unreadable", 0),
                "missing": count_of.get("missing", 0),
                "cloud_only": count_of.get("cloud-only", 0),
                "to_read": count_of.get("waiting", 0),
                "to_draw": to_draw.get(source["id"], 0),
                "last_scan": dict(run) if run else None,
            }
        )
    return result


def folders(db: sqlite3.Connection, source: int, parent: int | None) -> list[Row]:
    """The folders directly below one folder, with the number of datasets in each."""
    if parent is None:
        row = db.execute(
            "SELECT id FROM folder WHERE source_id = ? AND path = ''", (source,)
        ).fetchone()
        if row is None:
            return []
        parent = row["id"]
    rows = db.execute(
        """SELECT f.id, f.name, f.path,
                  EXISTS (SELECT 1 FROM folder c WHERE c.parent_id = f.id) AS has_children
           FROM folder f WHERE f.parent_id = ? ORDER BY f.name COLLATE NOCASE""",
        (parent,),
    ).fetchall()
    result = []
    for row in rows:
        number = db.execute(
            """SELECT count(*) FROM asset a JOIN dataset d ON d.asset_id = a.id AND d.present = 1
               WHERE a.source_id = ? AND a.path >= ? AND a.path < ?""",
            (source, row["path"] + "/", row["path"] + "0"),
        ).fetchone()[0]
        result.append({**dict(row), "datasets": number})
    return result


def problems(db: sqlite3.Connection, source: int | None, limit: int) -> tuple[list[Row], list[Row]]:
    """Files that could not be read or are gone, and folders that could not be listed."""
    files = db.execute(
        """SELECT a.uid AS asset_uid, a.path, a.format, a.state, a.problem, s.name AS source_name
           FROM asset a JOIN source s ON s.id = a.source_id
           WHERE a.state IN ('unreadable', 'missing', 'cloud-only') AND (?1 IS NULL OR s.id = ?1)
           ORDER BY a.state DESC, s.name, a.path LIMIT ?2""",
        (source, limit),
    )
    found_folders = []
    for row in db.execute(
        """SELECT s.name, r.problems FROM source s JOIN scan_run r
           ON r.id = (SELECT max(id) FROM scan_run WHERE source_id = s.id)
           WHERE ?1 IS NULL OR s.id = ?1""",
        (source,),
    ):
        for path, problem in json.loads(row["problems"])[:limit]:
            found_folders.append({"source_name": row["name"], "path": path, "problem": problem})
    return [dict(row) for row in files], found_folders


def location(db: sqlite3.Connection, asset_uid: str) -> tuple[str, str] | None:
    """The source folder of an asset and its path below it."""
    row = db.execute(
        """SELECT s.path, a.path FROM asset a JOIN source s ON s.id = a.source_id
           WHERE a.uid = ?""",
        (asset_uid,),
    ).fetchone()
    return (row[0], row[1]) if row else None
