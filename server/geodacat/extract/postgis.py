"""Tables of a PostGIS database. Runs only in a worker process.

Every connection is opened for reading only, so that the server itself refuses any change.
"""

import re
from dataclasses import replace
from typing import Any

from osgeo import gdal

from geodacat.databases import FORMAT, Address, split
from geodacat.extract.model import MAX_TEXT, Dataset
from geodacat.extract.table import NoTable, Table
from geodacat.extract.vector import describe
from geodacat.formats import BY_NAME
from geodacat.preview.image import NoPreview, Output, Picture
from geodacat.preview.vector import draw

PATIENCE = 8  # seconds for a server to answer
LIST = """
  SELECT n.nspname AS schema, c.relname AS name, c.relkind::text AS kind,
         c.relfilenode::text AS file, c.oid::text AS oid, greatest(c.reltuples, 0)::bigint AS rows,
         pg_total_relation_size(c.oid) AS size,
         coalesce((SELECT (s.n_tup_ins + s.n_tup_upd + s.n_tup_del)::text
                   FROM pg_stat_all_tables s WHERE s.relid = c.oid), '') AS changes,
         (SELECT md5(string_agg(a.attname || a.atttypid::text || a.atttypmod::text, ','
                                ORDER BY a.attnum))
          FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attnum > 0) AS columns,
         string_agg(DISTINCT g.f_geometry_column, chr(10)) AS shapes
  FROM {view} g JOIN pg_namespace n ON n.nspname = g.f_table_schema
  JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = g.f_table_name
  WHERE has_schema_privilege(n.oid, 'USAGE') AND has_table_privilege(c.oid, 'SELECT')
  GROUP BY n.nspname, c.oid, c.relname, c.relkind, c.relfilenode, c.reltuples"""


ANSWERS = {
    "authentication failed": "The server does not accept this user and password.",
    "no password supplied": "The server asks for a password.",
    "no pg_hba.conf entry": "The server does not let this user in from this computer.",
    "could not translate host name": "There is no computer with the name {at.host}.",
    "database .* does not exist": "The server has no database with the name {at.database}.",
    "Connection refused|timeout expired|timed out|unreachable": (
        "No PostgreSQL server answers at {at.host}, port {at.port}."
    ),
}


