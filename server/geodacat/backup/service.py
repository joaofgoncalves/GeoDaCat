"""Makes backups by the clock, lists them, and brings one back."""

import json
import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing, suppress
from datetime import datetime
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any, Literal

from pydantic import BaseModel, Field

from geodacat.backup import erasing
from geodacat.catalog.backup import NAME, backup, check, is_writable
from geodacat.catalog.database import APPLICATION_ID, Catalogue, migrate, migration_files
from geodacat.crawl.schedule import Schedule, next_due
from geodacat.errors import NotThere, Refused
from geodacat.organise.edits import ASIDE
from geodacat.place import Closed

log = logging.getLogger(__name__)
KEY = "backup"
ASIDE_SINCE = 16  # the version of the catalogue that knows what is hardly map data
WATCH = 60.0  # seconds between looks at the clock
BY_HAND, BY_SCHEDULE = "by hand", "by schedule"
BEFORE_RESTORE, BEFORE_ERASING = "before restoring", "before erasing"
# These belong to this computer and not to the catalogue. Bringing them back from an old copy
# could open the computer to the network without a word.
OURS = (KEY, "backup_state", "network", "updates", "indexing", erasing.KEY)
BUSY = "GeoDaCat is replacing the catalogue already. Please wait a moment."
STILL_WORKING = (
    "A scan is still waiting for a drive or a server that does not answer. Nothing was erased. "
    "Please try again in a few minutes."
)
Fate = Literal["make", "keep", "delete"]  # of the backups when the catalogue is erased


class BackupSettings(BaseModel):
    schedule: Schedule = Schedule(every="day", at="12:00")
    keep: int = Field(default=7, ge=1, le=100)  # of those made by the schedule
    folder: str = Field(default="", max_length=32_000)  # empty: with the catalogue


class Contents(BaseModel):
    """What is in a backup."""

    version: int
    sources: int
    datasets: int
    tags: int
    projects: int


def read_only(file: Path) -> sqlite3.Connection:
    # `immutable` keeps SQLite from making files of its own beside the copy.
    return sqlite3.connect(f"{file.resolve().as_uri()}?immutable=1", uri=True)


