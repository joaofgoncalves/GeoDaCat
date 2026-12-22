"""Looks for lost files and says what a repair would do. Changes nothing."""

import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from geodacat.catalog.database import Catalogue
from geodacat.crawl.grouping import Asset, group
from geodacat.crawl.listing import Rules, walk
from geodacat.databases import has_files, is_database
from geodacat.errors import NotThere, Refused
from geodacat.ids import from_ns
from geodacat.paths import extended
from geodacat.repair.matching import Found, Level, Lost, Matcher, Pair, Plan

Progress = Callable[[int], None]  # gets the number of files seen; raises to stop


@dataclass
class SourceTrial:
    """What would be found if a source lay in another folder."""

    source_id: int
    folder: str
    same: int = 0
    changed: int = 0
    lost: list[str] = field(default_factory=list)
    new: int = 0
    better: str | None = None  # a folder near it that fits better


@dataclass
class FilesTrial:
    """What would be found if lost files were searched in a folder."""

    folder: str  # empty: everywhere in the catalogue
    plan: Plan
    source_id: int | None  # the source the folder is in; None means it would be added


def rules_of(source: sqlite3.Row) -> Rules:
    return Rules(json.loads(source["include"]), json.loads(source["exclude"]), source["max_depth"])


def made_at(uid: str) -> str:
    """A uid begins with the moment it was made."""
    milliseconds = int(uid.replace("-", "")[:12], 16)
    return datetime.fromtimestamp(milliseconds / 1000, UTC).isoformat(timespec="seconds")


def assets_in(folder: str, rules: Rules, progress: Progress) -> list[Asset]:
    if not Path(extended(folder)).is_dir():
        raise Refused(f"{folder} was not found.")
    problems: list[tuple[str, str]] = []
    found: list[Asset] = []
    files = 0
    for place in walk(folder, rules, problems):
        files += len(place.files)
        found += group(place, rules)
        progress(files)
    if any(path == "" for path, _ in problems):
        raise Refused(f"{folder} cannot be opened: {problems[0][1]}.")
    return found


# ---------- a source that lies somewhere else ----------


def try_source(
    catalogue: Catalogue, source_id: int, folder: str, progress: Progress
) -> SourceTrial:
    with catalogue.read() as db:
        source = db.execute("SELECT * FROM source WHERE id = ?", (source_id,)).fetchone()
        if source is None:
            raise NotThere("This folder is no longer in the catalogue.")
        if not has_files(source["path"]):
            what = "A database" if is_database(source["path"]) else "A web service"
            raise Refused(f"{what} is not a folder. Remove it and add the other one.")
        check_free(db, folder, source_id)
        known = {
            path.lower(): (path, signature)
            for path, signature in db.execute(
                "SELECT path, signature FROM asset WHERE source_id = ?", (source_id,)
            )
        }
    assets = assets_in(folder, rules_of(source), progress)
    result = SourceTrial(source_id, folder)
    there = set()
    for asset in assets:
        key = asset.path.lower()
        there.add(key)
        if key not in known:
            result.new += 1
        elif known[key][1] == asset.signature:
            result.same += 1
        else:
            result.changed += 1
    result.lost = sorted(path for key, (path, _) in known.items() if key not in there)
    result.better = better_folder(folder, known, (asset.path for asset in assets))
    return result


def better_folder(folder: str, known: Iterable[str], there: Iterable[str]) -> str | None:
    """Somebody may have picked the folder above the right one, or the one below it."""
    wanted = set(known)
    hits = 0
    by_name: dict[str, list[str]] = {}
    for path in there:
        hits += path.lower() in wanted
        by_name.setdefault(path.rsplit("/", 1)[-1].lower(), []).append(path)
    above: Counter[str] = Counter()
    below: Counter[str] = Counter()
    for path in wanted:
        for other in by_name.get(path.rsplit("/", 1)[-1], ())[:20]:
            if other.lower().endswith("/" + path):
                above[other[: -len(path) - 1]] += 1
            elif path.endswith("/" + other.lower()):
                below[path[: -len(other) - 1]] += 1
    if above and above.most_common(1)[0][1] > hits:
        return str(Path(folder, above.most_common(1)[0][0]))
    if below and below.most_common(1)[0][1] > hits:
        inside = below.most_common(1)[0][0].split("/")
        place = Path(folder)
        if [p.lower() for p in place.parts[-len(inside) :]] == inside:
            return str(place.parents[len(inside) - 1])
    return None


