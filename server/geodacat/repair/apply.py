"""Carries out a repair that was tried before, and takes it back (ADR 13).

The old entry goes to the new place and keeps its ids, tags and projects. Where a scan had
already made a new entry for the file, what users did with that one is added to the old entry.
"""

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import shapely

from geodacat.catalog import footprints, indexing
from geodacat.catalog.database import Catalogue
from geodacat.composer import store
from geodacat.crawl import jobs, scan
from geodacat.crawl.moves import same_content
from geodacat.organise import placing
from geodacat.organise.changes import Batch, CannotUndo, close_batch, open_batch, recorded
from geodacat.organise.work import WORKED_WITH
from geodacat.paths import extended
from geodacat.repair.matching import Found, Pair, full_path
from geodacat.repair.trial import FilesTrial, SourceTrial, check_free

KINDS = ("repair", "source-moved")
ASSET = (
    "name", "path", "format", "members", "size", "modified_at", "signature", "fingerprint",
    "state", "problem", "read_at", "missing_since",
)  # fmt: skip
# Scanned columns of a dataset, to put back when its file had other content.
DATASET = (
    "layer", "name", "kind", "format", "present", "crs_code", "crs_name", "crs_wkt", "placement",
    "geometry_type", "feature_count", "width", "height", "band_count", "pixel_size", "facts",
    "position",
)  # fmt: skip


@dataclass
class Done:
    changed: int
    batch: Batch
    to_scan: list[int] = field(default_factory=list)


# ---------- a source that lies somewhere else ----------


def move_source(catalogue: Catalogue, trial: SourceTrial) -> Done:
    with catalogue.write() as db:
        check_free(db, trial.folder, trial.source_id)
        row = db.execute("SELECT * FROM source WHERE id = ?", (trial.source_id,)).fetchone()
        if row is None:
            raise CannotUndo("This folder is no longer in the catalogue.")
        detail = {"name": row["name"], "from": row["path"], "to": trial.folder}
        with recorded(db, "source-moved", triggers=False, **detail) as batch:
            before = {key: row[key] for key in ("path", "network_path", "online")}
            remember(db, batch, "source", row["uid"], before)
            db.execute(
                "UPDATE source SET path = ?, network_path = NULL, online = 1 WHERE id = ?",
                (trial.folder, trial.source_id),
            )
    return Done(trial.same + trial.changed, batch, [trial.source_id])


def remember(db: sqlite3.Connection, batch: Batch, place: str, key: str, before: Any) -> None:
    db.execute(
        "INSERT INTO change_row (batch_id, place, row_key, before) VALUES (?, ?, ?, ?)",
        (batch.id, place, key, json.dumps(before, ensure_ascii=False)),
    )


# ---------- files that lie somewhere else ----------


def move_files(catalogue: Catalogue, trial: FilesTrial, pairs: list[Pair]) -> Done:
    """Pairs that no longer hold, because something changed since the trial, are left out."""
    pairs = [pair for pair in pairs if is_there(pair.found)]
    added = None
    source_id = trial.source_id
    if trial.folder and source_id is None and pairs:
        source_id = added = scan.add_source(catalogue, Path(trial.folder))
    with catalogue.write() as db:
        first = pairs[0] if pairs else None
        detail = {
            "name": first.lost.name if first else "",
            "to": trial.folder or (full_path(first.found.root, "") if first else ""),
            "added": added,
        }
        with recorded(db, "repair", triggers=False, **detail) as batch:
            folders: dict[int, scan.Folders] = {}
            changed = 0
            for pair in pairs:
                where = pair.found.source_id or source_id
                assert where
                changed += move_file(db, batch, pair, where, folders)
            db.execute(
                "UPDATE change_batch SET detail = json_set(detail, '$.count', ?) WHERE id = ?",
                (changed, batch.id),
            )
    return Done(changed, batch, [added] if added else [])


def is_there(found: Found) -> bool:
    return Path(extended(full_path(found.root, found.path))).exists()


