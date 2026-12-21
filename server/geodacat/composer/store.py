"""Keeps maps in the catalogue (ADR 15)."""

import re
import sqlite3
from typing import Literal

from pydantic import BaseModel

from geodacat.composer import model
from geodacat.composer.model import FootprintLayer, MapDocument
from geodacat.errors import NotThere, Refused
from geodacat.ids import new_uid, now

LONGEST = 200  # letters of a name


class Outdated(Refused):
    status = 409


class MapEntry(BaseModel):
    uid: str
    name: str
    created_at: str
    changed_at: str
    layers: int
    width: float  # of the page
    height: float


class UsedDataset(BaseModel):
    """What has become of a dataset that a map shows."""

    uid: str
    name: str | None  # None when it has left the catalogue
    kind: str | None
    state: Literal["ready", "offline", "missing", "gone"]


class OpenedMap(BaseModel):
    uid: str
    name: str
    revision: int
    created_at: str
    changed_at: str
    document: MapDocument
    datasets: list[UsedDataset]


class Saved(BaseModel):
    revision: int
    changed_at: str


def listed(db: sqlite3.Connection) -> list[MapEntry]:
    """The one that was worked on last comes first."""
    rows = db.execute(
        """SELECT m.uid, m.name, m.created_at, c.changed_at,
                  json_array_length(c.document, '$.layers') AS layers,
                  c.document ->> '$.page.width' AS width, c.document ->> '$.page.height' AS height
           FROM map m JOIN map_content c ON c.map_id = m.id ORDER BY c.changed_at DESC, m.id DESC"""
    )
    return [MapEntry(**row) for row in rows]


def find(db: sqlite3.Connection, uid: str) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(
        """SELECT m.id, m.uid, m.name, m.created_at, c.changed_at, c.revision, c.document
           FROM map m JOIN map_content c ON c.map_id = m.id WHERE m.uid = ?""",
        (uid,),
    ).fetchone()
    if row is None:
        raise NotThere("This map no longer exists.")
    return row


def opened(db: sqlite3.Connection, uid: str) -> OpenedMap:
    row = find(db, uid)
    document = model.read(row["document"])
    return OpenedMap(
        uid=uid, name=row["name"], revision=row["revision"], created_at=row["created_at"],
        changed_at=row["changed_at"], document=document, datasets=used(db, document),
    )  # fmt: skip


def used(db: sqlite3.Connection, document: MapDocument) -> list[UsedDataset]:
    found = []
    for uid in document.datasets():
        row = db.execute(
            """SELECT coalesce(nullif(e.title, ''), d.name) AS name, d.kind, s.online,
                      a.state = 'missing' OR d.present = 0 AS is_missing
               FROM dataset d JOIN asset a ON a.id = d.asset_id JOIN source s ON s.id = a.source_id
               LEFT JOIN edit e ON e.dataset_id = d.id WHERE d.uid = ?""",
            (uid,),
        ).fetchone()
        state: Literal["ready", "offline", "missing", "gone"] = "gone"
        if row is not None:
            state = "missing" if row["is_missing"] else "ready" if row["online"] else "offline"
        found.append(
            UsedDataset(
                uid=uid, state=state, name=row["name"] if row else None,
                kind=row["kind"] if row else None,
            )
        )  # fmt: skip
    return found


def systems(db: sqlite3.Connection, document: MapDocument) -> list[str]:
    """The coordinate systems of the layers, top first, for a map that chooses its own."""
    found = []
    for layer in document.layers:
        if layer.visible and not isinstance(layer, FootprintLayer):
            row = db.execute(
                "SELECT crs_code FROM dataset WHERE uid = ? AND position = 'located'",
                (str(layer.dataset),),
            ).fetchone()
            if row and row[0]:
                found.append(str(row[0]))
    return found


def checked_name(name: str) -> str:
    """Two maps may have the same name, as two documents on a desk."""
    name = " ".join(name.split())[:LONGEST]
    if not name:
        raise Refused("A map needs a name.")
    return name


def add(db: sqlite3.Connection, name: str, document: MapDocument) -> str:
    uid, moment, text = new_uid(), now(), model.write(document)
    number = db.execute(
        "INSERT INTO map (uid, name, created_at) VALUES (?, ?, ?)",
        (uid, checked_name(name), moment),
    ).lastrowid
    db.execute(
        "INSERT INTO map_content (map_id, document, changed_at) VALUES (?, ?, ?)",
        (number, text, moment),
    )
    return uid


def save(db: sqlite3.Connection, uid: str, document: MapDocument, revision: int) -> Saved:
    """`revision` is the one that the changes were made on."""
    row = find(db, uid)
    if row["revision"] != revision:
        raise Outdated("This map was changed in another window since.")
    saved = Saved(revision=revision + 1, changed_at=now())
    db.execute(
        "UPDATE map_content SET document = ?, revision = ?, changed_at = ? WHERE map_id = ?",
        (model.write(document), saved.revision, saved.changed_at, row["id"]),
    )
    return saved


def rename(db: sqlite3.Connection, uid: str, name: str) -> None:
    db.execute("UPDATE map SET name = ? WHERE id = ?", (checked_name(name), find(db, uid)["id"]))


def copy(db: sqlite3.Connection, uid: str) -> tuple[str, str]:
    """A second map with the same content. Returns its id and its name."""
    row = find(db, uid)
    names = {other.casefold() for (other,) in db.execute("SELECT name FROM map")}
    plain = re.sub(r" \(\d+\)$", "", row["name"])[: LONGEST - 8]
    number = 2
    while f"{plain} ({number})".casefold() in names:
        number += 1
    name = f"{plain} ({number})"
    return add(db, name, model.read(row["document"])), name


def remove(db: sqlite3.Connection, uid: str) -> None:
    db.execute("DELETE FROM map WHERE id = ?", (find(db, uid)["id"],))
