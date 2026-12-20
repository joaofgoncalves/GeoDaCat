"""Which data a project uses, and in which projects data is used."""

import sqlite3
from pathlib import Path
from typing import Any

from geodacat.databases import Address, is_database
from geodacat.paths import cloud_drive, extended, on_network


def key_of(path: str) -> str:
    return path.replace("/", "\\").rstrip("\\").lower()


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
    wanted = key_of(path)
    for source in db.execute("SELECT id, path, online FROM source").fetchall():
        root = key_of(source["path"])
        if wanted.startswith(root + "\\"):
            inside = path[len(root) + 1 :].replace("\\", "/")
            row: sqlite3.Row | None = db.execute(
                "SELECT id, state FROM asset WHERE source_id = ? AND path = ?",
                (source["id"], inside),
            ).fetchone()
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
    if path.startswith("\\\\") or on_network(Path(place.anchor)) or cloud_drive(path):
        return None
    return Path(extended(place)).exists()


def projects_with(db: sqlite3.Connection, dataset_id: int) -> list[dict[str, Any]]:
    """The projects that use this dataset."""
    row = db.execute(
        """SELECT s.path AS root, a.path, d.layer FROM dataset d JOIN asset a ON a.id = d.asset_id
           JOIN source s ON s.id = a.source_id WHERE d.id = ?""",
        (dataset_id,),
    ).fetchone()
    if row is None:
        return []
    full = key_of(f"{row['root'].rstrip('\\/')}/{row['path']}")
    return [
        dict(r)
        for r in db.execute(
            """SELECT DISTINCT d.uid, d.name, a.path FROM project_layer p
               JOIN dataset d ON d.id = p.dataset_id JOIN asset a ON a.id = d.asset_id
               WHERE p.path = ? AND p.inside IN ('', ?) AND d.present = 1
               ORDER BY d.name LIMIT 100""",
            (full, row["layer"].lower()),
        )
    ]
