"""A new beginning when the file of the catalogue is damaged: with a backup, or empty."""

import logging
import shutil
import sqlite3
from contextlib import closing, suppress
from datetime import datetime
from pathlib import Path

from geodacat.backup.service import KEY, OURS, BackupSettings, Copy, copies_in, look_into
from geodacat.catalog.database import UPGRADING
from geodacat.errors import NotThere, Refused

log = logging.getLogger(__name__)
FILES = ("catalogue.sqlite", "catalogue.sqlite-wal", "catalogue.sqlite-shm", UPGRADING)


def backups(data_dir: Path) -> list[Copy]:
    """From the folder beside the catalogue, and from the one that somebody chose if a backup or
    what is left of the catalogue still knows it."""
    own = data_dir / "backups"
    folders = [own]
    for file in (data_dir / FILES[0], *[copy.file for copy in copies_in(own)[:1]]):
        if folder := chosen_folder(file):
            folders.append(folder)
    return copies_in(*folders)


def chosen_folder(file: Path) -> Path | None:
    with suppress(sqlite3.Error, ValueError, OSError):
        address = f"{file.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(address, uri=True)) as db:
            row = db.execute("SELECT value FROM setting WHERE key = ?", (KEY,)).fetchone()
        if row and (folder := BackupSettings.model_validate_json(row[0]).folder):
            return Path(folder)
    return None


def begin_again(data_dir: Path, name: str | None) -> None:
    """Puts the damaged file aside, where it stays, and a backup in its place. Without a name,
    the next start makes an empty catalogue."""
    file = None
    if name is not None:
        file = next((copy.file for copy in backups(data_dir) if copy.file.name == name), None)
        if file is None:
            raise NotThere("This backup is no longer there.")
        look_into(file)
    unfinished = data_dir / "catalogue.part"
    try:
        if file:
            shutil.copyfile(file, unfinished)
            with closing(sqlite3.connect(unfinished)) as db, db:
                # What belongs to this computer, see `OURS`. Backups go on as they were.
                for key in OURS:
                    if key != KEY:
                        db.execute("DELETE FROM setting WHERE key = ?", (key,))
        aside = data_dir / f"damaged {datetime.now():%Y-%m-%d %H%M%S}"
        aside.mkdir()
        for part in FILES:
            if (data_dir / part).exists():
                (data_dir / part).rename(aside / part)
        if file:
            unfinished.rename(data_dir / FILES[0])
    except (OSError, sqlite3.Error) as error:
        raise Refused(f"The catalogue could not be replaced: {error}") from error
    finally:
        unfinished.unlink(missing_ok=True)
    log.warning("The damaged catalogue lies in %s now, replaced by %s", aside, file or "nothing")
