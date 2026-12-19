"""Stores footprints and finds datasets by place."""

import sqlite3
from collections.abc import Iterable

import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry


def polygons(shape: BaseGeometry) -> list[Polygon]:
    parts = shape.geoms if isinstance(shape, MultiPolygon) else [shape]
    return [part for part in parts if isinstance(part, Polygon) and not part.is_empty]


def store(db: sqlite3.Connection, dataset_id: int, shape: BaseGeometry | None) -> None:
    db.execute("DELETE FROM footprint_part WHERE dataset_id = ?", (dataset_id,))
    for part in polygons(shape) if shape else []:
        west, south, east, north = part.bounds
        row = db.execute(
            """INSERT INTO footprint_part (dataset_id, shape, west, south, east, north, area)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (dataset_id, shapely.to_wkb(part), west, south, east, north, part.area),
        )
        db.execute(
            "INSERT INTO footprint_index VALUES (?, ?, ?, ?, ?)",
            (row.lastrowid, west, east, south, north),
        )


def intersecting(db: sqlite3.Connection, area: BaseGeometry) -> set[int]:
    """Ids of the datasets whose footprint touches the area."""
    shapely.prepare(area)
    found: set[int] = set()
    for part in polygons(area):
        west, south, east, north = part.bounds
        rows: Iterable[sqlite3.Row] = db.execute(
            """SELECT p.dataset_id, p.shape FROM footprint_index i JOIN footprint_part p USING (id)
               WHERE i.east >= ? AND i.west <= ? AND i.north >= ? AND i.south <= ?""",
            (west, east, south, north),
        )
        candidates = [(row[0], row[1]) for row in rows if row[0] not in found]
        if candidates:
            ids, shapes = zip(*candidates, strict=True)
            hits = shapely.intersects(area, shapely.from_wkb(list(shapes)))
            found.update(i for i, hit in zip(ids, hits, strict=True) if hit)
    return found
