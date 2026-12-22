"""Records the changes of users in batches, and takes a batch back (ADR 13)."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from geodacat.catalog import indexing
from geodacat.errors import Refused
from geodacat.ids import now
from geodacat.organise import placing

KEEP = 100  # batches
# The tables that triggers watch: their key, and all their columns.
TABLES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "edit": (
        ("dataset_id",),
        ("dataset_id", "title", "description", "theme", "year", "dated", "credit", "licence",
         "link", "aside", "changed_at"),
    ),
    "own_place": (
        ("dataset_id",),
        ("dataset_id", "crs", "crs_name", "ring", "position", "changed_at"),
    ),
    "tag": (("id",), ("id", "name", "key")),
    "dataset_tag": (("dataset_id", "tag_id"), ("dataset_id", "tag_id")),
    "collection": (("id",), ("id", "uid", "parent_id", "name", "description", "created_at")),
    "collection_item": (("collection_id", "dataset_id"), ("collection_id", "dataset_id")),
    "saved_search": (("id",), ("id", "name", "query", "place", "view", "created_at")),
    "map_template":(("id",),("id","name","document")),
    "layer_style":(("dataset_id",),("dataset_id","style")),
    "map": (("id",), ("id", "uid", "name", "created_at", "project_id")),
    "map_picture": (("id",), ("id", "map_id", "width", "height", "pixels")),
    "map_content": (("map_id",), ("map_id", "document", "revision", "changed_at")),
    "theme_word": (("word",), ("word", "shown", "theme")),
}  # fmt: skip
IN_TEXT = ("edit", "dataset_tag")  # tables that the search text of a dataset is made from


class CannotUndo(Refused):
    status = 409


@dataclass
class Batch:
    id: int
    is_empty: bool = False  # known when the block has ended


@contextmanager
def recorded(
    db: sqlite3.Connection, what: str, triggers: bool = True, **detail: Any
) -> Iterator[Batch]:
    """Everything that users' tables go through in this block is one step that can be undone.
    Without `triggers`, the block has to write the record itself."""
    added = db.execute(
        "INSERT INTO change_batch (made_at, what, detail) VALUES (?, ?, ?)",
        (now(), what, json.dumps(detail, ensure_ascii=False)),
    ).lastrowid
    assert added
    batch = Batch(added)
    if triggers:
        db.execute("INSERT INTO recording VALUES (?)", (batch.id,))
    yield batch  # after an error the whole transaction is rolled back, and this with it
    db.execute("DELETE FROM recording")
    touched = db.execute("SELECT 1 FROM change_row WHERE batch_id = ? LIMIT 1", (batch.id,))
    if touched.fetchone() is None:
        db.execute("DELETE FROM change_batch WHERE id = ?", (batch.id,))
        batch.is_empty = True
    else:
        db.execute("DELETE FROM change_batch WHERE id <= ?", (batch.id - KEEP,))


def recent(db: sqlite3.Connection, limit: int = KEEP) -> list[dict[str, Any]]:
    """The last steps, newest first."""
    rows = db.execute(
        "SELECT id, made_at, what, detail, undone_at FROM change_batch ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return [{**dict(row), "detail": json.loads(row["detail"])} for row in rows]


def open_batch(db: sqlite3.Connection, batch_id: int) -> sqlite3.Row:
    """The batch, if it can be undone now."""
    batch: sqlite3.Row | None = db.execute(
        "SELECT id, what, detail, undone_at FROM change_batch WHERE id = ?", (batch_id,)
    ).fetchone()
    if batch is None:
        raise CannotUndo("This step is too old to be undone.")
    if batch["undone_at"]:
        raise CannotUndo("This step was undone already.")
    later = db.execute(
        """SELECT b.made_at FROM change_row mine
           JOIN change_row other ON other.place = mine.place AND other.row_key = mine.row_key
                                AND other.batch_id > mine.batch_id
           JOIN change_batch b ON b.id = other.batch_id
           WHERE mine.batch_id = ? AND b.undone_at IS NULL ORDER BY b.id DESC LIMIT 1""",
        (batch_id,),
    ).fetchone()
    if later:
        raise CannotUndo("A later step changed the same things. Undo that one first.")
    return batch


def close_batch(db: sqlite3.Connection, batch_id: int) -> None:
    db.execute("UPDATE change_batch SET undone_at = ? WHERE id = ?", (now(), batch_id))
    db.execute("DELETE FROM change_row WHERE batch_id = ?", (batch_id,))


def new_id(db: sqlite3.Connection, place: str) -> int:
    """A number that no deleted row had which may still come back. SQLite would give the highest
    one again, and undoing would then mix up two things."""
    found = db.execute(
        f"""SELECT 1 + max(
              coalesce((SELECT max(id) FROM {place}), 0),
              coalesce((SELECT max(CAST(row_key AS INTEGER)) FROM change_row
                        WHERE place = ? AND before IS NOT NULL), 0))""",
        (place,),
    ).fetchone()
    return int(found[0])


def undo(db: sqlite3.Connection, batch_id: int) -> None:
    """Puts every row that the batch changed back as it was before. Call it inside `write()`."""
    batch = open_batch(db, batch_id)
    db.execute("PRAGMA defer_foreign_keys = ON")  # rows may come back before those they refer to
    rows = db.execute(
        """SELECT place, row_key, dataset_id, before FROM change_row
           WHERE batch_id = ? ORDER BY id DESC""",
        (batch_id,),
    ).fetchall()
    texts: set[int] = set()
    places: set[int] = set()
    for place, row_key, dataset_id, before in rows:
        keys, columns = TABLES[place]
        if before is None:
            if (
                place == "map_picture"
                and batch["what"] == "map-picture"
                and db.execute(
                    """SELECT 1 FROM map_content c, json_each(c.document, '$.elements') e
                   WHERE e.value ->> '$.picture' = ?""",
                    (int(row_key),),
                ).fetchone()
            ):
                raise CannotUndo("Remove the logo from its map first.")
            if is_used(db, place, row_key):
                continue
            here = " AND ".join(f"{key} = ?" for key in keys)
            db.execute(f"DELETE FROM {place} WHERE {here}", row_key.split("-"))
        else:
            values = json.loads(before)
            updates = ", ".join(f"{c} = excluded.{c}" for c in columns if c not in keys)
            otherwise = f"UPDATE SET {updates}" if updates else "NOTHING"
            try:
                db.execute(
                    f"""INSERT INTO {place} ({", ".join(columns)})
                        VALUES ({", ".join("?" * len(columns))})
                        ON CONFLICT ({", ".join(keys)}) DO {otherwise}""",
                    [values.get(c) for c in columns],  # an old step does not know newer columns
                )
            except sqlite3.IntegrityError as error:
                name = values.get("name", "")
                raise CannotUndo(f"There is something else called {name} now.") from error
        if place == "own_place":
            places.add(dataset_id)
        if place in IN_TEXT:
            texts.add(dataset_id)
        elif place == "tag":
            texts.update(tagged(db, int(row_key)))  # its name is in their texts
        elif place == "theme_word":
            indexing.renew_word(db, row_key)
    for place in TABLES:
        if db.execute(f"PRAGMA foreign_key_check({place})").fetchone():
            raise CannotUndo("Something this step belongs to was removed since.")
    if any(row["place"] == "collection" for row in rows) and has_circle(db):
        raise CannotUndo("A later step put one of these projects into the other. Undo that first.")
    close_batch(db, batch_id)
    indexing.renew(db, sorted(texts))
    for dataset_id in places:
        placing.apply(db, dataset_id)


def has_circle(db: sqlite3.Connection) -> bool:
    """Whether a project lies in itself, by way of others."""
    above = dict(db.execute("SELECT id, parent_id FROM collection").fetchall())
    fine: set[int] = set()
    for project in above:
        way: set[int] = set()
        at: int | None = project
        while at is not None and at not in fine:
            if at in way:
                return True
            way.add(at)
            at = above.get(at)
        fine |= way
    return False


def is_used(db: sqlite3.Connection, place: str, row_key: str) -> bool:
    """Whether later steps hang on something that this one had made. Going first, it would take
    their work with it. A tag simply stays then; a project is too much to keep in silence."""
    if place == "tag":
        return bool(tagged(db, int(row_key)))
    if place == "map_content":
        worked_on = db.execute(
            "SELECT 1 FROM map_content WHERE map_id = ? AND revision > 1", (int(row_key),)
        ).fetchone()
        if worked_on:  # saving is not in the list of changes, so nothing could bring it back
            raise CannotUndo("This map has been worked on since. Delete it in the list of maps.")
        return False
    used = (
        place == "collection"
        and db.execute(
            """SELECT 1 FROM collection WHERE parent_id = ?1
           UNION ALL SELECT 1 FROM collection_item WHERE collection_id = ?1
           UNION ALL SELECT 1 FROM map WHERE project_id = ?1 LIMIT 1""",
            (int(row_key),),
        ).fetchone()
    )
    if used:
        raise CannotUndo("A later step uses this project. Undo that one first.")
    return False


def tagged(db: sqlite3.Connection, tag_id: int) -> list[int]:
    rows = db.execute("SELECT dataset_id FROM dataset_tag WHERE tag_id = ?", (tag_id,))
    return [row[0] for row in rows]
