"""Erasing the catalogue. An empty one takes its place in a single step.

What belongs to it but lies elsewhere goes afterwards, by a note that came with the empty one. So
a power cut leaves either the old catalogue as it was, or an empty one whose next start finishes
the work.
"""

import logging
import sqlite3
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path

from pydantic import BaseModel

from geodacat import secrets
from geodacat.catalog.database import APPLICATION_ID, Catalogue, migrate
from geodacat.composer.basemaps.fetch import forget_tiles
from geodacat.databases import has_files
from geodacat.online import client

log = logging.getLogger(__name__)
KEY = "erased"


class Rest(BaseModel):
    """What is still to do when the catalogue is empty."""

    addresses: list[str] = []  # of databases and web services. Windows keeps their passwords.
    files: list[str] = []  # old copies of the catalogue, when they are to go too


def rest_of(db: sqlite3.Connection, files: Sequence[Path]) -> Rest:
    paths = [str(path) for (path,) in db.execute("SELECT path FROM source")]
    return Rest(
        addresses=[path for path in paths if not has_files(path)],
        files=[str(file) for file in files],
    )


def replace_with_empty(
    db: sqlite3.Connection, settings: Sequence[tuple[str, str]], rest: Rest
) -> None:
    """All or nothing: SQLite takes over the whole content as one change."""
    fresh = sqlite3.connect(":memory:", isolation_level=None)
    try:
        size = db.execute("PRAGMA page_size").fetchone()[0]
        fresh.execute(f"PRAGMA page_size = {size}")  # another one could not be taken over
        fresh.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        migrate(fresh)
        fresh.executemany("INSERT OR REPLACE INTO setting VALUES (?, ?)", settings)
        fresh.execute("INSERT INTO setting VALUES (?, ?)", (KEY, rest.model_dump_json()))
        fresh.backup(db)
    finally:
        fresh.close()
    empty_log(db)


def empty_log(db: sqlite3.Connection) -> None:
    """Or old content could still be read in the file beside the catalogue."""
    with suppress(sqlite3.OperationalError):  # somebody still reads. SQLite does it later.
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def finish(catalogue: Catalogue) -> list[str]:
    """Removes what is noted. Gives back the files that could not be deleted. Without a note
    there is nothing to do. The crawler clears away the previews when it starts."""
    with catalogue.read() as db:
        row = db.execute("SELECT value FROM setting WHERE key = ?", (KEY,)).fetchone()
    if row is None:
        return []
    rest = Rest.model_validate_json(row[0])
    for address in rest.addresses:
        secrets.forget(address)
    client.of(catalogue).forget_all()
    forget_tiles(catalogue.path.parent)
    left = []
    for file in map(Path, rest.files):
        try:
            file.unlink(missing_ok=True)
        except OSError as error:
            log.warning("%s could not be deleted: %s", file, error)
            left.append(str(file))
            continue
        if file.parent.name.startswith("damaged "):
            with suppress(OSError):  # something else is in it
                file.parent.rmdir()
    with catalogue.alone() as db:
        db.execute("PRAGMA secure_delete = ON")  # overwrites the addresses in the file
        db.execute("DELETE FROM setting WHERE key = ?", (KEY,))
        db.execute("PRAGMA secure_delete = OFF")
        empty_log(db)
    return left
