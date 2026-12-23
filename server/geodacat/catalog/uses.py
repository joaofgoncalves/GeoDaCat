"""Which data a project uses, and in which projects data is used."""

import os
import sqlite3
from pathlib import Path
from typing import Any

from geodacat import paths
from geodacat.databases import Address, is_database
from geodacat.paths import bare, cloud_drive, extended, is_inside, on_network, separator_of


def key_of(path: str) -> str:
    if separator_of(path) == "\\":
        path = path.replace("/", "\\")
    return paths.key_of(bare(path))


def store(db: sqlite3.Connection, dataset_id: int, facts: dict[str, Any]) -> None:
    """Keeps the paths of a project's layers in a form that can be looked up."""
    db.execute("DELETE FROM project_layer WHERE dataset_id = ?", (dataset_id,))
    db.executemany(
        "INSERT OR IGNORE INTO project_layer (dataset_id, path, inside) VALUES (?, ?, ?)",
        [
            (dataset_id, key_of(layer["path"]), (layer.get("inside") or "").lower())
            for layer in facts.get("layers", [])
            if layer.get("path")
        ],
    )


def locate(db: sqlite3.Connection, path: str) -> sqlite3.Row | None:
    """The entry of a file, by its full path."""
    path = key_of(path) if os.name != "nt" else path.replace("/", "\\")
    for source in db.execute("SELECT id, path, online FROM source").fetchall():
        if is_inside(path, source["path"]):
            wanted = (source["id"], paths.below(path, source["path"]))
            query = "SELECT id, state FROM asset WHERE source_id = ? AND path = ?"
            row: sqlite3.Row | None = db.execute(query, wanted).fetchone()
            if row is None and os.name != "nt":
                # Projects from Windows do not mind the letters, so only a clear case counts.
                near = db.execute(f"{query} COLLATE NOCASE LIMIT 2", wanted).fetchall()
                row = near[0] if len(near) == 1 else None
            return row
    return None


def layers(db: sqlite3.Connection, facts: dict[str, Any]) -> list[dict[str, Any]]:
    """The layers of a project, each with what the catalogue knows about its data."""
    found = []
    seen: dict[str, bool | None] = {}
    for layer in facts.get("layers", []):
        entry = {**layer, "status": "elsewhere", "uid": None}
        if layer.get("kind") == "database" and layer.get("where"):
            entry["uid"] = table_in_database(db, layer["where"], layer.get("inside") or "")
            entry["status"] = "known" if entry["uid"] else "elsewhere"
        if layer.get("path"):
            asset = locate(db, layer["path"])
            if asset is None:
                if layer["path"] not in seen:
                    seen[layer["path"]] = is_there(layer["path"])
                there = seen[layer["path"]]
                entry["status"] = {True: "outside", False: "missing", None: "unknown"}[there]
            else:
                entry["status"] = "missing" if asset["state"] == "missing" else "known"
                row = db.execute(
                    """SELECT uid FROM dataset WHERE asset_id = ? AND present = 1
                       ORDER BY lower(layer) = ? DESC, id LIMIT 1""",
                    (asset["id"], (layer.get("inside") or "").lower()),
                ).fetchone()
                entry["uid"] = row["uid"] if row else None
        found.append(entry)
    return found


def table_in_database(db: sqlite3.Connection, where: str, table: str) -> str | None:
    """The entry of a table that a project names by server, database and table."""
    host, _, name = where.partition("/")
    for source in db.execute("SELECT id, path FROM source").fetchall():
        if not is_database(source["path"]):
            continue
        at = Address.parse(source["path"])
        if (at.host, at.database) == (host.lower(), name):
            row = db.execute(
                """SELECT d.uid FROM asset a JOIN dataset d ON d.asset_id = a.id
                   WHERE a.source_id = ? AND a.path = ? AND d.present = 1 LIMIT 1""",
                (source["id"], table.replace(".", "/", 1)),
            ).fetchone()
            if row:
                return str(row["uid"])
    return None


def is_there(path: str) -> bool | None:
    """None when only a network or a cloud could tell, which may take long or cost a download."""
    place = Path(path)
    if os.name != "nt" and separator_of(path) == "\\":
        return None  # a place on a computer with Windows
    drive = Path(place.anchor) if os.name == "nt" else place
    if path.startswith("\\\\") or on_network(drive) or cloud_drive(path):
        return None
    return Path(extended(place)).exists()


def projects_with(db: sqlite3.Connection, dataset_id: int) -> list[dict[str, Any]]:
    """The projects that use this dataset."""
    row = db.execute(
        """SELECT s.path AS root, a.path, a.id AS asset_id, d.layer
           FROM dataset d JOIN asset a ON a.id = d.asset_id
           JOIN source s ON s.id = a.source_id WHERE d.id = ?""",
        (dataset_id,),
    ).fetchone()
    if row is None:
        return []
    full = key_of(f"{bare(row['root'])}/{row['path']}")
    written = [full]
    if os.name != "nt":
        near = db.execute(
            "SELECT DISTINCT path FROM project_layer WHERE path = ? COLLATE NOCASE", (full,)
        ).fetchall()
        written = [path for (path,) in near if is_meant(db, path, row["asset_id"])]
    marks = ", ".join("?" * len(written))
    return [
        dict(r)
        for r in db.execute(
            f"""SELECT DISTINCT d.uid, d.name, a.path FROM project_layer p
                JOIN dataset d ON d.id = p.dataset_id JOIN asset a ON a.id = d.asset_id
                WHERE p.path IN ({marks}) AND p.inside IN ('', ?) AND d.present = 1
                ORDER BY d.name LIMIT 100""",
            (*written, row["layer"].lower()),
        )
    ]


def is_meant(db: sqlite3.Connection, path: str, asset_id: int) -> bool:
    found = locate(db, path)
    return found is not None and found["id"] == asset_id
