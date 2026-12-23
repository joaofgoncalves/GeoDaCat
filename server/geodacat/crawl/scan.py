"""Compares a folder with the catalogue and reads what is new or changed."""

import hashlib
import json
import os
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event
from typing import Any

from geodacat.catalog.database import LOCK, Catalogue, CatalogueError
from geodacat.crawl import jobs, moves
from geodacat.crawl.grouping import Asset, group
from geodacat.crawl.listing import Folder, Rules, join, walk
from geodacat.crawl.readers import READER, TIME_LIMIT, Answer, ReaderProcess
from geodacat.databases import FORMAT, Address, has_files, is_database
from geodacat.ids import from_ns, new_uid, now
from geodacat.mounts import drives_in
from geodacat.online import address as online
from geodacat.online import client, layers
from geodacat.organise.work import WORKED_WITH
from geodacat.paths import answers, extended, is_inside, key_of
from geodacat.scenes import FORMAT as SCENE

MAX_PROBLEMS = 1000
# When this many files and this share of a source are gone at once, the user is asked first.
HOLD_FROM = 20
HOLD_SHARE = 0.4


@dataclass
class Listing:
    """Outcome of comparing one source with the disk."""

    outcome: str = "complete"  # complete, partial (some folders could not be listed) or offline
    counts: Counter[str] = field(default_factory=Counter)  # new, changed, returned, ...
    problems: list[tuple[str, str]] = field(default_factory=list)


def add_source(catalogue: Catalogue, folder: Path) -> int:
    """Registers a folder, or returns the id it already has."""
    path = os.path.abspath(folder)  # noqa: PTH100  (resolve() would replace mapped drives)
    if os.name != "nt" and answers(path):
        path = os.path.realpath(path)  # only the real place says on which drive it is
    if not Path(extended(path)).is_dir():
        raise CatalogueError(f"The folder {path} was not found.")
    if all((Path(extended(path)) / name).is_file() for name in ("catalogue.sqlite", LOCK)):
        raise CatalogueError(f"In {path} lies a catalogue of GeoDaCat, not data of yours.")
    with catalogue.write() as db:
        for row in db.execute("SELECT id, path FROM source").fetchall():
            within, around = is_inside(path, row["path"]), is_inside(row["path"], path)
            if within and around:
                return int(row["id"])
            if within:
                raise CatalogueError(f"{path} is already covered by {row['path']}.")
            if around:
                raise CatalogueError(f"{path} contains {row['path']}, which is already added.")
        added = db.execute(
            "INSERT INTO source (uid, path, name, created_at) VALUES (?, ?, ?, ?)",
            (new_uid(), path, name_of(path), now()),
        )
    assert added.lastrowid
    return added.lastrowid


def name_of(path: str) -> str:
    r"""`GIS` for `\\NAS\GIS`, which Python takes for a drive without a name."""
    share = path.rstrip("\\").rpartition("\\")[2] if path.startswith("\\\\") else ""
    return Path(path).name or share or path


def add_database(catalogue: Catalogue, address: Address) -> int:
    with catalogue.write() as db:
        row = db.execute("SELECT id FROM source WHERE path = ?", (str(address),)).fetchone()
        if row:
            return int(row["id"])
        added = db.execute(
            "INSERT INTO source (uid, path, name, created_at) VALUES (?, ?, ?, ?)",
            (new_uid(), str(address), address.database, now()),
        )
    assert added.lastrowid
    return added.lastrowid