class Backups:
    def __init__(self, catalogue: Catalogue, data_dir: Path) -> None:
        self.catalogue = catalogue
        self.home = data_dir
        self.own_folder = data_dir / "backups"
        self.workshop = data_dir / "temporary"
        self.started = datetime.now().astimezone()
        self.settings = BackupSettings()
        self.problem: str | None = None  # why the last backup by schedule failed
        self.working = Lock()
        self.restoring = Lock()
        self.stopping = Event()
        self.thread = Thread(target=self._watch, name="backups", daemon=True)

    def start(self) -> None:
        self.load_settings()
        self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        self.thread.join(timeout=5)

    def load_settings(self) -> None:
        with self.catalogue.read() as db:
            row = db.execute("SELECT value FROM setting WHERE key = ?", (KEY,)).fetchone()
        if row:
            self.settings = BackupSettings.model_validate_json(row[0])

    def change(self, settings: BackupSettings) -> None:
        folder = settings.folder.strip().strip('"')
        if folder:
            if not Path(folder).is_absolute():
                raise Refused(r"Please give the full path, for example E:\Backups.")
            if not is_writable(Path(folder)):
                raise Refused(f"GeoDaCat cannot write to {folder}.")
        settings = settings.model_copy(update={"folder": folder})
        with self.catalogue.write() as db:
            db.execute(
                "INSERT OR REPLACE INTO setting VALUES (?, ?)", (KEY, settings.model_dump_json())
            )
        self.settings = settings
        self.problem = None

    @property
    def folder(self) -> Path:
        return Path(self.settings.folder) if self.settings.folder else self.own_folder

    # ---------- making ----------

    def make(
        self,
        reason: str = BY_HAND,
        keep: int | None = None,
        folder: Path | None = None,
        spare: Path | None = None,
    ) -> Path:
        with self.working:
            connection = self.catalogue.connect(read_only=True)
            with closing(connection):  # of its own, so that nobody has to wait for it
                return backup(connection, folder or self.folder, reason, keep, self.workshop, spare)

    def _watch(self) -> None:
        while not self.stopping.wait(WATCH):
            with suppress(Closed):
                self.look_at_clock(datetime.now().astimezone())

    def look_at_clock(self, moment: datetime) -> None:
        due = self.next()
        if due is None or due > moment or not self.has_news():
            return
        try:
            state = self._state()  # before the copy, so that a change meanwhile is not lost
            self.make(BY_SCHEDULE, self.settings.keep)
            self._remember(state)
            self.problem = None
        except (OSError, sqlite3.Error) as error:
            log.exception("The backup failed")
            self.problem = f"The last backup failed: {error}"

    def next(self) -> datetime | None:
        """When the next one is due. A time in the past means: now, if something has changed."""
        # Not looked up in the folder, or a sleeping network drive would be woken every minute.
        last = self._last()
        moment = datetime.fromisoformat(last["at"]) if last else None
        return next_due(self.settings.schedule, moment, self.started)

    def _last(self) -> dict[str, Any] | None:
        with self.catalogue.read() as db:
            row = db.execute("SELECT value FROM setting WHERE key = 'backup_state'").fetchone()
        return json.loads(row[0]) if row else None

    def _state(self) -> list[int]:
        with self.catalogue.read() as db:
            return [*db.execute("SELECT number, marks, kept FROM revision").fetchone()]

    def has_news(self) -> bool:
        """The same catalogue twice would only push an older one out."""
        last = self._last()
        return last is None or last["state"] != self._state()

    def _remember(self, state: list[int]) -> None:
        value = json.dumps({"state": state, "at": datetime.now().astimezone().isoformat()})
        with self.catalogue.write() as db:
            db.execute("INSERT OR REPLACE INTO setting VALUES ('backup_state', ?)", (value,))

    # ---------- listing ----------

    def listed(self) -> list["Copy"]:
        """Newest first, from the chosen folder and from the one beside the catalogue."""
        return copies_in(self.folder, self.own_folder)

    def find(self, name: str) -> "Copy":
        """By name only, so that nobody can point to other files."""
        for copy in self.listed():
            if copy.file.name == name:
                return copy
        raise NotThere("This backup is no longer there.")

    def remove(self, name: str) -> None:
        self.find(name).file.unlink(missing_ok=True)

    def contents(self, name: str) -> Contents:
        """Opens a backup, checks that it is whole and says what is in it."""
        return look_into(self.find(name).file)

    # ---------- going back ----------

    def restore(self, name: str, pause: Callable[[], object], resume: Callable[[], None]) -> None:
        """Puts the content of a backup into the open catalogue. `pause` stops all work on the
        catalogue and `resume` starts it again, also after a fault."""
        self.contents(name)
        file = self.find(name).file
        if not self.restoring.acquire(blocking=False):
            raise Refused(BUSY)
        try:
            pause()
            before = self.make(BEFORE_RESTORE, 3, self.own_folder, spare=file)
            with self.catalogue.alone() as db:
                ours = settings_of_computer(db)
                try:
                    self._replace(db, file, ours)
                except sqlite3.Error:
                    log.exception("Restoring %s failed", file)
                    self._replace(db, before, ours)
                    raise
        except (sqlite3.Error, OSError) as error:
            raise Refused(f"The backup could not be restored: {error}") from error
        finally:
            try:
                resume()
            finally:
                self.restoring.release()
        log.info("Restored the catalogue from %s", file)

    def _replace(self, db: sqlite3.Connection, file: Path, ours: list[tuple[str, str]]) -> None:
        with closing(read_only(file)) as source:
            source.backup(db)
        migrate(db)
        with self.catalogue.write():
            for key in OURS:
                db.execute("DELETE FROM setting WHERE key = ?", (key,))
            db.executemany("INSERT INTO setting VALUES (?, ?)", ours)

    # ---------- beginning anew ----------

    def erase(
        self, backups: Fate, pause: Callable[[], bool], resume: Callable[[], None]
    ) -> list[str]:
        """Empties the catalogue. Data files are never touched, and neither are the settings of
        this computer. `pause` says whether all work on the catalogue has really ended. Gives back
        the files that should have been deleted but could not be."""
        if not self.restoring.acquire(blocking=False):
            raise Refused(BUSY)
        try:
            if backups == "delete" and self.settings.folder and not self.folder.is_dir():
                raise Refused(
                    f"The folder with your backups cannot be reached: {self.folder}. Nothing was "
                    "erased, because these backups would stay. Connect it, or keep the backups."
                )
            if not pause():
                # What it finds would come into the empty catalogue, or into the next one.
                raise Refused(STILL_WORKING)
            if backups == "make":
                try:
                    self.make(BEFORE_ERASING, folder=self.own_folder)
                except (sqlite3.Error, OSError) as error:
                    raise Refused(
                        f"The backup could not be made, so nothing was erased: {error}"
                    ) from error
            with self.working:  # or a backup by schedule could keep what is to go
                files = self._all_copies() if backups == "delete" else []
                with self.catalogue.alone() as db:
                    rest = erasing.rest_of(db, files)
                    erasing.replace_with_empty(db, settings_of_computer(db), rest)
                left = self._after_erasing()
        except (sqlite3.Error, OSError) as error:
            log.exception("Erasing the catalogue failed")
            raise Refused(f"The catalogue could not be erased: {error}") from error
        finally:
            try:
                resume()
            finally:
                self.restoring.release()
        return left

    def _after_erasing(self) -> list[str]:
        log.warning("The catalogue was erased")
        self.problem = None
        try:
            left = erasing.finish(self.catalogue)
            self._remember(self._state())  # an empty catalogue needs no backup
        except Exception:  # it is empty all the same, and the next start does the rest
            log.exception("What belonged to the erased catalogue could not be removed yet")
            return []
        return left

    def _all_copies(self) -> list[Path]:
        """Also those that were never finished, and damaged catalogues that were put aside."""
        found = [copy.file for copy in self.listed()]
        for folder in {self.folder, self.own_folder, self.workshop}:
            with suppress(OSError):
                found += folder.glob("catalogue *.part")
        return [*found, *self.home.glob("damaged */catalogue.*")]


