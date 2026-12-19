"""Compares a folder with the catalogue and reads what is new or changed."""

import json
import os
import sqlite3
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

from geodacat.catalog.database import Catalogue, CatalogueError
from geodacat.crawl import jobs
from geodacat.crawl.grouping import Asset, group
from geodacat.crawl.listing import Rules, walk
from geodacat.crawl.readers import READER, TIME_LIMIT, Answer
from geodacat.ids import from_ns, new_uid, now
from geodacat.paths import extended

MAX_PROBLEMS = 1000


@dataclass
class Listing:
    """Outcome of comparing one source with the disk."""

    outcome: str = "complete"  # complete, partial (some folders could not be listed) or offline
    counts: Counter[str] = field(default_factory=Counter)  # new, changed, returned, ...
    problems: list[tuple[str, str]] = field(default_factory=list)


def add_source(catalogue: Catalogue, folder: Path) -> int:
    """Registers a folder, or returns the id it already has."""
    path = os.path.abspath(folder)  # noqa: PTH100  (resolve() would replace mapped drives)
    if not Path(extended(path)).is_dir():
        raise CatalogueError(f"The folder {path} was not found.")
    with catalogue.write() as db:
        for row in db.execute("SELECT id, path FROM source").fetchall():
            old, new = (p.rstrip("\\/").lower() + os.sep for p in (row["path"], path))
            if old == new:
                return int(row["id"])
            if new.startswith(old):
                raise CatalogueError(f"{path} is already covered by {row['path']}.")
            if old.startswith(new):
                raise CatalogueError(f"{path} contains {row['path']}, which is already added.")
        added = db.execute(
            "INSERT INTO source (uid, path, name, created_at) VALUES (?, ?, ?, ?)",
            (new_uid(), path, Path(path).name or path, now()),
        )
    assert added.lastrowid
    return added.lastrowid


def scan(
    catalogue: Catalogue,
    source_id: int,
    workers: int | None = None,
    stop: Event | None = None,
    on_listed: Callable[[Listing], None] = lambda listing: None,
    on_done: Callable[[jobs.Job, Answer], None] = lambda job, answer: None,
    command: tuple[str, ...] = READER,
    limit: float = TIME_LIMIT,
    thumbs: Path | None = None,
) -> Listing:
    """Lists the source, then reads everything that waits."""
    stop = stop or Event()
    listing = list_and_queue(catalogue, source_id)
    on_listed(listing)
    if listing.outcome != "offline":
        jobs.run(catalogue, workers, stop, on_done, command, limit, thumbs)
    with catalogue.write() as db:
        close_finished_runs(db)
    return listing


def list_and_queue(catalogue: Catalogue, source_id: int) -> Listing:
    """Lists a source and keeps a record of it. The record closes when all is read."""
    with catalogue.write() as db:
        db.execute(
            """UPDATE scan_run SET finished_at = ?, outcome = 'interrupted'
               WHERE source_id = ? AND finished_at IS NULL""",
            (now(), source_id),
        )
        run_id = db.execute(
            "INSERT INTO scan_run (source_id, started_at) VALUES (?, ?)", (source_id, now())
        ).lastrowid
    listing = list_source(catalogue, source_id)
    with catalogue.write() as db:
        db.execute(
            "UPDATE scan_run SET outcome = ?, counts = ?, problems = ? WHERE id = ?",
            (
                listing.outcome,
                json.dumps(listing.counts),
                json.dumps(listing.problems[:MAX_PROBLEMS], ensure_ascii=False),
                run_id,
            ),
        )
    return listing


def close_finished_runs(db: sqlite3.Connection) -> None:
    db.execute(
        """UPDATE scan_run SET finished_at = ?
           WHERE finished_at IS NULL AND outcome IS NOT NULL AND (outcome = 'offline' OR NOT EXISTS
             (SELECT 1 FROM job j JOIN asset a ON a.id = j.asset_id
              WHERE a.source_id = scan_run.source_id))""",
        (now(),),
    )


def close_interrupted_runs(db: sqlite3.Connection) -> None:
    """Runs whose listing never ended. Those that were still reading go on."""
    db.execute(
        """UPDATE scan_run SET finished_at = ?, outcome = 'interrupted'
           WHERE finished_at IS NULL AND outcome IS NULL""",
        (now(),),
    )


