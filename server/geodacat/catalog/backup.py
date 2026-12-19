"""Copies the catalogue before anything risky happens to it."""

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)
KEEP = 5  # copies made for the same reason


def backup(db: sqlite3.Connection, folder: Path, reason: str) -> Path:
    """A complete, checked copy, also while the catalogue is in use. Older copies are removed."""
    folder.mkdir(parents=True, exist_ok=True)
    moment = datetime.now().strftime("%Y-%m-%d %H%M%S")
    target = folder / f"catalogue {moment} {reason}.sqlite"
    unfinished = target.with_suffix(".part")
    unfinished.unlink(missing_ok=True)
    copy = sqlite3.connect(unfinished)
    try:
        db.backup(copy)
        copy.execute("PRAGMA journal_mode = DELETE")  # a copy must be one file
        answer = copy.execute("PRAGMA quick_check").fetchone()[0]
        if answer != "ok":
            raise sqlite3.DatabaseError(f"The copy of the catalogue is damaged: {answer}")
    finally:
        copy.close()
    unfinished.replace(target)
    log.info("Copied the catalogue to %s", target)
    same = sorted(folder.glob(f"catalogue * {reason}.sqlite"))
    for old in same[:-KEEP]:
        old.unlink(missing_ok=True)
    return target