def check_free(db: sqlite3.Connection, folder: str, itself: int | None = None) -> None:
    """A source may not lie in another one, nor around it."""
    new = folder.rstrip("\\/").lower() + "\\"
    for row in db.execute("SELECT id, path FROM source").fetchall():
        old = row["path"].rstrip("\\/").lower() + "\\"
        if row["id"] != itself and (old.startswith(new) or new.startswith(old)):
            raise Refused(f"{folder} overlaps {row['path']}, which is in the catalogue already.")


# ---------- files that lie somewhere else ----------


def lost_files(db: sqlite3.Connection, source: int | None, asset: str | None) -> list[Lost]:
    """Missing files, and all files of a source that cannot be reached, if it was asked for."""
    rows = db.execute(
        """SELECT a.id, a.uid, a.source_id, s.path AS root, a.path, a.name, a.format, a.size,
                  a.signature, a.fingerprint,
                  coalesce(CASE WHEN a.missing_since IS NULL
                    THEN (SELECT max(started_at) FROM scan_run r WHERE r.source_id = s.id
                            AND r.outcome IN ('complete', 'partial'))
                    -- The last scan before that was the one that noticed.
                    ELSE (SELECT started_at FROM scan_run r WHERE r.source_id = s.id
                            AND r.outcome IN ('complete', 'partial')
                            AND r.started_at <= a.missing_since
                          ORDER BY started_at DESC, id DESC LIMIT 1 OFFSET 1) END, '') AS seen_at
           FROM asset a JOIN source s ON s.id = a.source_id
           WHERE (?1 IS NULL OR s.id = ?1) AND (?2 IS NULL OR a.uid = ?2)
             AND (a.state = 'missing' OR s.online = 0 AND coalesce(?1, ?2) IS NOT NULL)
             AND a.state <> 'not-spatial' ORDER BY a.id""",
        (source, asset),
    )
    return [Lost(**dict(row)) for row in rows]


ENTRY = """SELECT a.id, a.uid, a.source_id, s.path AS root, a.path, f.path AS folder, a.name,
                  a.format, a.members, a.size, a.modified_at, a.signature, a.fingerprint, a.state
           FROM asset a JOIN source s ON s.id = a.source_id JOIN folder f ON f.id = a.folder_id"""


def known_files(db: sqlite3.Connection) -> list[Found]:
    """Files that the catalogue has in some other place, and that are there."""
    rows = db.execute(f"{ENTRY} WHERE s.online = 1 AND a.state NOT IN ('missing', 'not-spatial')")
    return [
        Found(
            root=row["root"], path=row["path"], folder=row["folder"], name=row["name"],
            format=row["format"], members=tuple(json.loads(row["members"])), size=row["size"],
            modified_at=row["modified_at"], signature=row["signature"],
            cloud_only=row["state"] == "cloud-only", source_id=row["source_id"], entry=row["id"],
            fingerprint=row["fingerprint"], made_at=made_at(row["uid"]),
        )
        for row in rows
    ]  # fmt: skip


def source_around(db: sqlite3.Connection, folder: str) -> sqlite3.Row | None:
    place = folder.rstrip("\\/").lower() + "\\"
    for row in db.execute("SELECT * FROM source").fetchall():
        if place.startswith(row["path"].rstrip("\\/").lower() + "\\"):
            return row  # type: ignore[no-any-return]
    return None


def files_in(
    catalogue: Catalogue, folder: str, progress: Progress
) -> tuple[list[Found], int | None]:
    """The files in a folder, joined with what the catalogue knows about them."""
    with catalogue.read() as db:
        source = source_around(db, folder)
        if source is None:
            check_free(db, folder)
            assets = None
        else:
            assets = {
                row["path"].lower(): row
                for row in db.execute(f"{ENTRY} WHERE a.source_id = ?", (source["id"],))
            }
    if source is None or assets is None:
        return [as_found(a, folder, None) for a in assets_in(folder, Rules(), progress)], None
    root = source["path"].rstrip("\\/")
    inside = folder.rstrip("\\/")[len(root) + 1 :].replace("\\", "/")
    rules = rules_of(source)
    found = []
    for asset in assets_in(folder, Rules(), progress):
        moved = below(asset, inside)
        row = assets.get(moved.path.lower())
        if rules.allows(moved.path) and not (row and row["state"] == "missing"):
            found.append(as_found(moved, source["path"], source["id"], row))
    return found, source["id"]