def add_service(
    catalogue: Catalogue, address: online.Address, name: str, options: layers.Options, shelf: str
) -> int:
    with catalogue.write() as db:
        values = (name, options.model_dump_json(), shelf)
        row = db.execute("SELECT id FROM source WHERE path = ?", (str(address),)).fetchone()
        if row:
            db.execute(
                "UPDATE source SET name = ?, service = ?, shelf = ? WHERE id = ?", (*values, row[0])
            )
            return int(row[0])
        added = db.execute(
            """INSERT INTO source (uid, path, name, service, shelf, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (new_uid(), str(address), *values, now()),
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


class Interrupted(Exception):
    """The program quits, or the catalogue is about to be replaced."""


def list_and_queue(
    catalogue: Catalogue, source_id: int, accept_missing: bool = False, stop: Event | None = None
) -> Listing:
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
    return list_source(catalogue, source_id, accept_missing, run_id, stop)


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


def list_source(
    catalogue: Catalogue,
    source_id: int,
    accept_missing: bool = False,
    run_id: int | None = None,
    stop: Event | None = None,
) -> Listing:
    """Brings the list of assets up to date and queues what must be read. Opens no data file.

    `accept_missing` is the user's word that files which are gone were really deleted.
    """
    with catalogue.read() as db:
        source = db.execute("SELECT * FROM source WHERE id = ?", (source_id,)).fetchone()
        paths = db.execute("SELECT path FROM asset WHERE source_id = ?", (source_id,)).fetchall()
    rules = Rules(json.loads(source["include"]), json.loads(source["exclude"]), source["max_depth"])
    result = Listing()
    found: dict[str, Asset] = {}
    files = 0
    if not has_files(source["path"]):
        if is_database(source["path"]):
            assets = tables_of(source["path"], result.problems)
        else:
            assets = layers_of(catalogue, source, result.problems)
        files = len(assets)
        found = {key_of(asset.path): asset for asset in assets}
    places: Iterable[Folder] = ()
    before: set[str] = set()
    if has_files(source["path"]):
        before = set(drives_in(source["path"]))
        if answers(source["path"]):
            places = walk(source["path"], rules, result.problems)
        else:
            result.problems.append(("", "The drive does not answer."))
    links = 0
    for folder in places:
        if stop and stop.is_set():
            raise Interrupted
        files += len(folder.files)
        links += folder.links
        for asset in group(folder, rules):
            if source["list_only"]:
                asset = replace(asset, cloud_only=True)
            found[key_of(asset.path)] = asset
    known = {key_of(row["path"]) for row in paths}
    new = found.keys() - known
    # Afterwards, because looking at a folder may be what connects its drive.
    drives = set(drives_in(source["path"])) if has_files(source["path"]) else set()
    familiar = known & found.keys()
    absent = before - drives
    for drive in set(json.loads(source["drives"])) - drives - absent:
        # Its files may lie on this computer by now.
        if not accept_missing and not any(is_under(key, [key_of(drive)]) for key in familiar):
            absent.add(drive)
    result.problems += [(drive, "The drive is not connected.") for drive in sorted(absent)]
    elsewhere = moves.elsewhere(catalogue, source_id, {found[key].signature for key in new})

    if stop and stop.is_set():
        raise Interrupted
    with catalogue.write() as db:
        compare(db, source, rules, files, found, elsewhere, accept_missing, result)
        if result.outcome != "offline":
            db.execute(
                "UPDATE source SET drives = ? WHERE id = ?",
                (json.dumps(sorted(drives | absent)), source_id),
            )
            if links:
                result.counts["links"] = links
        db.execute(
            "UPDATE scan_run SET outcome = ?, counts = ?, problems = ? WHERE id = ?",
            (
                result.outcome,
                json.dumps(result.counts),
                json.dumps(result.problems[:MAX_PROBLEMS], ensure_ascii=False),
                run_id,
            ),
        )
    return result


def same_tables(gone: dict[str, sqlite3.Row], fresh: list[Asset]) -> list[tuple[moves.Gone, Asset]]:
    """The number of a table in its database stays when it gets another name."""
    numbers = {row["members"]: row for row in gone.values()}
    found = []
    for asset in fresh:
        if row := numbers.get(json.dumps(asset.members)):
            old = moves.Gone(
                row["id"], row["source_id"], row["path"], row["name"], row["signature"]
            )
            found.append((old, asset))
    return found


def signature_of_table(table: dict[str, Any]) -> str:
    """Counters and columns. Another one means: read again."""
    parts = [str(table[key]) for key in ("oid", "file", "changes", "columns", "shapes")]
    if table["kind"] in ("v", "f", "p"):  # views and the like count nothing, so once a day
        parts.append(now()[:10])
    return hashlib.blake2b("|".join(parts).encode(), digest_size=16).hexdigest()


def tables_of(root: str, problems: list[tuple[str, str]]) -> list[Asset]:
    """The tables of a database in the place of files."""
    reader = ReaderProcess()
    try:
        answer = reader.ask({"do": "tables", "path": root})
    finally:
        reader.close()
    if answer["status"] != "read":
        problems.append(("", answer.get("problem") or "The database does not answer."))
        return []
    return [
        Asset(
            path=f"{t['schema']}/{t['name']}", folder=t["schema"], name=t["name"], format=FORMAT,
            members=(str(t["oid"]),), size=int(t["size"] or 0), modified_ns=time.time_ns(),
            signature=signature_of_table(t),             cloud_only=False,
        )
        for t in answer["tables"]
    ]  # fmt: skip


def layers_of(
    catalogue: Catalogue, source: sqlite3.Row, problems: list[tuple[str, str]]
) -> list[Asset]:
    """The chosen layers of a web service in the place of files."""
    options = layers.Options.model_validate_json(source["service"] or "{}")
    reader = ReaderProcess()
    try:
        service = client.of(catalogue).renew(source["path"], reader.ask, options)
    except client.Unanswered as error:
        problems.append(("", str(error)))
        return []
    finally:
        reader.close()
    return layers.assets_of(source["path"], service, options)


def compare(
    db: sqlite3.Connection,
    source: sqlite3.Row,
    rules: Rules,
    files: int,
    found: dict[str, Asset],
    elsewhere: list[moves.Gone],
    accept_missing: bool,
    result: Listing,
) -> None:
    source_id = source["id"]
    unlisted = [key_of(path) for path, _ in result.problems]
    rows = db.execute(
        """SELECT id, source_id, path, name, signature, state, fingerprint, problem, members
           FROM asset WHERE source_id = ?""",
        (source_id,),
    )
    known = {key_of(row["path"]): row for row in rows}
    present = sum(row["state"] != "missing" for row in known.values())
    # An unplugged drive or a share without connection is absent, or present but empty.
    # Nothing is marked as missing then.
    offline = "" in unlisted or (files == 0 and present > 0 and not accept_missing)
    db.execute("UPDATE source SET online = ? WHERE id = ?", (not offline, source_id))
    if offline:
        result.outcome = "offline"
        return
    if result.problems:
        result.outcome = "partial"

    folders = Folders(db, source_id, source["name"])
    gone = {
        key: row for key, row in known.items() if key not in found and not is_under(key, unlisted)
    }
    take_in(db, gone, found.values())
    fresh = [asset for key, asset in found.items() if key not in known]
    # A file that the user's rules leave out is still there, so nothing can have come from it.
    olds = [
        moves.Gone(row["id"], source_id, row["path"], row["name"], row["signature"])
        for row in gone.values()
        if rules.allows(row["path"])
    ]
    moved = set()
    in_database = is_database(source["path"])
    pairs = same_tables(gone, fresh) if in_database else moves.match([*olds, *elsewhere], fresh)
    for old, asset in pairs:
        follow(db, source_id, folders, old, asset)
        if in_database and asset.signature != old.signature:
            row = db.execute(
                "SELECT id, signature, state, fingerprint, problem FROM asset WHERE id = ?",
                (old.id,),
            ).fetchone()
            update(db, source_id, folders, asset, row)
        moved.add(key_of(asset.path))
        if old.source_id == source_id:
            del gone[key_of(old.path)]
        result.counts["moved"] += 1

    for key, asset in found.items():
        if key not in moved:
            result.counts[update(db, source_id, folders, asset, known.get(key))] += 1

    lost = [row for row in gone.values() if row["state"] != "missing"]
    doubtful = sum(rules.allows(row["path"]) for row in lost)
    hold = not accept_missing and doubtful >= HOLD_FROM and doubtful > HOLD_SHARE * present
    if hold:
        result.counts["held"] = doubtful
        lost = [row for row in lost if not rules.allows(row["path"])]
    for row in lost:
        db.execute("DELETE FROM job WHERE asset_id = ?", (row["id"],))
        db.execute(
            "UPDATE asset SET state = 'missing', missing_since = ? WHERE id = ?", (now(), row["id"])
        )
    if lost:
        result.counts["missing"] = len(lost)
    db.execute("UPDATE source SET held = ? WHERE id = ?", (doubtful if hold else 0, source_id))
    draw_what_is_back(db, source_id, found)
    folders.remove_empty()


def draw_what_is_back(db: sqlite3.Connection, source_id: int, found: dict[str, Asset]) -> None:
    """Pictures of files that were only in the cloud when it was their turn."""
    rows = db.execute(
        """SELECT p.dataset_id, a.path FROM preview p JOIN dataset d ON d.id = p.dataset_id
           JOIN asset a ON a.id = d.asset_id
           WHERE a.source_id = ? AND p.state = 'failed' AND p.problem = ?""",
        (source_id, jobs.IN_CLOUD),
    ).fetchall()
    for dataset_id, path in rows:
        if (asset := found.get(key_of(path))) and not asset.cloud_only:
            db.execute(
                """UPDATE preview SET state = 'waiting', attempts = 0, problem = NULL
                   WHERE dataset_id = ?""",
                (dataset_id,),
            )


def never_listed(db: sqlite3.Connection) -> list[int]:
    """Sources whose first listing did not come to an end, as when the computer was switched off.
    No schedule would do it for those that are only scanned by hand."""
    rows = db.execute(
        """SELECT id FROM source s WHERE online = 1 AND paused = 0 AND NOT EXISTS (
             SELECT 1 FROM scan_run r WHERE r.source_id = s.id
             AND r.outcome IN ('complete', 'partial')) AND EXISTS (
             SELECT 1 FROM scan_run r WHERE r.source_id = s.id AND r.outcome = 'interrupted')"""
    )
    return [row[0] for row in rows]


def take_in(db: sqlite3.Connection, gone: dict[str, sqlite3.Row], found: Iterable[Asset]) -> None:
    """Files that had entries of their own and now belong to the scene they are a part of.

    Their entries go, unless somebody added something to them. Those count as missing, with the
    reason, so that nothing a user wrote disappears by itself.
    """
    folders = tuple(f"{key_of(a.path)}/" for a in found if a.format == SCENE)
    parts = {key_of(join(a.folder, name)) for a in found if a.format == SCENE for name in a.members}
    taken = [gone.pop(k) for k in list(gone) if k in parts or k.startswith(folders)]
    marked = {
        row[0]
        for row in db.execute(
            f"""SELECT d.asset_id FROM dataset d
                WHERE d.asset_id IN (SELECT value FROM json_each(?)) AND {WORKED_WITH}""",
            (json.dumps([row["id"] for row in taken]),),
        )
    }
    for row in taken:
        if row["id"] not in marked:
            db.execute("DELETE FROM asset WHERE id = ?", (row["id"],))
        elif row["state"] != "missing":
            db.execute("DELETE FROM job WHERE asset_id = ?", (row["id"],))
            db.execute(
                "UPDATE asset SET state = 'missing', missing_since = ?, problem = ? WHERE id = ?",
                (now(), "This file is now shown as a part of its satellite scene.", row["id"]),
            )


def sources_with_scenes(db: sqlite3.Connection) -> list[int]:
    """Sources whose scenes were listed file by file, before GeoDaCat knew scenes."""
    rows = db.execute(
        """SELECT DISTINCT source_id FROM asset WHERE format <> ? AND state <> 'missing' AND (
             path LIKE '%.SAFE/%' OR path LIKE '%.SEN3/%' OR name GLOB 'L[COTEM]0[0-9]_L*_B*'
             OR name GLOB 'T[0-9][0-9][A-Z][A-Z][A-Z]_20*_B*')""",
        (SCENE,),
    )
    return [row[0] for row in rows]


def follow(
    db: sqlite3.Connection, source_id: int, folders: "Folders", old: moves.Gone, asset: Asset
) -> None:
    """Gives a file at a new place the entry it had before."""
    state, was_read = db.execute(
        "SELECT state, fingerprint IS NOT NULL AND problem IS NULL FROM asset WHERE id = ?",
        (old.id,),
    ).fetchone()
    if state in ("current", "missing") and was_read:
        state = "current"
    else:
        state = "cloud-only" if asset.cloud_only else "waiting"
    db.execute(
        """UPDATE asset SET source_id = ?, folder_id = ?, path = ?, name = ?, members = ?,
                            missing_since = NULL, problem = NULL, state = ? WHERE id = ?""",
        (
            source_id, folders.id_of(asset.folder), asset.path, asset.name,
            json.dumps(asset.members, ensure_ascii=False), state, old.id,
        ),
    )  # fmt: skip
    if state == "waiting":
        jobs.add(db, old.id)
    moves.forget_text(db, old.id)


def is_under(path: str, folders: list[str]) -> bool:
    return any(not f or path == f or path.startswith(f + "/") for f in folders)


def lost_its_drive(root: str, drives: str) -> bool:
    """Whether a source lay on a drive that is not connected now. Asks no drive."""
    return "" in json.loads(drives) and "" not in drives_in(root)


def update(
    db: sqlite3.Connection,
    source_id: int,
    folders: "Folders",
    asset: Asset,
    row: sqlite3.Row | None,
) -> str:
    """Returns what happened to the asset: new, changed, returned or unchanged."""
    same = row is not None and row["signature"] == asset.signature
    if row is not None and same:
        if row["state"] == "missing" and row["fingerprint"] and not row["problem"]:
            # Back where it was, and nothing about it has changed.
            db.execute(
                "UPDATE asset SET state = 'current', missing_since = NULL WHERE id = ?",
                (row["id"],),
            )
            return "returned"
        # The user may have switched "only list" on or off since.
        to_open = row["state"] == "cloud-only" and not asset.cloud_only
        not_to_open = row["state"] == "waiting" and asset.cloud_only
        if row["state"] != "missing" and not to_open and not not_to_open:
            return "unchanged"
    values: dict[str, str | int | None] = {
        "name": asset.name, "format": asset.format, "size": asset.size,
        "members": json.dumps(asset.members, ensure_ascii=False),
        "modified_at": from_ns(asset.modified_ns), "signature": asset.signature,
        "state": "cloud-only" if asset.cloud_only else "waiting", "problem": None,
        "missing_since": None,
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
        self.ids = {key_of(row["path"]): int(row["id"]) for row in rows}

    def id_of(self, path: str) -> int:
        if key_of(path) in self.ids:
            return self.ids[key_of(path)]
        parent, _, name = path.rpartition("/")
        parent_id = self.id_of(parent) if path else None
        added = self.db.execute(
            "INSERT INTO folder (source_id, parent_id, path, name) VALUES (?, ?, ?, ?)",
            (self.source_id, parent_id, path, name or self.source_name),
        )
        assert added.lastrowid
        self.ids[key_of(path)] = added.lastrowid
        return added.lastrowid

    def remove_empty(self) -> None:
        """Folders that were moved or whose files were all forgotten."""
        self.db.execute(
            """DELETE FROM folder WHERE source_id = ?1 AND path <> '' AND id NOT IN (
                 WITH RECURSIVE used(id) AS (
                   SELECT folder_id FROM asset WHERE source_id = ?1
                   UNION SELECT f.parent_id FROM folder f JOIN used u ON u.id = f.id
                         WHERE f.parent_id IS NOT NULL)
                 SELECT id FROM used)""",
            (self.source_id,),
        )
