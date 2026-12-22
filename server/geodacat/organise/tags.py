"""Tags: words that users put on datasets."""

import json
import sqlite3
import unicodedata
from collections.abc import Iterable
from typing import Any

from geodacat.catalog import indexing
from geodacat.errors import Refused
from geodacat.organise.changes import new_id, tagged

LONGEST = 60


def clean(name: str) -> str:
    name = unicodedata.normalize("NFC", " ".join(name.split()))
    name = "".join(c for c in name if c.isprintable())
    if not name:
        raise Refused("A tag needs a name.")
    if len(name) > LONGEST:
        raise Refused(f"A tag can have at most {LONGEST} letters.")
    return name


def key_of(name: str) -> str:
    return name.casefold()


def listed(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """All tags with the number of datasets that have them, also those that nothing has."""
    rows = db.execute(
        """SELECT t.id, t.name, count(d.id) AS datasets FROM tag t
           LEFT JOIN dataset_tag x ON x.tag_id = t.id
           LEFT JOIN dataset d ON d.id = x.dataset_id AND d.present = 1
           GROUP BY t.id ORDER BY t.key"""
    )
    return [dict(row) for row in rows]


def among(db: sqlite3.Connection, datasets: list[int]) -> list[dict[str, Any]]:
    """The tags that these datasets have, and how many of them have each."""
    rows = db.execute(
        """SELECT t.id, t.name, count(*) AS datasets
           FROM dataset_tag x JOIN tag t ON t.id = x.tag_id
           WHERE x.dataset_id IN (SELECT value FROM json_each(?)) GROUP BY t.id ORDER BY t.key""",
        (json.dumps(datasets),),
    )
    return [dict(row) for row in rows]


def id_of(db: sqlite3.Connection, name: str) -> int:
    """The tag of this name, made when it is new. Capitals make no difference."""
    row = db.execute("SELECT id FROM tag WHERE key = ?", (key_of(name),)).fetchone()
    if row:
        return int(row[0])
    added = new_id(db, "tag")
    db.execute("INSERT INTO tag (id, name, key) VALUES (?, ?, ?)", (added, name, key_of(name)))
    return added


def change(
    db: sqlite3.Connection, datasets: list[int], add: Iterable[str], remove: Iterable[str]
) -> int:
    """Puts tags on datasets and takes others away. Returns how many datasets changed."""
    ids = json.dumps(datasets)
    changed: set[int] = set()
    for name in dict.fromkeys(map(clean, add)):
        tag = id_of(db, name)
        rows = db.execute(
            """INSERT INTO dataset_tag (dataset_id, tag_id) SELECT value, ? FROM json_each(?)
               WHERE true ON CONFLICT DO NOTHING RETURNING dataset_id""",
            (tag, ids),
        ).fetchall()
        changed.update(row[0] for row in rows)
    for name in dict.fromkeys(map(clean, remove)):
        rows = db.execute(
            """DELETE FROM dataset_tag WHERE tag_id = (SELECT id FROM tag WHERE key = ?)
               AND dataset_id IN (SELECT value FROM json_each(?)) RETURNING dataset_id""",
            (key_of(name), ids),
        ).fetchall()
        changed.update(row[0] for row in rows)
    indexing.renew(db, sorted(changed))
    return len(changed)


def rename(db: sqlite3.Connection, tag_id: int, name: str) -> int:
    """Gives a tag another name. If a tag of that name exists, both become one."""
    name = clean(name)
    old = db.execute("SELECT name FROM tag WHERE id = ?", (tag_id,)).fetchone()[0]
    texts = tagged(db, tag_id)
    other = db.execute(
        "SELECT id, name FROM tag WHERE key = ? AND id <> ?", (key_of(name), tag_id)
    ).fetchone()
    if other:
        db.execute(
            """INSERT INTO dataset_tag (dataset_id, tag_id)
               SELECT dataset_id, ? FROM dataset_tag WHERE tag_id = ? ON CONFLICT DO NOTHING""",
            (other["id"], tag_id),
        )
        db.execute("DELETE FROM tag WHERE id = ?", (tag_id,))
        name, tag_id = other["name"], other["id"]
    else:
        db.execute("UPDATE tag SET name = ?, key = ? WHERE id = ?", (name, key_of(name), tag_id))
    rename_in_searches(db, old, name)
    indexing.renew(db, texts)
    return tag_id


def rename_in_searches(db: sqlite3.Connection, old: str, new: str) -> None:
    for row in db.execute("SELECT id, query FROM saved_search").fetchall():
        query = json.loads(row["query"])
        chosen = query.get("choices", {}).get("tag", [])
        if old in chosen:
            query["choices"]["tag"] = sorted({new if name == old else name for name in chosen})
            db.execute(
                "UPDATE saved_search SET query = ? WHERE id = ?",
                (json.dumps(query, ensure_ascii=False), row["id"]),
            )


def remove(db: sqlite3.Connection, tag_id: int) -> None:
    texts = tagged(db, tag_id)
    db.execute("DELETE FROM tag WHERE id = ?", (tag_id,))
    indexing.renew(db, texts)