def below(asset: Asset, folder: str) -> Asset:
    """The same file, seen from the source and not from the folder in it."""
    if not folder:
        return asset
    return Asset(
        path=f"{folder}/{asset.path}",
        folder=f"{folder}/{asset.folder}" if asset.folder else folder,
        name=asset.name, format=asset.format, members=asset.members, size=asset.size,
        modified_ns=asset.modified_ns, signature=asset.signature, cloud_only=asset.cloud_only,
    )  # fmt: skip


def as_found(
    asset: Asset, root: str, source_id: int | None, row: sqlite3.Row | None = None
) -> Found:
    # What the catalogue knows about the content only counts while the file is the same.
    same = row is not None and row["signature"] == asset.signature
    return Found(
        root=root, path=asset.path, folder=asset.folder, name=asset.name, format=asset.format,
        members=asset.members, size=asset.size, modified_at=from_ns(asset.modified_ns),
        signature=asset.signature, cloud_only=asset.cloud_only, source_id=source_id,
        entry=row["id"] if row else None,
        fingerprint=row["fingerprint"] if row and same else None,
        made_at=made_at(row["uid"]) if row else "",
    )  # fmt: skip


def try_files(
    catalogue: Catalogue,
    source: int | None,
    asset: str | None,
    folder: str,
    progress: Progress,
) -> FilesTrial:
    with catalogue.read() as db:
        losts = lost_files(db, source, asset)
        candidates = known_files(db) if not folder else []
    if not losts:
        raise Refused("None of these files is missing.")
    source_id = None
    if folder:
        candidates, source_id = files_in(catalogue, folder, progress)
    return FilesTrial(folder, Matcher(candidates).match(losts), source_id)


# ---------- one file, chosen by hand ----------


def assets_directly_in(folder: str) -> list[Asset]:
    return assets_in(folder, Rules(max_depth=0), lambda files: None) + whole_folders_in(folder)


def whole_folders_in(folder: str) -> list[Asset]:
    """Geodatabases and Esri grids are folders themselves, one level deeper."""
    deeper = assets_in(folder, Rules(max_depth=1), lambda files: None)
    return [asset for asset in deeper if not asset.folder and asset.path == asset.name
            and Path(extended(Path(folder, asset.path))).is_dir()]  # fmt: skip


def by_hand(catalogue: Catalogue, uid: str, path: str) -> tuple[FilesTrial, Pair]:
    """The one pair that the user has chosen."""
    folder, _, name = path.rpartition("\\")
    folder = folder + "\\" if folder.endswith(":") else folder
    with catalogue.read() as db:
        losts = lost_files(db, None, uid)
        source = source_around(db, folder)
    if not losts:
        raise Refused("This file is not missing.")
    if source is None:
        raise Refused(
            f"{folder} is not in the catalogue yet. Add this folder or one above it first."
        )
    chosen = next((a for a in assets_directly_in(folder) if a.name.lower() == name.lower()), None)
    if chosen is None:
        raise Refused(f"{path} was not found.")
    if chosen.format != losts[0].format:
        raise Refused(f"The missing file is a {losts[0].format}, this one is a {chosen.format}.")
    root = source["path"].rstrip("\\/")
    asset = below(chosen, folder.rstrip("\\/")[len(root) + 1 :].replace("\\", "/"))
    with catalogue.read() as db:
        row = db.execute(
            f"{ENTRY} WHERE a.source_id = ? AND a.path = ?", (source["id"], asset.path)
        ).fetchone()
    found = as_found(asset, source["path"], source["id"], row)
    plan = Plan(pairs=[Pair(losts[0], found, Level.possible)])
    return FilesTrial(folder, plan, source["id"]), plan.pairs[0]
