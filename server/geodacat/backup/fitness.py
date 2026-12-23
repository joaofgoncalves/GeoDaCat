"""Whether a folder is a good place for the catalogue (ADR 24)."""

import os
import shutil
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from contextlib import closing, suppress
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from geodacat import mounts, place
from geodacat.backup.service import Contents, contents_of
from geodacat.catalog.backup import is_writable
from geodacat.catalog.database import APPLICATION_ID, migration_files
from geodacat.drives import drive_of, nearest, synced_by
from geodacat.paths import cloud_drive, is_inside, on_network

OUR_NAME = "GeoDaCat"
FILE = "catalogue.sqlite"
UNFINISHED = "unfinished move.txt"  # lies in a folder while a catalogue is being copied into it
LONGEST = 150  # names of previews and backups follow, and Windows ends at 260
MARGIN = 100_000_000  # bytes that stay free
ELSEWHERE = (
    "This folder is on another computer. The catalogue cannot lie there, because its database "
    "can be damaged on a network drive. Backups can."
)
Risk = Literal["can-leave", "simple", "others"]


class Verdict(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)
    folder: str  # where exactly the catalogue would lie
    is_new: bool = False  # it would be made
    refusal: str | None = None  # why it cannot
    risks: list[Risk] = []
    needed: int = 0  # bytes
    free: int = 0
    there: Contents | None = None  # another catalogue, which can be used instead


def target_of(wanted: Path, home: Path) -> Path:
    """The folder itself when it is empty or ours, else one of our own inside it."""
    if place.same(wanted, home) or (wanted / FILE).is_file() or (wanted / UNFINISHED).is_file():
        return wanted
    if wanted.name.lower() == OUR_NAME.lower():
        return wanted
    is_root = wanted.parent == wanted or os.path.ismount(wanted)
    with suppress(OSError):
        if is_root or next(wanted.iterdir(), None) is not None:
            return wanted / OUR_NAME
    return wanted


def judge(wanted: Path, home: Path, current: Path, sources: Sequence[str], needed: int) -> Verdict:
    if on_network(wanted):  # nobody there is asked for anything
        return Verdict(folder=str(wanted), refusal=ELSEWHERE)
    if sys.platform != "win32":
        wanted = Path(os.path.realpath(wanted))  # only the real place says on which drive it is
    target = target_of(wanted, home)
    verdict = Verdict(folder=str(target), needed=needed, is_new=not target.exists())
    verdict.refusal = unfit(target, home, current, sources)
    if verdict.refusal:
        return verdict
    if (target / FILE).is_file() and not (target / UNFINISHED).is_file():
        try:
            verdict.there = look_at(target / FILE)
        except (sqlite3.Error, OSError, ValueError) as error:
            verdict.refusal = (
                f"There is another catalogue in this folder, but it cannot be used: {error}"
            )
        verdict.risks = risks_of(target)
        return verdict
    if not is_free(target, home):
        verdict.refusal = f"There are other files in {target}. Please choose another folder."
        return verdict
    around = nearest(target)
    if not is_writable(around):
        verdict.refusal = f"GeoDaCat cannot write to {around}."
        return verdict
    verdict.free = shutil.disk_usage(around).free
    if verdict.free < needed + MARGIN:
        verdict.refusal = "There is not enough room on this drive."
    verdict.risks = risks_of(target)
    return verdict


def unfit(target: Path, home: Path, current: Path, sources: Sequence[str]) -> str | None:
    text = str(target)
    if place.same(target, current):
        return "The catalogue lies in this folder already."
    if not text.isprintable() or len(text) > LONGEST:
        return "The path of this folder is too long, or has characters that cause trouble."
    if on_network(target):
        return ELSEWHERE
    if program := cloud_drive(target) or synced_by(target):
        return (
            f"This folder is kept the same on several computers by {program}. Such a program "
            "copies the catalogue while it changes, which damages it. Backups can lie there."
        )
    real = os.path.realpath(target)
    if any(is_inside(real, os.path.realpath(ours)) and not place.same(target, home)
           for ours in (home, current)):  # fmt: skip
        return "This folder belongs to GeoDaCat already. Please choose one outside of it."
    program_folder = Path(__file__).parents[3]
    if (program_folder / "runtime").is_dir() and is_inside(real, str(program_folder)):
        return "The program itself lies here. An update would delete the catalogue."
    if is_temporary(real):
        return "Folders for temporary files are emptied by the system without asking."
    for source in sources:
        if on_network(Path(source)):
            continue  # the target is not, and asking a far folder can take long
        if is_inside(text, source) or is_inside(real, os.path.realpath(source)):
            return (
                f"This folder lies in {source}, which is one of your sources. GeoDaCat never "
                "writes into folders that it searches."
            )
    return None


def is_temporary(real: str) -> bool:
    if is_inside(real, os.path.realpath(tempfile.gettempdir())):
        return True
    if sys.platform == "win32":
        return False
    drive = mounts.mount_of(real)
    return (drive is not None and drive.kind in ("tmpfs", "ramfs")) or any(
        is_inside(real, folder) for folder in ("/tmp", "/var/tmp", "/dev/shm")
    )


def is_free(target: Path, home: Path) -> bool:
    """The usual folder is never empty, but nothing in it gets in the way."""
    if place.same(target, home) or not target.exists() or (target / UNFINISHED).is_file():
        return True
    try:
        return next(target.iterdir(), None) is None
    except OSError:
        return False


def risks_of(target: Path) -> list[Risk]:
    drive = drive_of(nearest(target))
    found: list[Risk] = []
    if drive.can_leave:
        found.append("can-leave")
    if drive.is_simple:
        found.append("simple")
    elif sys.platform == "win32" and not is_inside(str(target), str(Path.home())):
        found.append("others")  # Linux makes the folder for its owner only
    return found


def look_at(file: Path) -> Contents:
    """What is in another catalogue. It may have been left in the middle of its work, so SQLite
    must see all of its files."""
    with closing(sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("it is not one of GeoDaCat.")
        if db.execute("PRAGMA user_version").fetchone()[0] > migration_files()[-1][0]:
            raise ValueError("it was made by a newer version of GeoDaCat.")
        return contents_of(db)


def prove(folder: Path) -> None:
    """Some drives look like any other, but a database breaks on them. So it is tried: writing,
    keeping others out meanwhile, and reading it back."""
    file = folder / "trial.sqlite"
    leave_no_trial(file)
    try:
        with closing(sqlite3.connect(file, isolation_level=None, timeout=0)) as one:
            if one.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
                raise OSError("this drive is not suited for databases")
            one.execute("CREATE TABLE trial (n INTEGER)")
            with closing(sqlite3.connect(file, isolation_level=None, timeout=0)) as other:
                one.execute("BEGIN IMMEDIATE")
                one.execute("INSERT INTO trial VALUES (7)")
                try:
                    other.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError:
                    pass  # as it should be
                else:
                    raise OSError("this drive does not keep two programs apart")
                one.execute("COMMIT")
                if other.execute("SELECT n FROM trial").fetchone()[0] != 7:
                    raise OSError("this drive does not give back what was written")
    except sqlite3.Error as error:
        raise OSError(f"a database does not work on this drive ({error})") from error
    finally:
        leave_no_trial(file)


def leave_no_trial(file: Path) -> None:
    for ending in ("", "-wal", "-shm", "-journal"):
        with suppress(OSError):
            file.with_name(file.name + ending).unlink(missing_ok=True)