def quoted(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def connect(root: str, password: str | None, tables: str = "") -> Any:
    """GDAL's driver is only there while we use it, so that no file can lead to a database."""
    at = Address.parse(root)
    parts = {
        "host": at.host, "port": str(at.port), "dbname": at.database, "user": at.user,
        "password": password or "", "connect_timeout": str(PATIENCE), "gssencmode": "disable",
        "application_name": "GeoDaCat", "options": "-c default_transaction_read_only=on",
    }  # fmt: skip
    text = "PG:" + " ".join(f"{key}={quoted(value)}" for key, value in parts.items() if value)
    driver = gdal.GetDriverByName("PostgreSQL") or DRIVER
    if driver is None:
        raise RuntimeError("This copy of GeoDaCat cannot read databases.")
    driver.Register()
    options = [f"TABLES={tables}"] if tables else ["LIST_ALL_TABLES=NO"]
    try:
        return gdal.OpenEx(text, gdal.OF_VECTOR | gdal.OF_READONLY, open_options=options)
    except RuntimeError as error:
        raise RuntimeError(plainly(str(error), at, password)) from None
    finally:
        driver.Deregister()


def plainly(message: str, at: Address, password: str | None) -> str:
    """What the server or its library says, for people who do not administer databases."""
    for pattern, text in ANSWERS.items():
        if re.search(pattern, message):
            return text.format(at=at)
    return message.replace(password, "…") if password else message


DRIVER: Any = None


def remember_driver() -> None:
    """Called before the drivers that lead to the network are taken away."""
    global DRIVER
    DRIVER = gdal.GetDriverByName("PostgreSQL") or DRIVER  # may be called twice


def rows(ds: Any, sql: str) -> list[dict[str, Any]]:
    layer = ds.ExecuteSQL(sql)
    if layer is None:
        return []
    try:
        return [feature.items() for feature in layer]
    finally:
        ds.ReleaseResultSet(layer)


def list_tables(root: str, password: str | None) -> list[dict[str, Any]]:
    """All tables and views with shapes that this user may read, and what tells a change."""
    ds = connect(root, password)
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for view in ("geometry_columns", "geography_columns"):
        there = rows(ds, f"SELECT to_regclass('{view}')::text AS name")
        if not there or not there[0]["name"]:
            continue
        column = "f_geography_column" if view == "geography_columns" else "f_geometry_column"
        for row in rows(ds, LIST.format(view=view).replace("f_geometry_column", column)):
            key = (row["schema"], row["name"])
            if key in found:
                found[key]["shapes"] += "\n" + row["shapes"]
            else:
                found[key] = row
    if not found and not rows(
        ds, "SELECT 1 AS x WHERE to_regclass('geometry_columns') IS NOT NULL"
    ):
        raise RuntimeError("PostGIS is not installed in this database.")
    return list(found.values())


def shape_columns(ds: Any, schema: str, table: str) -> list[str]:
    found = []
    for view, column in (("geometry_columns", "f_geometry_column"),
                         ("geography_columns", "f_geography_column")):  # fmt: skip
        there = rows(ds, f"SELECT to_regclass('{view}')::text AS name")
        if there and there[0]["name"]:
            found += [
                row["name"]
                for row in rows(
                    ds,
                    f"""SELECT {column} AS name FROM {view}
                    WHERE f_table_schema = {literal(schema)} AND f_table_name = {literal(table)}
                    ORDER BY 1""",
                )
            ]
    return found


def literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def open_layer(address: str, password: str | None, layer: str) -> tuple[Any, Any]:
    root, schema, table = split(address)
    ds = connect(root, password, f"{schema}.{table}" + (f"({layer})" if layer else ""))
    return ds, ds.GetLayer(0) if ds.GetLayerCount() else None


def read(address: str, password: str | None) -> list[Dataset]:
    root, schema, table = split(address)
    ds = connect(root, password)
    columns = shape_columns(ds, schema, table)
    about = rows(ds, f"""SELECT obj_description(c.oid) AS text, c.relkind::text AS kind
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = {literal(schema)} AND c.relname = {literal(table)}""")  # fmt: skip
    ds = None
    found = []
    for column in columns or [""]:
        several = len(columns) > 1
        # The first keeps the connection open for as long as the layer is used.
        _source, layer = open_layer(address, password, column if several else "")
        if layer is None:
            continue
        one = describe(layer, table_path(table), BY_NAME[FORMAT])
        facts = {
            **one.facts,
            "comment": (about[0]["text"] or "")[:MAX_TEXT] or None if about else None,
            "is_view": bool(about) and about[0]["kind"] in ("v", "m"),
            "schema": schema,
            "shape_column": column or None,
        }
        name = f"{table} ({column})" if several else table
        found.append(replace(one, name=name, layer=column if several else "", facts=facts))
        _source = layer = None
    if not found:
        raise RuntimeError("The table is no longer in the database.")
    return found


def table_path(table: str) -> Any:
    from pathlib import PurePosixPath

    return PurePosixPath(table)


def picture(address: str, password: str | None, layer: str, output: Output, crs: Any) -> Picture:
    _source, found = open_layer(address, password, layer)
    if found is None:
        raise NoPreview("The table is no longer in the database.")
    made = draw(found, output, crs)
    _source = found = None
    return made


def open_table(address: str, password: str | None, layer: str) -> Table:
    source, found = open_layer(address, password, layer)
    if found is None:
        raise NoTable("The table is no longer in the database.")
    return Table(source, found)
