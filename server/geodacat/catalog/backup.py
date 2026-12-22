"""Makes a complete copy of the catalogue file."""

import hashlib
import logging
import os
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from geodacat.paths import on_network

log = logging.getLogger(__name__)
KEEP = 5  # copies made for the same reason
NAME = re.compile(r"catalogue (\d{4}-\d\d-\d\d \d{6}) (.+)\.sqlite")


def backup(
    db: sqlite3.Connection,
    folder: Path,
    reason: str,
    keep: int | None = KEEP,
    workshop: Path | None = None,
    spare: Path | None = None,
) -> Path:
    """A complete, checked copy, also while the catalogue is in use. Only the newest `keep` that
    were made for the same reason stay. `workshop` is a folder on this computer, where a copy for
    a network drive is made first: SQLite must not work on such a drive. `spare` stays anyway."""
    folder.mkdir(parents=True, exist_ok=True)
    moment = datetime.now().strftime("%Y-%m-%d %H%M%S")
    target = folder / f"catalogue {moment} {reason}.sqlite"
    unfinished = target.with_suffix(".part")
    remote = workshop is not None and on_network(folder)
    local = workshop / target.with_suffix(".part").name if remote and workshop else unfinished
    local.parent.mkdir(parents=True, exist_ok=True)
    local.unlink(missing_ok=True)
    try:
        copy = sqlite3.connect(local)
        try:
            db.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")  # a copy must be one file
            check(copy)
        finally:
            copy.close()
        if remote:
            shutil.copyfile(local, unfinished)
            if digest(local) != digest(unfinished):
                raise OSError("The copy on the network drive differs from the original.")
        unfinished.replace(target)
    except BaseException:
        unfinished.unlink(missing_ok=True)
        raise
    finally:
        if remote:
            local.unlink(missing_ok=True)
    log.info("Copied the catalogue to %s", target)
    if keep:
        for old in sorted(folder.glob(f"catalogue * {reason}.sqlite"))[:-keep]:
            if old != spare:
                old.unlink(missing_ok=True)
    return target


def check(db: sqlite3.Connection) -> None:
    answer = db.execute("PRAGMA quick_check").fetchone()[0]
    if answer != "ok":
        raise sqlite3.DatabaseError(f"The copy of the catalogue is damaged: {answer}")


def digest(file: Path) -> bytes:
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "blake2b").digest()


def is_writable(folder: Path) -> bool:
    """Asks by trying, because rights on network drives cannot be looked up reliably."""
    probe = folder / f".geodacat-{os.getpid()}"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe.touch()
        probe.unlink()
    except OSError:
        return False
    return True