def move_file(
    db: sqlite3.Connection,
    batch: Batch,
    pair: Pair,
    source_id: int,
    folders: dict[int, scan.Folders],
) -> bool:
    old = db.execute(
        """SELECT a.*, s.uid AS source FROM asset a JOIN source s ON s.id = a.source_id
           WHERE a.id = ? AND a.uid = ? AND a.path = ?""",
        (pair.lost.id, pair.lost.uid, pair.lost.path),
    ).fetchone()
    new = db.execute(
        "SELECT * FROM asset WHERE source_id = ? AND path = ?", (source_id, pair.found.path)
    ).fetchone()
    if old is None or (new and (new["id"] == old["id"] or new["state"] == "missing")):
        return False
    found = pair.found
    same = old["signature"] == found.signature or (
        new is not None
        and new["fingerprint"]
        and old["fingerprint"]
        and same_content(new["fingerprint"], old["fingerprint"])
    )
    was_read = old["fingerprint"] is not None and old["problem"] is None
    keeps = bool(same and was_read and old["name"] == found.name)
    record: dict[str, Any] = {
        "source": old["source"],
        "asset": {key: old[key] for key in ASSET},
        "datasets": [] if keeps or old["size"] == found.size else contents(db, old["id"]),
        "replaced": None,
    }
    if new:
        record["replaced"] = join(db, old["id"], new)
        folder_id = new["folder_id"]
    else:
        if source_id not in folders:
            name = db.execute("SELECT name FROM source WHERE id = ?", (source_id,)).fetchone()[0]
            folders[source_id] = scan.Folders(db, source_id, name)
        folder_id = folders[source_id].id_of(found.folder)
    state = "cloud-only" if found.cloud_only else "current" if keeps else "waiting"
    db.execute(
        """UPDATE asset SET source_id = ?, folder_id = ?, path = ?, name = ?, format = ?,
             members = ?, size = ?, modified_at = ?, signature = ?, state = ?, problem = NULL,
             missing_since = NULL WHERE id = ?""",
        (
            source_id, folder_id, found.path, found.name, found.format,
            json.dumps(found.members, ensure_ascii=False), found.size, found.modified_at,
            found.signature, state, old["id"],
        ),
    )  # fmt: skip
    db.execute("DELETE FROM job WHERE asset_id = ?", (old["id"],))
    if state == "waiting":
        jobs.add(db, old["id"])
    db.execute("UPDATE dataset SET indexed = 0 WHERE asset_id = ?", (old["id"],))
    remember(db, batch, "repair", old["uid"], record)
    return True


def contents(db: sqlite3.Connection, asset_id: int) -> list[dict[str, Any]]:
    """What was known about a file that now has other content."""
    found = []
    for row in db.execute(
        f"SELECT id, uid, {', '.join(DATASET)} FROM dataset WHERE asset_id = ?", (asset_id,)
    ).fetchall():
        shapes = db.execute(
            "SELECT shape FROM footprint_part WHERE dataset_id = ? ORDER BY id", (row["id"],)
        )
        kept = {key: row[key] for key in ("uid", *DATASET)}
        found.append(kept | {"shapes": [shape.hex() for (shape,) in shapes]})
    return found


def join(db: sqlite3.Connection, old_id: int, new: sqlite3.Row) -> dict[str, Any]:
    """Gives the old entry what users did with the new one, which then goes."""
    datasets = []
    for row in db.execute(
        "SELECT id, uid, layer, name, kind, format FROM dataset WHERE asset_id = ?", (new["id"],)
    ).fetchall():
        own = own_data(db, row["id"])
        kept = dict(row) | {"own": own, "to": None, "given": None}
        del kept["id"]
        target = db.execute(
            "SELECT id, uid FROM dataset WHERE asset_id = ? AND layer = ?", (old_id, row["layer"])
        ).fetchone()
        if target:
            kept["to"], kept["given"] = target["uid"], give(db, target["id"], own)
            kept["maps"] = store.exchange(db, row["uid"], target["uid"])
        else:
            db.execute("UPDATE dataset SET asset_id = ? WHERE id = ?", (old_id, row["id"]))
        datasets.append(kept)
    db.execute("DELETE FROM asset WHERE id = ?", (new["id"],))
    return {"uid": new["uid"], "cloud_only": new["state"] == "cloud-only", "datasets": datasets}


PLACE = ("crs", "crs_name", "ring", "position", "changed_at")
EDIT = ("title", "description", "theme", "year", "dated", "credit", "licence", "link", "changed_at")


def own_data(db: sqlite3.Connection, dataset_id: int) -> dict[str, Any]:
    tags = db.execute("SELECT tag_id FROM dataset_tag WHERE dataset_id = ?", (dataset_id,))
    projects = db.execute(
        """SELECT c.uid FROM collection_item i JOIN collection c ON c.id = i.collection_id
           WHERE i.dataset_id = ?""",
        (dataset_id,),
    )
    edit = db.execute(
        f"SELECT {', '.join(EDIT)} FROM edit WHERE dataset_id = ?", (dataset_id,)
    ).fetchone()
    place = db.execute(
        f"SELECT {', '.join(PLACE)} FROM own_place WHERE dataset_id = ?", (dataset_id,)
    ).fetchone()
    style = db.execute(
        "SELECT style FROM layer_style WHERE dataset_id = ?", (dataset_id,)
    ).fetchone()
    return {
        "tags": [row[0] for row in tags],
        "projects": [row[0] for row in projects],
        "edit": dict(edit) if edit else None,
        "place": dict(place) if place else None,
        "style": style[0] if style else None,
    }


