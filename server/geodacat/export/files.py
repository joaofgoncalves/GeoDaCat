"""Writes lists as CSV, GeoJSON and GeoPackage.

The GeoPackage is written with SQLite alone, because GDAL runs only in reader processes.
"""

import csv
import io
import json
import sqlite3
import struct
from collections.abc import Iterable
from contextlib import closing
from typing import Any, get_args, get_type_hints

import shapely
from shapely.geometry.base import BaseGeometry

from geodacat.export.records import COLUMNS, Listed, Record

DIGITS = 1e-7  # degrees, about one centimetre
FORMULA = ("=", "+", "-", "@", "\t", "\r")


def as_csv(datasets: Iterable[Listed]) -> bytes:
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(COLUMNS)
    for one in datasets:
        writer.writerow([harmless(value) for value in one.record.values()])
    # With this mark Excel reads accents correctly.
    return b"\xef\xbb\xbf" + text.getvalue().encode("utf-8")


def harmless(value: Any) -> Any:
    """Excel would run a name such as `=HYPERLINK(...)`. An apostrophe marks it as text."""
    return f"'{value}" if isinstance(value, str) and value.startswith(FORMULA) else value


def as_geojson(datasets: Iterable[Listed]) -> bytes:
    features = [
        {
            "type": "Feature",
            "id": one.record.uid,
            "geometry": geometry(one.shape),
            "properties": dict(zip(COLUMNS[1:], one.record.values()[1:], strict=True)),
        }
        for one in datasets
    ]
    collection = {"type": "FeatureCollection", "name": "datasets", "features": features}
    return json.dumps(collection, ensure_ascii=False).encode("utf-8")


def geometry(shape: BaseGeometry | None) -> Any:
    if shape is None:
        return None
    one = shape.geoms[0] if len(shape.geoms) == 1 else shape
    # GeoJSON wants outer rings anticlockwise.
    return json.loads(shapely.to_geojson(shapely.orient_polygons(shapely.set_precision(
        one, DIGITS, mode="pointwise"))))  # fmt: skip


# ---------- GeoPackage ----------

SQL_TYPES = {str: "TEXT", int: "INTEGER", float: "REAL"}
WGS84 = (
    'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,'
    'AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,'
    'AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],'
    'AXIS["Latitude",NORTH],AXIS["Longitude",EAST],AUTHORITY["EPSG","4326"]]'
)
FRAME = """
    PRAGMA application_id = 0x47504B47;
    PRAGMA user_version = 10300;
    CREATE TABLE gpkg_spatial_ref_sys (
      srs_name TEXT NOT NULL, srs_id INTEGER NOT NULL PRIMARY KEY, organization TEXT NOT NULL,
      organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL, description TEXT);
    CREATE TABLE gpkg_contents (
      table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT UNIQUE,
      description TEXT DEFAULT '', last_change DATETIME NOT NULL,
      min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE, srs_id INTEGER,
      CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys (srs_id));
    CREATE TABLE gpkg_geometry_columns (
      table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL,
      srs_id INTEGER NOT NULL, z TINYINT NOT NULL, m TINYINT NOT NULL,
      CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name),
      CONSTRAINT uk_gc_table_name UNIQUE (table_name),
      CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents (table_name),
      CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys (srs_id));
"""


def sql_type(name: str) -> str:
    kind = get_type_hints(Record)[name]
    return next(SQL_TYPES[k] for k in (kind, *get_args(kind)) if k in SQL_TYPES)


def blob(shape: BaseGeometry | None) -> bytes | None:
    """The header of the GeoPackage standard, then plain WKB."""
    if shape is None:
        return None
    west, south, east, north = shape.bounds
    little_endian_with_bounds = 0b0000_0011
    header = struct.pack(
        "<2sBBi4d", b"GP", 0, little_endian_with_bounds, 4326, west, east, south, north
    )
    return header + bytes(shapely.to_wkb(shape, byte_order=1))


def as_geopackage(datasets: Iterable[Listed]) -> bytes:
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(FRAME)
        db.executemany(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, NULL)",
            [
                ("Undefined cartesian", -1, "NONE", -1, "undefined"),
                ("Undefined geographic", 0, "NONE", 0, "undefined"),
                ("WGS 84", 4326, "EPSG", 4326, WGS84),
            ],
        )
        columns = ", ".join(f'"{name}" {sql_type(name)}' for name in COLUMNS)
        db.execute(
            f"CREATE TABLE datasets (fid INTEGER PRIMARY KEY, footprint MULTIPOLYGON, {columns})"
        )
        marks = ", ".join("?" * (len(COLUMNS) + 1))
        names = ", ".join(f'"{name}"' for name in COLUMNS)
        db.executemany(
            f"INSERT INTO datasets (footprint, {names}) VALUES ({marks})",
            ((blob(one.shape), *one.record.values()) for one in datasets),
        )
        bounds = db.execute(
            """SELECT min(CASE WHEN west > east THEN -180 ELSE west END), min(south),
                      max(CASE WHEN west > east THEN 180 ELSE east END), max(north) FROM datasets"""
        ).fetchone()
        db.execute(
            "INSERT INTO gpkg_contents VALUES ('datasets', 'features', 'datasets', ?, "
            "strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), ?, ?, ?, ?, 4326)",
            ("Footprints of datasets, from GeoDaCat", *bounds),
        )
        db.execute(
            "INSERT INTO gpkg_geometry_columns VALUES "
            "('datasets', 'footprint', 'MULTIPOLYGON', 4326, 0, 0)"
        )
        db.commit()
        return db.serialize()
