"""Projects: a tree that users build themselves. Nothing moves on disk."""

import json
import sqlite3
from collections import Counter
from typing import Any

from geodacat.errors import NotThere, Refused
from geodacat.ids import new_uid, now
from geodacat.organise.changes import new_id
from geodacat.organise.edits import ASIDE

LONGEST = 200
BELOW = """WITH RECURSIVE below (id) AS (
  SELECT ? UNION SELECT c.id FROM collection c JOIN below b ON c.parent_id = b.id)"""


def listed(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """All projects. `datasets` and `maps` count each one once, with those in the projects below."""
    rows = db.execute(
        """SELECT id, uid, parent_id, name, description FROM collection
           ORDER BY name COLLATE NOCASE, id"""
    ).fetchall()
    children: dict[int | None, list[int]] = {}
    for row in rows:
        children.setdefault(row["parent_id"], []).append(row["id"])
    members: dict[int, set[int]] = {row["id"]: set() for row in rows}
    for project, dataset in db.execute(
        """SELECT i.collection_id, i.dataset_id FROM collection_item i
           JOIN dataset d ON d.id = i.dataset_id AND d.present = 1"""
    ):
        members[project].add(dataset)

    maps = Counter(row[0] for row in db.execute("SELECT project_id FROM map"))

    everything: dict[int, set[int]] = {}

    def gather(project: int) -> set[int]:
        found = members[project].union(*(gather(child) for child in children.get(project, [])))
        everything[project] = found
        maps[project] += sum(maps[child] for child in children.get(project, []))
        return found

    for top in children.get(None, []):
        gather(top)
    return [
        {**dict(row), "datasets": len(everything[row["id"]]), "maps": maps[row["id"]]}
        for row in rows
    ]


def checked_name(
    db: sqlite3.Connection, name: str, parent: int | None, itself: int | None = None
) -> str:
    name = " ".join(name.split())[:LONGEST]
    if not name:
        raise Refused("A project needs a name.")
    for row in db.execute(
        "SELECT id, name FROM collection WHERE parent_id IS ?", (parent,)
    ).fetchall():
        if row["id"] != itself and row["name"].casefold() == name.casefold():
            raise Refused(f"There is already a project called {row['name']} here.")
    return name


def check(db: sqlite3.Connection, project: int | None) -> None:
    if project is not None:
        found = db.execute("SELECT 1 FROM collection WHERE id = ?", (project,)).fetchone()
        if found is None:
            raise NotThere("This project no longer exists.")


def insert(db: sqlite3.Connection, name: str, parent: int | None, description: str = "") -> int:
    added = db.execute(
        """INSERT INTO collection (id, uid, parent_id, name, description, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (new_id(db, "collection"), new_uid(), parent, name, description.strip(), now()),
    ).lastrowid
    assert added
    return added


def add(db: sqlite3.Connection, name: str, parent: int | None = None, description: str = "") -> int:
    check(db, parent)
    return insert(db, checked_name(db, name, parent), parent, description)


def change(
    db: sqlite3.Connection, project: int, name: str, parent: int | None, description: str
) -> None:
    check(db, project)
    check(db, parent)
    below = [row[0] for row in db.execute(f"{BELOW} SELECT id FROM below", (project,))]
    if parent in below:
        raise Refused("A project cannot be moved into itself.")
    db.execute(
        "UPDATE collection SET name = ?, parent_id = ?, description = ? WHERE id = ?",
        (checked_name(db, name, parent, project), parent, description.strip(), project),
    )


def remove(db: sqlite3.Connection, project: int) -> None:
    """The project and those below it. Datasets and maps stay in the catalogue."""
    check(db, project)
    db.execute("DELETE FROM collection WHERE id = ?", (project,))


def put_in(db: sqlite3.Connection, project: int, datasets: list[int]) -> int:
    check(db, project)
    done = db.execute(
        """INSERT INTO collection_item (collection_id, dataset_id)
           SELECT ?, value FROM json_each(?) WHERE true ON CONFLICT DO NOTHING""",
        (project, json.dumps(datasets)),
    )
    return done.rowcount


def take_out(db: sqlite3.Connection, project: int, datasets: list[int]) -> int:
    """Also out of the projects below, because the view of a project shows those too."""
    check(db, project)
    rows = db.execute(
        f"""{BELOW} DELETE FROM collection_item WHERE collection_id IN (SELECT id FROM below)
            AND dataset_id IN (SELECT value FROM json_each(?)) RETURNING dataset_id""",
        (project, json.dumps(datasets)),
    ).fetchall()
    return len({row[0] for row in rows})


def members(db: sqlite3.Connection, project: int) -> list[int]:
    rows = db.execute(
        f"""{BELOW} SELECT DISTINCT dataset_id FROM collection_item
            WHERE collection_id IN (SELECT id FROM below)""",
        (project,),
    )
    return [row[0] for row in rows]


def of_dataset(db: sqlite3.Connection, dataset_id: int) -> list[dict[str, Any]]:
    """The projects a dataset is in, with the names of the projects above."""
    rows = db.execute(
        """SELECT c.id FROM collection_item i JOIN collection c ON c.id = i.collection_id
           WHERE i.dataset_id = ? ORDER BY c.name COLLATE NOCASE""",
        (dataset_id,),
    ).fetchall()
    return [{"id": row[0], "trail": trail(db, row[0])} for row in rows]


def trail(db: sqlite3.Connection, project: int) -> list[str]:
    rows = db.execute(
        """WITH RECURSIVE up (id, parent_id, name, step) AS (
             SELECT id, parent_id, name, 0 FROM collection WHERE id = ?
             UNION ALL SELECT c.id, c.parent_id, c.name, step + 1
               FROM collection c JOIN up ON c.id = up.parent_id)
           SELECT name FROM up ORDER BY step DESC""",
        (project,),
    )
    return [row[0] for row in rows]


def from_folders(
    db: sqlite3.Connection,
    source: int,
    folder: int | None,
    parent: int | None,
    levels: int | None,
) -> int:
    """Makes projects in the shape of the folders on disk. What lies deeper than `levels` goes
    into the last project above it. Returns the topmost project."""
    check(db, parent)
    top = db.execute(
        """SELECT f.id, f.path, CASE f.path WHEN '' THEN s.name ELSE f.name END AS name
           FROM folder f JOIN source s ON s.id = f.source_id
           WHERE f.source_id = ? AND (f.id = ? OR ? IS NULL AND f.path = '')""",
        (source, folder, folder),
    ).fetchone()
    if top is None:
        raise NotThere("This folder is no longer in the catalogue.")
    first = insert(db, checked_name(db, top["name"], parent), parent)
    project_of = {top["id"]: (first, 0)}
    found: dict[int, list[int]] = {}
    for row in db.execute(
        f"""WITH RECURSIVE below (id, parent_id, name, path) AS (
             SELECT id, parent_id, name, path FROM folder WHERE id = ?
             UNION ALL SELECT f.id, f.parent_id, f.name, f.path
               FROM folder f JOIN below b ON f.parent_id = b.id)
           SELECT b.id, b.parent_id, b.name,
             (SELECT json_group_array(d.id) FROM asset a JOIN dataset d ON d.asset_id = a.id
              WHERE a.folder_id = b.id AND d.present = 1 AND NOT {ASIDE}) AS datasets
           FROM below b ORDER BY b.path COLLATE NOCASE""",
        (top["id"],),
    ).fetchall():
        if row["id"] not in project_of:
            above, level = project_of[row["parent_id"]]
            deeper = levels is None or level < levels
            project_of[row["id"]] = (
                (insert(db, row["name"], above), level + 1) if deeper else (above, level)
            )
        datasets = json.loads(row["datasets"])
        if datasets:
            found.setdefault(project_of[row["id"]][0], []).extend(datasets)
    for project, datasets in found.items():
        put_in(db, project, datasets)
    remove_hollow(db, first)
    return first


def remove_hollow(db: sqlite3.Connection, top: int) -> None:
    """Folders that hold only pictures or unreadable files would give empty projects."""
    gone = True
    while gone:  # from the deepest up: without its last child, the one above may be empty too
        gone = bool(
            db.execute(
                f"""{BELOW} DELETE FROM collection WHERE id IN (SELECT id FROM below) AND id <> ?
                    AND NOT EXISTS
                      (SELECT 1 FROM collection_item i WHERE i.collection_id = collection.id)
                    AND NOT EXISTS (SELECT 1 FROM collection c WHERE c.parent_id = collection.id)
                    RETURNING id""",
                (top, top),
            ).fetchall()
        )
