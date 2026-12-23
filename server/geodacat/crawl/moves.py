"""Recognises files that were moved or renamed, so that they keep their entry and its ids.

Two kinds of evidence are used. The signature (names, sizes and dates of all parts) is known
from the listing alone and recognises whole folders that were moved, without opening a file.
The fingerprint (the content) is known after reading and recognises files with a new name.

Equal files are often just copies. An entry therefore only follows a file when its old place
can be looked at and is empty.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from geodacat.catalog.database import Catalogue
from geodacat.crawl.grouping import Asset
from geodacat.databases import has_files
from geodacat.paths import extended, has_content, key_of

MANY = 200


@dataclass(frozen=True)
class Gone:
    """An entry whose file is no longer where it was."""

    id: int
    source_id: int
    path: str
    name: str
    signature: str


class Disk:
    """Looks whether files are still there. Lists each folder once, however many files it holds."""

    def __init__(self) -> None:
        self.roots: dict[str, bool] = {}
        self.folders: dict[tuple[str, str], set[str] | None] = {}

    def has_lost(self, root: str, path: str, state: str) -> bool:
        if root not in self.roots:
            self.roots[root] = has_files(root) and has_content(root)
        if not self.roots[root]:
            return state == "missing"  # it was gone already when the drive was last seen
        folder, _, name = key_of(path).rpartition("/")
        if (root, folder) not in self.folders:
            self.folders[root, folder] = names_in(Path(root, folder))
        names = self.folders[root, folder]
        return names is not None and name not in names


def names_in(folder: Path) -> set[str] | None:
    """None when the folder may be there but cannot be listed."""
    try:
        return {key_of(entry.name) for entry in Path(extended(folder)).iterdir()}
    except (FileNotFoundError, NotADirectoryError):
        return set()
    except OSError:
        return None


def elsewhere(catalogue: Catalogue, source_id: int, signatures: Iterable[str]) -> list[Gone]:
    """Entries of other sources that look like files that are new in this one, and are gone."""
    with catalogue.read() as db:
        rows = db.execute(
            """SELECT a.id, a.source_id, a.path, a.name, a.signature, a.state, s.path AS root
               FROM json_each(?) j JOIN asset a ON a.signature = j.value
               JOIN source s ON s.id = a.source_id WHERE a.source_id <> ?""",
            (json.dumps(list(signatures)), source_id),
        ).fetchall()
    return still_gone(rows)


def still_gone(rows: Iterable[sqlite3.Row]) -> list[Gone]:
    disk = Disk()
    return [
        Gone(row["id"], row["source_id"], row["path"], row["name"], row["signature"])
        for row in rows
        if disk.has_lost(row["root"], row["path"], row["state"])
    ]


def common_end(first: str, second: str) -> int:
    """How many of the last parts of two paths agree."""
    a, b = first.lower().split("/")[::-1], second.lower().split("/")[::-1]
    count = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        count += 1
    return count


def closest(olds: list[Gone], path: str) -> Gone | None:
    """The entry whose path ends most like this one, unless two do equally."""
    ranked = sorted(olds, key=lambda old: -common_end(old.path, path))
    if len(ranked) > 1 and common_end(ranked[0].path, path) == common_end(ranked[1].path, path):
        return None
    return ranked[0] if ranked else None


def match(gone: Iterable[Gone], fresh: Iterable[Asset]) -> list[tuple[Gone, Asset]]:
    """Pairs of old entries and new files that are certainly the same."""
    by_signature: dict[str, tuple[list[Gone], list[Asset]]] = defaultdict(lambda: ([], []))
    for old in gone:
        by_signature[old.signature][0].append(old)
    for new in fresh:
        by_signature[new.signature][1].append(new)
    pairs = []
    for olds, news in by_signature.values():
        if olds and news:
            pairs += match_equal(olds, news)
    return pairs


def match_equal(olds: list[Gone], news: list[Asset]) -> list[tuple[Gone, Asset]]:
    """The same file may have been in several folders. The folders around it tell which is which:
    first those pairs whose paths agree in most folders, then in fewer. Never two to one."""
    pairs = []
    old_paths = {old.id: (old, old.path.lower().split("/")) for old in olds}
    new_paths = {new.path: (new, new.path.lower().split("/")) for new in news}
    for length in range(max(len(parts) for _, parts in old_paths.values()), 0, -1):
        ends: dict[tuple[str, ...], tuple[list[Gone], list[Asset]]] = defaultdict(lambda: ([], []))
        for old, parts in old_paths.values():
            if len(parts) >= length:
                ends[tuple(parts[-length:])][0].append(old)
        for new, parts in new_paths.values():
            if len(parts) >= length:
                ends[tuple(parts[-length:])][1].append(new)
        for same_old, same_new in ends.values():
            if len(same_old) == len(same_new) == 1:
                pairs.append((same_old[0], same_new[0]))
                del old_paths[same_old[0].id], new_paths[same_new[0].path]
    return pairs


def ends_of(fingerprint: str) -> str:
    """The part that versions before 1.0 made too. It says nothing about the middle of a file."""
    if fingerprint.startswith(("product:", "folder:")):
        return fingerprint
    return "+".join(":".join(part.split(":")[:2]) for part in fingerprint.split("+"))


def same_content(one: str, other: str) -> bool:
    return one == other or ends_of(one) == other or one == ends_of(other)


def find_by_content(catalogue: Catalogue, asset_id: int, fingerprint: str | None) -> Gone | None:
    """The entry that a newly read file continues under another name."""
    if fingerprint is None:
        return None
    with catalogue.read() as db:
        new = db.execute(
            """SELECT path, name FROM asset a
               WHERE id = ? AND NOT EXISTS (SELECT 1 FROM dataset WHERE asset_id = a.id)""",
            (asset_id,),
        ).fetchone()
        if new is None:
            return None
        equal = """SELECT a.id, a.source_id, a.path, a.name, a.signature, a.state, s.path AS root
                   FROM asset a JOIN source s ON s.id = a.source_id
                   WHERE a.fingerprint IN (?1, ?2) AND a.id <> ?3
                     AND (a.state = 'missing' OR a.name = ?4 COLLATE NOCASE)"""
        values = (fingerprint, ends_of(fingerprint), asset_id, new["name"])
        rows = db.execute(f"{equal} LIMIT {MANY}", values).fetchall()
        others = db.execute(
            f"{equal.replace('AND (', 'AND NOT (')} LIMIT {MANY}", values
        ).fetchall()
    # Thousands of equal files are blank tiles. Which of them was renamed, nobody can tell.
    if len(others) < MANY:
        rows += others
    olds = still_gone(rows)
    same_name = [old for old in olds if old.name.lower() == new["name"].lower()]
    return closest(same_name or olds, new["path"])


def take_place(db: sqlite3.Connection, old: Gone, new_id: int) -> bool:
    """The old entry moves to where the new one is, and the new one goes."""
    before = db.execute(
        """SELECT state, missing_since FROM asset WHERE id = ? AND source_id = ? AND path = ?""",
        (old.id, old.source_id, old.path),
    ).fetchone()
    new = db.execute(
        """SELECT source_id, folder_id, path, name, format, members, size, modified_at, signature
           FROM asset WHERE id = ?""",
        (new_id,),
    ).fetchone()
    if before is None or new is None:
        return False  # another file with the same content was faster
    db.execute("DELETE FROM asset WHERE id = ?", (new_id,))
    changes = ", ".join(f"{column} = ?" for column in new.keys())  # noqa: SIM118
    db.execute(
        f"UPDATE asset SET {changes}, state = 'current', missing_since = NULL WHERE id = ?",
        (*new, old.id),
    )
    forget_text(db, old.id)
    correct_counts(db, old, before, new["source_id"])
    return True


def correct_counts(db: sqlite3.Connection, old: Gone, before: sqlite3.Row, source_id: int) -> None:
    """The listing had counted one new and one missing file. It was the same one."""
    if before["state"] != "missing":
        db.execute("UPDATE source SET held = max(held - 1, 0) WHERE id = ?", (old.source_id,))
    run = db.execute(
        "SELECT id, started_at, counts FROM scan_run WHERE source_id = ? ORDER BY id DESC LIMIT 1",
        (source_id,),
    ).fetchone()
    if run is None:
        return
    counts = Counter(json.loads(run["counts"]))
    counts["new"] -= 1
    counts["moved"] += 1
    if old.source_id == source_id:
        if before["state"] != "missing":
            counts["held"] -= 1
        elif before["missing_since"] and before["missing_since"] >= run["started_at"]:
            counts["missing"] -= 1
    db.execute("UPDATE scan_run SET counts = ? WHERE id = ?", (json.dumps(+counts), run["id"]))


def forget_text(db: sqlite3.Connection, asset_id: int) -> None:
    """The folder is part of the search text, so the text must be made again."""
    db.execute("UPDATE dataset SET indexed = 0 WHERE asset_id = ?", (asset_id,))