def give(db: sqlite3.Connection, dataset_id: int, own: dict[str, Any]) -> dict[str, Any]:
    """Adds what users did with one dataset to another. Returns what that did not have before."""
    tags = [
        tag
        for tag in own["tags"]
        if db.execute(
            """INSERT INTO dataset_tag SELECT ?, id FROM tag WHERE id = ? ON CONFLICT DO NOTHING""",
            (dataset_id, tag),
        ).rowcount
    ]
    projects = [
        project
        for project in own["projects"]
        if db.execute(
            """INSERT INTO collection_item SELECT id, ? FROM collection WHERE uid = ?
               ON CONFLICT DO NOTHING""",
            (dataset_id, project),
        ).rowcount
    ]
    edited = (
        own["edit"]
        and db.execute(
            f"""INSERT INTO edit (dataset_id, {", ".join(EDIT)})
            VALUES (?, {", ".join("?" * len(EDIT))}) ON CONFLICT DO NOTHING""",
            (dataset_id, *(own["edit"][key] for key in EDIT)),
        ).rowcount
    )
    placed = (
        own.get("place")
        and db.execute(
            f"""INSERT INTO own_place (dataset_id, {", ".join(PLACE)})
            VALUES (?, {", ".join("?" * len(PLACE))}) ON CONFLICT DO NOTHING""",
            (dataset_id, *(own["place"][key] for key in PLACE)),
        ).rowcount
    )
    if placed:
        placing.apply(db, dataset_id)
    styled = (
        own.get("style")
        and db.execute(
            "INSERT INTO layer_style VALUES (?, ?) ON CONFLICT DO NOTHING",
            (dataset_id, own["style"]),
        ).rowcount
    )
    return {
        "tags": tags, "projects": projects, "edit": bool(edited), "place": bool(placed),
        "style": bool(styled),
    }  # fmt: skip


def take(db: sqlite3.Connection, dataset_id: int, given: dict[str, Any]) -> None:
    for tag in given["tags"]:
        db.execute("DELETE FROM dataset_tag WHERE dataset_id = ? AND tag_id = ?", (dataset_id, tag))
    for project in given["projects"]:
        db.execute(
            """DELETE FROM collection_item WHERE dataset_id = ?
               AND collection_id = (SELECT id FROM collection WHERE uid = ?)""",
            (dataset_id, project),
        )
    if given["edit"]:
        db.execute("DELETE FROM edit WHERE dataset_id = ?", (dataset_id,))
    if given.get("place"):
        db.execute("DELETE FROM own_place WHERE dataset_id = ?", (dataset_id,))
        placing.apply(db, dataset_id)
    if given.get("style"):
        db.execute("DELETE FROM layer_style WHERE dataset_id = ?", (dataset_id,))


# ---------- taking it back ----------


def undo(db: sqlite3.Connection, batch_id: int) -> list[int]:
    """Puts entries back where they were. Returns the sources that should be scanned."""
    batch = open_batch(db, batch_id)
    rows = db.execute(
        "SELECT row_key, before FROM change_row WHERE batch_id = ? ORDER BY id DESC", (batch_id,)
    ).fetchall()
    detail = json.loads(batch["detail"])
    if batch["what"] == "source-moved":
        to_scan = [source_back(db, uid, json.loads(before)) for uid, before in rows]
    else:
        folders: dict[int, scan.Folders] = {}
        for uid, before in rows:
            file_back(db, uid, json.loads(before), folders)
        to_scan = []
        if detail.get("added"):
            forget_source(db, detail["added"], detail["to"])
        for place in folders.values():
            place.remove_empty()
    close_batch(db, batch_id)
    return to_scan


