"""Keeps maps in the catalogue (ADR 15)."""

import base64
import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from pydantic import BaseModel

from geodacat.composer import draw, model
from geodacat.composer.model import FootprintLayer, MapDocument, ReliefLayer
from geodacat.errors import NotThere, Refused
from geodacat.ids import new_uid, now
from geodacat.organise import projects

LONGEST = 200  # letters of a name
ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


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
    project: int | None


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
    project: int | None


class Saved(BaseModel):
    revision: int
    changed_at: str


def listed(db: sqlite3.Connection) -> list[MapEntry]:
    """The one that was worked on last comes first."""
    rows = db.execute(
        """SELECT m.uid, m.name, m.created_at, m.project_id AS project, c.changed_at,
                  json_array_length(c.document, '$.layers') AS layers,
                  c.document ->> '$.page.width' AS width, c.document ->> '$.page.height' AS height
           FROM map m JOIN map_content c ON c.map_id = m.id ORDER BY c.changed_at DESC, m.id DESC"""
    )
    return [MapEntry(**row) for row in rows]


def find(db: sqlite3.Connection, uid: str) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(
        """SELECT m.id, m.uid, m.name, m.created_at, m.project_id, c.changed_at, c.revision,
                  c.document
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
        project=row["project_id"],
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
        if layer.visible and not isinstance(layer, (FootprintLayer, ReliefLayer)):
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


def add(
    db: sqlite3.Connection, name: str, document: MapDocument, project: int | None = None
) -> str:
    projects.check(db, project)
    uid, moment, text = new_uid(), now(), model.write(document)
    number = db.execute(
        "INSERT INTO map (uid, name, created_at, project_id) VALUES (?, ?, ?, ?)",
        (uid, checked_name(name), moment, project),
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
    for item in document.elements:
        if (
            isinstance(item, model.Logo)
            and item.picture
            and not db.execute(
                "SELECT 1 FROM map_picture WHERE map_id=? AND id=?", (row["id"], item.picture)
            ).fetchone()
        ):
            raise Refused("This logo is no longer available. Choose the picture again.")
    saved = Saved(revision=revision + 1, changed_at=now())
    db.execute(
        "UPDATE map_content SET document = ?, revision = ?, changed_at = ? WHERE map_id = ?",
        (model.write(document), saved.revision, saved.changed_at, row["id"]),
    )
    return saved


class MapName(BaseModel):
    uid: str
    name: str


def showing(db: sqlite3.Connection, uid: str) -> list[MapName]:
    """The maps with a layer of this dataset. An id of a dataset stands nowhere else in them."""
    rows = db.execute(
        """SELECT m.uid, m.name FROM map m JOIN map_content c ON c.map_id = m.id
           WHERE instr(c.document, ?) > 0 ORDER BY c.changed_at DESC, m.id DESC""",
        (uid,),
    )
    return [MapName(**dict(row)) for row in rows]


def exchange(
    db: sqlite3.Connection, uid: str, other: str, only: dict[str, list[str]] | None = None
) -> dict[str, list[str]]:
    """Puts another dataset in the place of one that goes. Returns the layers of each map that
    showed it, to be given as `only` when this is taken back."""
    changed: dict[str, list[str]] = {}
    for number, text in db.execute(
        "SELECT map_id, document FROM map_content WHERE instr(document, ?) > 0", (uid,)
    ).fetchall():
        document = json.loads(text)
        layers = [
            layer
            for layer in document["layers"]
            if uid in (layer.get("dataset"), *layer.get("datasets", []))
            and (only is None or layer["id"] in only.get(str(number), []))
        ]
        for layer in layers:
            if "dataset" in layer:
                layer["dataset"] = other
            else:
                shown = [other if one == uid else one for one in layer["datasets"]]
                layer["datasets"] = list(dict.fromkeys(shown))
        if layers:
            changed[str(number)] = [layer["id"] for layer in layers]
            db.execute(
                "UPDATE map_content SET document = ?, revision = revision + 1 WHERE map_id = ?",
                (json.dumps(document, ensure_ascii=False, separators=(",", ":")), number),
            )
    return changed


def would_lose(db: sqlite3.Connection, source: int | None, missing: bool) -> list[MapName]:
    """The maps that lose layers when a source, or all missing entries, leave the catalogue."""
    rows = db.execute(
        """SELECT d.uid FROM dataset d JOIN asset a ON a.id = d.asset_id
           WHERE (?1 IS NULL OR a.source_id = ?1)
             AND (?2 = 0 OR a.state = 'missing' OR d.present = 0)""",
        (source, int(missing)),
    )
    going = {row[0] for row in rows}
    found = []
    maps = db.execute(
        """SELECT m.uid, m.name, c.document FROM map m JOIN map_content c ON c.map_id = m.id
           ORDER BY c.changed_at DESC, m.id DESC"""
    )
    for row in maps:
        used = set(ID.findall(row["document"]))
        if used & going:
            found.append(MapName(uid=row["uid"], name=row["name"]))
    return found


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
    document = model.read(row["document"])
    made = add(db, name, document, row["project_id"])
    target = find(db, made)["id"]
    copied: dict[int, int] = {}
    for item in document.elements:
        if isinstance(item, model.Logo) and item.picture:
            if item.picture not in copied:
                saved = db.execute(
                    """INSERT INTO map_picture(map_id,width,height,pixels)
                      SELECT ?,width,height,pixels FROM map_picture
                      WHERE map_id=? AND id=? RETURNING id""",
                    (target, row["id"], item.picture),
                ).fetchone()
                if saved is None:
                    raise Refused("This logo is no longer available.")
                copied[item.picture] = saved[0]
            item.picture = copied[item.picture]
    if copied:
        db.execute(
            "UPDATE map_content SET document=? WHERE map_id=?", (model.write(document), target)
        )
    return made, name


def names(db: sqlite3.Connection, uids: list[str]) -> list[str]:
    """Of maps that are meant together. One that is gone stops the step."""
    return [str(find(db, uid)["name"]) for uid in uids]


def remove(db: sqlite3.Connection, uids: list[str]) -> int:
    done = db.execute(
        "DELETE FROM map WHERE uid IN (SELECT value FROM json_each(?))", (json.dumps(uids),)
    )
    return done.rowcount


def move(db: sqlite3.Connection, uids: list[str], project: int | None) -> int:
    """Puts maps into a project, or out of theirs. Returns how many were elsewhere before."""
    projects.check(db, project)
    done = db.execute(
        """UPDATE map SET project_id = ?1
           WHERE uid IN (SELECT value FROM json_each(?2)) AND project_id IS NOT ?1""",
        (project, json.dumps(uids)),
    )
    return done.rowcount


@dataclass
class Details:
    name: str = ""
    sources: str = ""
    web: tuple[str, ...] = ()  # credits of web services, which must stand on every map
    logos: dict[int, draw.Array] = field(default_factory=dict)


def details(db: sqlite3.Connection, document: MapDocument, name: str) -> Details:
    found = Details(name)
    for item in document.elements:
        if (
            isinstance(item, model.Logo)
            and item.visible
            and item.picture
            and item.picture not in found.logos
        ):
            row = db.execute(
                "SELECT width,height,pixels FROM map_picture WHERE id=?", (item.picture,)
            ).fetchone()
            if row:
                found.logos[item.picture] = np.frombuffer(
                    base64.b64decode(row["pixels"]), np.uint8
                ).reshape(row["height"], row["width"], 4)
    if any(
        isinstance(item, model.TextElement) and (item.kind == "sources" or "{sources}" in item.text)
        for item in document.elements
    ):
        credits: dict[str, None] = {}
        for layer in document.legend_layers():
            if not layer.visible:
                continue
            if isinstance(layer, ReliefLayer):
                continue
            uids = layer.datasets if isinstance(layer, FootprintLayer) else [layer.dataset]
            for uid in uids:
                row = db.execute(
                    """SELECT e.credit,d.facts,d.asset_id,d.name FROM dataset d
                       LEFT JOIN edit e ON d.id=e.dataset_id WHERE d.uid=?""",
                    (str(uid),),
                ).fetchone()
                if not row:
                    continue
                facts = json.loads(row["facts"])
                service = facts.get("service") or {}
                credit = row["credit"] or facts.get("copyright") or service.get("credit")
                if not credit:
                    credit = ", ".join(
                        v
                        for (data,) in db.execute(
                            "SELECT content FROM document WHERE asset_id=?", (row["asset_id"],)
                        )
                        for v in json.loads(data).get("organisations", [])
                    )
                credits[str(credit or row["name"])] = None
        found.sources = " · ".join(credits)[:5000]
    else:
        found.web = web_credits(db, document)
    return found


def web_credits(db: sqlite3.Connection, document: MapDocument) -> tuple[str, ...]:
    shown = {
        str(layer.dataset)
        for frame in document.frames
        for layer in document.shown(frame)
        if isinstance(layer, model.RasterLayer | model.VectorLayer)
    }
    rows = db.execute(
        """SELECT DISTINCT coalesce(nullif(e.credit, ''), d.facts ->> '$.service.credit') AS credit
           FROM dataset d LEFT JOIN edit e ON e.dataset_id = d.id
           WHERE d.uid IN (SELECT value FROM json_each(?)) AND d.facts ->> '$.service' IS NOT NULL
           ORDER BY credit""",
        (json.dumps(sorted(shown)),),
    )
    return tuple(row["credit"][:500] for row in rows if row["credit"])


class LayoutName(BaseModel):
    id: int
    name: str


def layouts(db: sqlite3.Connection) -> list[LayoutName]:
    return [
        LayoutName(**dict(row))
        for row in db.execute("SELECT id,name FROM map_template ORDER BY name")
    ]


def keep_layout(db: sqlite3.Connection, name: str, doc: MapDocument) -> None:
    if not any(f.role == "map" for f in doc.frames):
        raise Refused("Add a main map first.")
    template = doc.model_copy(deep=True)
    template.layers = []
    for frame in template.frames:
        frame.hidden_layers = []
        frame.notes = []
    for item in template.elements:
        if isinstance(item, model.Logo):
            item.picture = None
        if isinstance(item, model.Legend):
            item.entries = []
    try:
        db.execute(
            "INSERT INTO map_template(name,document) VALUES (?,?)", (name, model.write(template))
        )
    except sqlite3.IntegrityError as exc:
        raise Refused("Choose another template name.") from exc


def layout_row(db: sqlite3.Connection, number: int) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(
        "SELECT * FROM map_template WHERE id=?", (number,)
    ).fetchone()
    if not row:
        raise NotThere("That template has been removed.")
    return row


def apply_layout(db: sqlite3.Connection, number: int, doc: MapDocument) -> MapDocument:
    page = model.read(layout_row(db, number)["document"])
    taken = {x.id for x in [*page.frames, *page.elements]}
    page.layers = [x.model_copy(deep=True) for x in doc.layers]
    for layer in page.layers:
        if layer.id in taken:
            layer.id = "layer" + new_uid().replace("-", "")[:12]
    originals = [f for f in doc.frames if f.role == "map"]
    for i, frame in enumerate(f for f in page.frames if f.role == "map"):
        if originals:
            source = originals[i] if i < len(originals) else originals[0]
            frame.centre, frame.scale, frame.crs = source.centre, source.scale, source.crs
            frame.notes = source.notes
    logos = iter(x.picture for x in doc.elements if isinstance(x, model.Logo))
    for item in page.elements:
        if isinstance(item, model.Logo):
            item.picture = next(logos, None)
    return MapDocument.model_validate(page.model_dump())


def data_row(db: sqlite3.Connection, uid: str) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(
        "SELECT id,name,kind FROM dataset WHERE uid=?", (uid,)
    ).fetchone()
    if not row:
        raise NotThere("The dataset cannot be found.")
    return row


def remember(
    db: sqlite3.Connection, row: sqlite3.Row, layer: model.VectorLayer | model.RasterLayer
) -> None:
    if layer.kind != row["kind"] and not (layer.kind == "vector" and row["kind"] == "cad"):
        raise Refused("Choose a matching dataset.")
    db.execute(
        """INSERT INTO layer_style(dataset_id,style) VALUES (?,?)
        ON CONFLICT(dataset_id) DO UPDATE SET style=excluded.style""",
        (row["id"], layer.model_dump_json(include={"kind", "style", "opacity", "blend"})),
    )