def list_source(catalogue: Catalogue, source_id: int) -> Listing:
    """Brings the list of assets up to date and queues what must be read. Opens no data file."""
    with catalogue.read() as db:
        source = db.execute("SELECT * FROM source WHERE id = ?", (source_id,)).fetchone()
    rules = Rules(json.loads(source["include"]), json.loads(source["exclude"]), source["max_depth"])
    result = Listing()
    found: dict[str, Asset] = {}
    files = 0
    for folder in walk(source["path"], rules, result.problems):
        files += len(folder.files)
        for asset in group(folder, rules):
            found[asset.path.lower()] = asset
    unlisted = [path.lower() for path, _ in result.problems]

    with catalogue.write() as db:
        rows = db.execute(
            "SELECT id, path, signature, state FROM asset WHERE source_id = ?", (source_id,)
        )
        known = {row["path"].lower(): row for row in rows}
        # An unplugged drive or a share without connection is absent, or present but empty.
        # Nothing is marked as missing then.
        emptied = files == 0 and any(row["state"] != "missing" for row in known.values())
        offline = "" in unlisted or emptied
        db.execute("UPDATE source SET online = ? WHERE id = ?", (not offline, source_id))
        if offline:
            result.outcome = "offline"
            return result
        if result.problems:
            result.outcome = "partial"

        folders = Folders(db, source_id, source["name"])
        for key, asset in found.items():
            result.counts[update(db, source_id, folders, asset, known.get(key))] += 1
        for key, row in known.items():
            if key not in found and row["state"] != "missing" and not is_under(key, unlisted):
                db.execute("UPDATE asset SET state = 'missing' WHERE id = ?", (row["id"],))
                db.execute("DELETE FROM job WHERE asset_id = ?", (row["id"],))
                result.counts["missing"] += 1
    return result


def is_under(path: str, folders: list[str]) -> bool:
    return any(path == f or path.startswith(f + "/") for f in folders)


def update(
    db: sqlite3.Connection,
    source_id: int,
    folders: "Folders",
    asset: Asset,
    row: sqlite3.Row | None,
) -> str:
    """Returns what happened to the asset: new, changed, returned or unchanged."""
    same = row is not None and row["signature"] == asset.signature
    if row is not None and same and row["state"] != "missing":
        return "unchanged"
    values: dict[str, str | int | None] = {
        "name": asset.name, "format": asset.format, "size": asset.size,
        "members": json.dumps(asset.members, ensure_ascii=False),
        "modified_at": from_ns(asset.modified_ns), "signature": asset.signature,
        "state": "cloud-only" if asset.cloud_only else "waiting", "problem": None,
    }  # fmt: skip
    if row is None:
        values |= {
            "uid": new_uid(), "source_id": source_id, "path": asset.path,
            "folder_id": folders.id_of(asset.folder),
        }  # fmt: skip
        added = db.execute(
            f"INSERT INTO asset ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
            tuple(values.values()),
        )
        assert added.lastrowid
        asset_id = added.lastrowid
    else:
        asset_id = int(row["id"])
        changes = ", ".join(f"{name} = ?" for name in values)
        db.execute(f"UPDATE asset SET {changes} WHERE id = ?", (*values.values(), asset_id))
    if asset.cloud_only:
        db.execute("DELETE FROM job WHERE asset_id = ?", (asset_id,))
    else:
        jobs.add(db, asset_id)
    return "new" if row is None else "returned" if same else "changed"


class Folders:
    """Creates folder rows when an asset needs them, so empty folders do not appear."""

    def __init__(self, db: sqlite3.Connection, source_id: int, source_name: str) -> None:
        self.db, self.source_id, self.source_name = db, source_id, source_name
        rows = db.execute("SELECT id, path FROM folder WHERE source_id = ?", (source_id,))
        self.ids = {row["path"].lower(): int(row["id"]) for row in rows}

    def id_of(self, path: str) -> int:
        if path.lower() in self.ids:
            return self.ids[path.lower()]
        parent, _, name = path.rpartition("/")
        parent_id = self.id_of(parent) if path else None
        added = self.db.execute(
            "INSERT INTO folder (source_id, parent_id, path, name) VALUES (?, ?, ?, ?)",
            (self.source_id, parent_id, path, name or self.source_name),
        )
        assert added.lastrowid
        self.ids[path.lower()] = added.lastrowid
        return added.lastrowid
