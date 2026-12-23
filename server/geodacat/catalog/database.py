"""Opens the catalogue file. One process owns it and one connection writes (ADR 2)."""

import os
import re
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import RLock
from types import TracebackType
from typing import IO, Self

from geodacat.catalog.backup import backup
from geodacat.paths import make_private, on_network
from geodacat.place import Closed

MIGRATIONS = Path(__file__).parent / "migrations"
APPLICATION_ID = 0x47444354  # "GDCT", marks the file as ours


class CatalogueError(Exception):
    """The catalogue cannot be used. The message is fit to show to the user."""


PATH_WITHOUT_CASE = re.compile(r"(\bpath\s+TEXT NOT NULL(?: UNIQUE)?) COLLATE NOCASE")
LOCK = "catalogue.lock"
UPGRADING = "catalogue.upgrading"  # names the copy that an unfinished upgrade has made


class Away(CatalogueError):
    """The catalogue is not where it should be. Its drive may be unplugged."""


class Damaged(CatalogueError):
    """The file is no database any more, or parts of it are lost."""


def migration_files() -> list[tuple[int, Path]]:
    files = sorted(MIGRATIONS.glob("[0-9]*.sql"))
    return [(int(path.name.split("_")[0]), path) for path in files]


def migrate(db: sqlite3.Connection, target: int | None = None) -> None:
    """Applies the migrations that are missing, each one completely or not at all."""
    files = migration_files()
    latest = files[-1][0]
    version: int = db.execute("PRAGMA user_version").fetchone()[0]
    if version > latest:
        raise CatalogueError(
            "This catalogue was made by a newer version of GeoDaCat. Please update GeoDaCat."
        )
    for number, path in files:
        if version < number <= (target or latest):
            script = path.read_text(encoding="utf-8")
            try:
                db.executescript(
                    f"BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;"
                )
            except sqlite3.Error:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise


def tell_letters_apart(db: sqlite3.Connection) -> None:
    """Linux may have `a.tif` beside `A.tif`. The tables were made for Windows, which takes them
    for one. Also for a catalogue that comes from Windows. Happens completely or not at all."""
    tables = [
        (name, sql)
        for name, sql in db.execute(
            """SELECT name, sql FROM sqlite_schema
               WHERE type = 'table' AND name IN ('source', 'folder', 'asset')"""
        )
        if PATH_WITHOUT_CASE.search(sql)
    ]
    if not tables:
        return
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("PRAGMA writable_schema = ON")
        for name, sql in tables:
            db.execute(
                "UPDATE sqlite_schema SET sql = ? WHERE type = 'table' AND name = ?",
                (PATH_WITHOUT_CASE.sub(r"\1", sql), name),
            )
        db.execute("PRAGMA writable_schema = RESET")  # it reads the tables anew
        for name, _ in tables:
            db.execute(f"REINDEX {name}")  # their order is another one now
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        db.execute("PRAGMA writable_schema = RESET")
        raise


class OwnerLock:
    """Held while a process uses the catalogue. The system frees it even after a crash."""

    def __init__(self, path: Path) -> None:
        self.file: IO[bytes] = path.open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                self.file.seek(0)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self.file.close()
            raise CatalogueError(
                "Another copy of GeoDaCat is using this catalogue. Quit it first."
            ) from error

    def release(self) -> None:
        self.file.close()


