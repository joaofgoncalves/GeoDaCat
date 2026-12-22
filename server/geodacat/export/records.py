"""What a list says about each dataset, the same in every format."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass, fields
from functools import cache
from typing import Any

import shapely
from shapely.geometry.base import BaseGeometry

from geodacat.databases import has_files, joined
from geodacat.geometry import around
from geodacat.network.shares import network_path
from geodacat.online.address import Address, is_service
from geodacat.organise import projects
from geodacat.organise.edits import DATED

AT_ONCE = 2000


@dataclass(frozen=True)
class Record:
    """The field names are the column names, so they are short and need no quotes in SQL."""

    uid: str
    name: str
    title: str | None
    description: str | None
    kind: str
    format: str
    layer: str | None
    path: str
    network_path: str | None
    source: str
    theme: str | None
    year: int | None
    dated: str | None  # a day, month, year or period, as ISO
    acquired: str | None
    mission: str | None
    level: str | None
    tile: str | None
    cloud_percent: float | None
    tags: str | None
    projects: str | None
    crs: str | None
    crs_name: str | None
    position: str
    geometry: str | None
    features: int | None
    width: int | None
    height: int | None
    bands: int | None
    pixel_size_m: float | None
    size_bytes: int
    modified: str
    state: str
    credit: str | None
    conditions: str | None
    link: str | None
    west: float | None
    south: float | None
    east: float | None
    north: float | None

    def values(self) -> tuple[Any, ...]:
        return tuple(getattr(self, name) for name in COLUMNS)


COLUMNS = tuple(field.name for field in fields(Record))


@dataclass(frozen=True)
class Listed:
    record: Record
    shape: BaseGeometry | None  # WGS84; a part on each side of the 180th meridian
    facts: dict[str, Any]
    scene: dict[str, Any]


def listed(db: sqlite3.Connection, ids: list[int]) -> Iterator[Listed]:
    """In the order of `ids`."""

    @cache
    def root_for_others(path: str, own: str | None) -> str | None:
        return path if not has_files(path) else own or network_path(path)

    @cache
    def trail(project: int) -> str:
        return " / ".join(projects.trail(db, project))

    for start in range(0, len(ids), AT_ONCE):
        some = ids[start : start + AT_ONCE]
        wanted = json.dumps(some)
        shapes = footprints(db, wanted)
        tags = grouped(
            db,
            """SELECT x.dataset_id, t.name FROM json_each(?) j
               JOIN dataset_tag x ON x.dataset_id = j.value JOIN tag t ON t.id = x.tag_id
               ORDER BY t.key""",
            wanted,
            str,
        )
        members = grouped(
            db,
            """SELECT i.dataset_id, i.collection_id FROM json_each(?) j
               JOIN collection_item i ON i.dataset_id = j.value""",
            wanted,
            trail,
        )
        rows = {row["id"]: row for row in db.execute(QUESTION, (wanted,))}
        for dataset_id in some:
            if (row := rows.get(dataset_id)) is None:
                continue
            shape = shapes.get(dataset_id)
            bounds: tuple[Any, ...] = (None,) * 4
            if shape is not None:  # west is greater than east over the antimeridian
                parts = shapely.bounds(shapely.get_parts(shape))
                bounds = tuple(round(v, 7) for v in around(parts))
            others = root_for_others(row["source_path"], row["source_network_path"])
            known = {name: row[name] for name in FROM_ROW}
            path = joined(row["source_path"], row["path"])
            for_all = joined(others, row["path"]) if others else None
            if is_service(row["source_path"]):  # so that other programs understand it
                path = for_all = Address.parse(row["source_path"]).url
                known["layer"] = row["path"]
            yield Listed(
                Record(
                    **known,
                    path=path,
                    network_path=for_all,
                    tags=", ".join(tags.get(dataset_id, ())) or None,
                    projects="; ".join(sorted(members.get(dataset_id, ()))) or None,
                    **dict(zip(("west", "south", "east", "north"), bounds, strict=True)),
                ),
                shape,
                json.loads(row["facts"]),
                json.loads(row["scene"] or "{}"),
            )


FROM_ROW = tuple(
    name
    for name in COLUMNS
    if name
    not in ("path", "network_path", "tags", "projects", "west", "south", "east", "north")
)  # fmt: skip
QUESTION = f"""
    SELECT d.id, d.uid, d.name, e.title, e.description, d.kind, d.format,
           nullif(d.layer, '') AS layer, s.name AS source,
           nullif(coalesce(e.theme, d.theme), '') AS theme,
           nullif(coalesce(e.year, d.year), 0) AS year, {DATED} AS dated,
           CASE WHEN e.year IS NULL THEN d.acquired END AS acquired, d.mission, d.level, d.tile,
           d.cloud AS cloud_percent, d.scene,
           coalesce(o.crs, d.crs_code) AS crs, coalesce(o.crs_name, d.crs_name) AS crs_name,
           coalesce(o.position, d.position) AS position, d.geometry_type AS geometry,
           d.feature_count AS features, d.width, d.height, d.band_count AS bands,
           d.pixel_size AS pixel_size_m, a.size AS size_bytes, a.modified_at AS modified,
           CASE WHEN s.online = 0 THEN 'offline' ELSE a.state END AS state,
           e.credit, e.licence AS conditions, e.link,
           d.facts, a.path, s.path AS source_path, s.network_path AS source_network_path
    FROM json_each(?) j JOIN dataset d ON d.id = j.value JOIN asset a ON a.id = d.asset_id
    JOIN source s ON s.id = a.source_id LEFT JOIN edit e ON e.dataset_id = d.id
    LEFT JOIN own_place o ON o.dataset_id = d.id
"""


def grouped[T](
    db: sqlite3.Connection, question: str, wanted: str, make: Callable[[Any], T]
) -> dict[int, list[T]]:
    found: dict[int, list[T]] = {}
    for dataset_id, value in db.execute(question, (wanted,)):
        found.setdefault(dataset_id, []).append(make(value))
    return found


def footprints(db: sqlite3.Connection, wanted: str) -> dict[int, BaseGeometry]:
    parts: dict[int, list[Any]] = {}
    for dataset_id, shape in db.execute(
        """SELECT p.dataset_id, p.shape FROM json_each(?) j
           JOIN footprint_part p ON p.dataset_id = j.value""",
        (wanted,),
    ):
        parts.setdefault(dataset_id, []).append(shapely.from_wkb(shape))
    return {key: shapely.multipolygons(shapes) for key, shapes in parts.items()}
