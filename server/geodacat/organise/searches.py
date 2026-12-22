"""Saved searches. They show what matches today, not what matched when they were saved."""

import json
import sqlite3
from typing import Any

from pydantic import BaseModel, Field

from geodacat.errors import Refused
from geodacat.ids import now
from geodacat.organise.changes import new_id
from geodacat.organise.projects import trail
from geodacat.search.query import Query, Sort


class View(BaseModel):
    """How the results were shown."""

    area_name: str | None = Field(default=None, max_length=300)
    follow: bool = False
    sort: Sort | None = None
    descending: bool = False


def place_of(db: sqlite3.Connection, query: Query) -> dict[str, Any]:
    """Where the search looks, by ids that never change and are never used twice."""
    if query.project is not None:
        row = db.execute("SELECT uid FROM collection WHERE id = ?", (query.project,)).fetchone()
        return {"project": row[0]} if row else {}
    if query.source is None:
        return {}
    row = db.execute(
        """SELECT s.uid, f.path FROM source s
           LEFT JOIN folder f ON f.source_id = s.id AND f.id = ? WHERE s.id = ?""",
        (query.folder, query.source),
    ).fetchone()
    return {"source": row[0], "folder": row[1]} if row else {}


def find_place(db: sqlite3.Connection, place: dict[str, Any]) -> dict[str, Any] | None:
    """The same place by its ids of today, with names for the interface. None when it is gone."""
    if "project" in place:
        row = db.execute("SELECT id FROM collection WHERE uid = ?", (place["project"],)).fetchone()
        return {"project": row[0], "trail": trail(db, row[0])} if row else None
    if "source" not in place:
        return {"trail": []}
    path = place["folder"]
    row = db.execute(
        """SELECT s.id, s.name, f.id AS folder FROM source s
           LEFT JOIN folder f ON f.source_id = s.id AND f.path = ? WHERE s.uid = ?""",
        (path, place["source"]),
    ).fetchone()
    if row is None or (path and row["folder"] is None):
        return None
    return {
        "source": row["id"],
        "folder": row["folder"] if path else None,
        "trail": [row["name"], *(path.split("/") if path else [])],
    }


def stored(db: sqlite3.Connection, query: Query, view: View) -> tuple[str, str, str]:
    lasting = query.model_copy(update={"source": None, "folder": None, "project": None})
    content = lasting.model_dump(mode="json", exclude_defaults=True)
    for name, values in content.get("choices", {}).items():
        if isinstance(values, list):
            content["choices"][name] = sorted(values)
    return (
        json.dumps(content, ensure_ascii=False),
        json.dumps(place_of(db, query), ensure_ascii=False),
        view.model_dump_json(),
    )


def checked_name(name: str) -> str:
    name = " ".join(name.split())[:200]
    if not name:
        raise Refused("A search needs a name.")
    return name


def add(db: sqlite3.Connection, name: str, query: Query, view: View) -> int:
    added = new_id(db, "saved_search")
    db.execute(
        """INSERT INTO saved_search (id, name, query, place, view, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (added, checked_name(name), *stored(db, query, view), now()),
    )
    return added


def rename(db: sqlite3.Connection, number: int, name: str) -> None:
    db.execute("UPDATE saved_search SET name = ? WHERE id = ?", (checked_name(name), number))


def replace(db: sqlite3.Connection, number: int, query: Query, view: View) -> None:
    db.execute(
        "UPDATE saved_search SET query = ?, place = ?, view = ? WHERE id = ?",
        (*stored(db, query, view), number),
    )


def listed(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """`query` is None when the folder or project it looks in is gone."""
    found = []
    for row in db.execute(
        "SELECT id, name, query, place, view FROM saved_search ORDER BY name COLLATE NOCASE, id"
    ).fetchall():
        place = find_place(db, json.loads(row["place"]))
        query = None
        if place is not None:
            where = {key: place.get(key) for key in ("source", "folder", "project")}
            query = Query.model_validate(json.loads(row["query"]) | where)
        found.append(
            {
                "id": row["id"],
                "name": row["name"],
                "query": query,
                "view": View.model_validate_json(row["view"]),
                "trail": place["trail"] if place else [],
            }
        )
    return found