def source_back(db: sqlite3.Connection, uid: str, before: dict[str, Any]) -> int:
    row = db.execute("SELECT id FROM source WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise CannotUndo("This folder is no longer in the catalogue.")
    check_free(db, before["path"], row["id"])
    db.execute(
        "UPDATE source SET path = ?, network_path = ?, online = ? WHERE id = ?",
        (before["path"], before["network_path"], before["online"], row["id"]),
    )
    return int(row["id"])


def file_back(
    db: sqlite3.Connection, uid: str, before: dict[str, Any], folders: dict[int, scan.Folders]
) -> None:
    asset = db.execute("SELECT * FROM asset WHERE uid = ?", (uid,)).fetchone()
    if asset is None:
        return  # its entry was removed since
    source = db.execute("SELECT id, name FROM source WHERE uid = ?", (before["source"],)).fetchone()
    if source is None:
        raise CannotUndo("The folder it came from is no longer in the catalogue.")
    values = before["asset"]
    other = db.execute(
        "SELECT 1 FROM asset WHERE source_id = ? AND path = ? AND id <> ?",
        (source["id"], values["path"], asset["id"]),
    ).fetchone()
    if other:
        raise CannotUndo(f"There is another file at {values['path']} now.")
    if source["id"] not in folders:
        folders[source["id"]] = scan.Folders(db, source["id"], source["name"])
    parent = values["path"].rpartition("/")[0]
    db.execute(
        f"""UPDATE asset SET source_id = ?, folder_id = ?, {", ".join(f"{c} = ?" for c in ASSET)}
            WHERE id = ?""",
        (
            source["id"], folders[source["id"]].id_of(parent), *(values[c] for c in ASSET),
            asset["id"],
        ),
    )  # fmt: skip
    db.execute("DELETE FROM job WHERE asset_id = ?", (asset["id"],))
    if values["state"] == "waiting":
        jobs.add(db, asset["id"])
    for kept in before["datasets"]:
        content_back(db, kept)
    if before["replaced"]:
        replaced_back(db, asset, before["replaced"])
    db.execute("UPDATE dataset SET indexed = 0 WHERE asset_id = ?", (asset["id"],))


def content_back(db: sqlite3.Connection, kept: dict[str, Any]) -> None:
    row = db.execute(
        f"""UPDATE dataset SET {", ".join(f"{c} = ?" for c in DATASET)} WHERE uid = ?
            RETURNING id""",
        (*(kept[c] for c in DATASET), kept["uid"]),
    ).fetchone()
    if row:
        shapes = [shapely.from_wkb(bytes.fromhex(shape)) for shape in kept["shapes"]]
        footprints.store(db, row["id"], shapely.MultiPolygon(shapes) if shapes else None)


def replaced_back(db: sqlite3.Connection, asset: sqlite3.Row, replaced: dict[str, Any]) -> None:
    """The entry that a scan had made for the file at its new place. `asset` is the state in which
    the repaired entry stood there. The file is read again, which finds all facts."""
    keys = ("source_id", "folder_id", "path", "name", "format", "members", "size", "modified_at",
            "signature")  # fmt: skip
    state = "cloud-only" if replaced["cloud_only"] else "waiting"
    added = db.execute(
        f"""INSERT INTO asset (uid, state, {", ".join(keys)})
            VALUES (?, ?, {", ".join("?" * len(keys))})""",
        (replaced["uid"], state, *(asset[key] for key in keys)),
    ).lastrowid
    assert added
    if state == "waiting":
        jobs.add(db, added)
    for kept in replaced["datasets"]:
        row = db.execute("SELECT id FROM dataset WHERE uid = ?", (kept["uid"],)).fetchone()
        if row:  # it had gone over as it was
            db.execute("UPDATE dataset SET asset_id = ? WHERE id = ?", (added, row["id"]))
            indexing.renew(db, [row["id"]])
            continue
        dataset = db.execute(
            """INSERT INTO dataset (uid, asset_id, layer, name, kind, format, placement, facts)
               VALUES (?, ?, ?, ?, ?, ?, 'none', '{}')""",
            (kept["uid"], added, kept["layer"], kept["name"], kept["kind"], kept["format"]),
        ).lastrowid
        assert dataset
        give(db, dataset, kept["own"])
        if kept["to"]:
            target = db.execute("SELECT id FROM dataset WHERE uid = ?", (kept["to"],)).fetchone()
            if target:
                take(db, target["id"], kept["given"])
                store.exchange(db, kept["to"], kept["uid"], kept.get("maps", {}))


def forget_source(db: sqlite3.Connection, source_id: int, path: str) -> None:
    """The repair had added it. It stays when somebody has worked with its data since."""
    in_use = db.execute(
        f"""SELECT 1 FROM asset a JOIN dataset d ON d.asset_id = a.id
            WHERE a.source_id = ? AND {WORKED_WITH} LIMIT 1""",
        (source_id,),
    ).fetchone()
    if not in_use:
        db.execute("DELETE FROM source WHERE id = ? AND path = ?", (source_id, path))