def settings_of_computer(db: sqlite3.Connection) -> list[tuple[str, str]]:
    marks = ", ".join("?" * len(OURS))
    rows = db.execute(f"SELECT key, value FROM setting WHERE key IN ({marks})", OURS)
    return [(row[0], row[1]) for row in rows if row[0] != erasing.KEY]


class Copy:
    def __init__(self, file: Path, moment: datetime, reason: str, size: int) -> None:
        self.file, self.moment, self.reason, self.size = file, moment, reason, size


def copies_in(*folders: Path) -> list[Copy]:
    """Newest first."""
    found = []
    for folder in dict.fromkeys(folders):
        with suppress(OSError):
            for file in folder.iterdir():
                if match := NAME.fullmatch(file.name):
                    moment = datetime.strptime(match[1], "%Y-%m-%d %H%M%S").astimezone()
                    found.append(Copy(file, moment, match[2], file.stat().st_size))
    return sorted(found, key=lambda copy: copy.moment, reverse=True)


def look_into(file: Path) -> Contents:
    """Opens a backup, checks that it is whole and says what is in it."""
    try:
        with closing(read_only(file)) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
                raise Refused("This file is not a catalogue of GeoDaCat.")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > migration_files()[-1][0]:
                raise Refused("This backup was made by a newer version of GeoDaCat.")
            check(db)
            return contents_of(db)
    except (sqlite3.Error, OSError) as error:
        raise Refused(f"This backup cannot be used: {error}") from error


def contents_of(db: sqlite3.Connection) -> Contents:
    version = db.execute("PRAGMA user_version").fetchone()[0]

    def count(table: str, where: str = "") -> int:
        if version < 6 and table in ("tag", "collection"):
            return 0
        return int(db.execute(f"SELECT count(*) FROM {table} {where}").fetchone()[0])

    # The same number that the search shows.
    without = " AND position <> 'picture'" if version > 2 else ""
    if version >= ASIDE_SINCE:
        without = f" AND NOT {ASIDE}"
    return Contents(
        version=version,
        sources=count("source"),
        datasets=count("dataset d", f"WHERE present = 1{without}"),
        tags=count("tag"),
        projects=count("collection"),
    )