class Catalogue:
    def __init__(self, folder: Path, may_begin: bool = True) -> None:
        """Makes an empty catalogue when there is none, unless `may_begin` is false."""
        self.is_closed = self.is_still = False
        if not may_begin and not (folder / "catalogue.sqlite").is_file():
            raise Away(f"The catalogue lies in {folder}, which cannot be reached at the moment.")
        if on_network(folder):
            raise CatalogueError(
                f"The catalogue cannot be kept on a network drive ({folder}), because its "
                "database can be damaged there. Choose a folder on this computer."
            )
        try:
            make_private(folder)
            self.path = folder / "catalogue.sqlite"
            self.lock = OwnerLock(folder / LOCK)
        except OSError as error:
            raise CatalogueError(f"The catalogue cannot be opened: {error}") from error
        self.readers: SimpleQueue[sqlite3.Connection] = SimpleQueue()
        self.writing = RLock()
        try:
            self.writer = self.connect()
            self.writer.execute("PRAGMA journal_mode = WAL")
            self.writer.execute("PRAGMA synchronous = NORMAL")
            self.writer.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            self._copy_before_upgrade(folder / "backups")
            migrate(self.writer)
            if os.name != "nt":
                tell_letters_apart(self.writer)
            (folder / UPGRADING).unlink(missing_ok=True)
        except BaseException as error:
            with suppress(AttributeError, sqlite3.Error):
                self.writer.close()  # or nobody could put another file in its place
            self.lock.release()
            if isinstance(error, sqlite3.OperationalError | OSError):
                raise CatalogueError(f"The catalogue cannot be opened: {error}.") from error
            if isinstance(error, sqlite3.DatabaseError):
                raise Damaged(
                    f"The file of the catalogue is damaged ({error}). Your data is not affected."
                ) from error
            raise

    def _copy_before_upgrade(self, folder: Path) -> None:
        version = self.writer.execute("PRAGMA user_version").fetchone()[0]
        latest = migration_files()[-1][0]
        if not 0 < version < latest:
            return
        # A start that failed halfway left its copy. Another one for each new try would push out
        # the first, which is the only one from before all changes.
        begun = self.path.parent / UPGRADING
        if begun.is_file() and (folder / begun.read_text(encoding="utf-8")).is_file():
            return
        try:
            copy = backup(self.writer, folder, f"before version {latest}")
            begun.write_text(copy.name, encoding="utf-8")
        except (sqlite3.Error, OSError) as error:
            raise CatalogueError(
                "This version of GeoDaCat has to change the catalogue, but the copy it makes "
                f"first failed ({error}). Nothing was changed. Is the disk full?"
            ) from error

    def connect(self, read_only: bool = False) -> sqlite3.Connection:
        if self.is_closed:  # or SQLite would make an empty file at the old place
            raise Closed
        db = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA temp_store = MEMORY")
        if read_only:
            db.execute("PRAGMA query_only = ON")
        return db

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """All changes in the block are saved together, or none of them after an error."""
        if self.is_still:
            raise Closed
        with self.writing:
            if self.is_closed:
                raise Closed
            if self.writer.in_transaction:  # a block inside a block belongs to the outer one
                yield self.writer
                return
            self.writer.execute("BEGIN IMMEDIATE")
            try:
                yield self.writer
            except BaseException:
                self.writer.execute("ROLLBACK")
                raise
            self.writer.execute("COMMIT")

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """One unchanging view of the catalogue, which never waits for the writer."""
        try:
            db = self.readers.get_nowait()
        except Empty:
            db = self.connect(read_only=True)
        db.execute("BEGIN")
        try:
            yield db
        finally:
            db.execute("COMMIT")
            if self.is_closed:
                db.close()  # nobody would do it any more, and the file could not be deleted
            else:
                self.readers.put(db)

    @contextmanager
    def alone(self, is_long: bool = False) -> Iterator[sqlite3.Connection]:
        """The writer, outside a transaction, while nobody else writes. Waiting readers get new
        connections afterwards. Only for replacing or copying the whole content. When it `is_long`,
        others who want to write are refused and need not wait."""
        with self.writing:
            while not self.readers.empty():
                self.readers.get().close()
            self.is_still = is_long
            try:
                yield self.writer
            finally:
                self.is_still = False

    def close(self, as_it_is: bool = False) -> None:
        """`as_it_is` writes nothing more: after a copy was made, or when the drive has gone."""
        with self.writing:
            if self.is_closed:
                return
            self.is_closed = True
            while not self.readers.empty():
                with suppress(sqlite3.Error):
                    self.readers.get().close()
            try:
                if not as_it_is:
                    self.writer.execute("PRAGMA optimize")
            finally:
                with suppress(sqlite3.Error):
                    self.writer.close()
                self.lock.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()
