"""Moves the catalogue to another folder (ADR 24).

Copies, compares, checks, switches, opens, and only then deletes. Until the switch the old
catalogue is the one in use, and whatever goes wrong leaves it so. The switch is one small file.
"""

import hashlib
import logging
import os
import shutil
import sqlite3
import time
from collections.abc import Collection, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, suppress
from dataclasses import dataclass, field
from itertools import batched
from pathlib import Path
from threading import Event, Lock
from typing import Literal

from pydantic import BaseModel

from geodacat import place
from geodacat.backup import erasing
from geodacat.backup.fitness import FILE, OUR_NAME, UNFINISHED, prove
from geodacat.backup.service import KEY, OURS, read_only
from geodacat.catalog.backup import NAME, digest
from geodacat.catalog.database import LOCK, UPGRADING, Catalogue
from geodacat.composer.basemaps.fetch import TILES
from geodacat.errors import Refused
from geodacat.ids import new_uid
from geodacat.paths import make_private

log = logging.getLogger(__name__)
NOTE = "moved catalogue.json"
PIECE = 1 << 20
HANDS = 8  # for small files, where most of the time is waiting
PATIENCE = 10.0  # seconds for somebody who still reads
Kind = Literal["catalogue", "previews", "backups", "online", "aside"]
DEAR: tuple[Kind, ...] = ("backups", "aside")  # nobody can make these again
How = Literal["move", "use"]  # `use`: only work with another one from now on
Stage = Literal["waiting", "copying", "checking", "opening"]


class Move(BaseModel):
    """Noted beside the logs, so that the next start can finish what a power cut has left."""

    old: str
    new: str
    digest: str | None = None  # of the old catalogue. None: not everything has been copied
    copied: list[str] = []  # backups and the like. Others may lie there, which stay


def parts_of(folder: Path) -> dict[Kind, list[Path]]:
    """All that belongs to the catalogue in a folder. Whatever else lies there is not ours."""
    return {
        "catalogue": there(folder / FILE, folder / f"{FILE}-wal", folder / f"{FILE}-shm"),
        "previews": sorted(below(folder / "thumbs", 2)),
        "backups": sorted(f for f in below(folder / "backups", 1) if NAME.fullmatch(f.name)),
        "online": [
            *sorted(below(folder / "services", 1)),
            *there(*(folder / f"{TILES}{ending}" for ending in ("", "-wal", "-shm", "-journal"))),
        ],
        "aside": sorted(file for file in folder.glob("damaged */catalogue.*") if file.is_file()),
    }


def there(*files: Path) -> list[Path]:
    return [file for file in files if file.is_file()]


def below(folder: Path, depth: int) -> Iterator[Path]:
    with suppress(OSError), os.scandir(folder) as entries:
        for entry in entries:
            if entry.is_file(follow_symlinks=False):
                yield Path(entry.path)
            elif depth > 1 and entry.is_dir(follow_symlinks=False):
                yield from below(Path(entry.path), depth - 1)


def size_of(files: Sequence[Path]) -> int:
    total = 0
    for file in files:
        with suppress(OSError):  # gone meanwhile
            total += file.stat().st_size
    return total


class Cancelled(Refused):
    def __init__(self) -> None:
        super().__init__("The move was cancelled. The catalogue is where it was.")


@dataclass
class Progress:
    how: How = "move"
    uid: str = field(default_factory=new_uid)  # a page may see only the end of a quick move
    stage: Stage = "waiting"
    total: int = 0  # bytes
    done: int = 0
    is_over: bool = False
    problem: str | None = None  # why it failed
    cancelled: Event = field(default_factory=Event)
    counting: Lock = field(default_factory=Lock)

    def step(self, size: int = 0) -> None:
        if self.cancelled.is_set():
            raise Cancelled
        with self.counting:
            self.done += size


# ---------- copying ----------


def move(db: sqlite3.Connection, home: Path, old: Path, new: Path, progress: Progress) -> None:
    """Copies everything, checks it, and leads to the new folder. `db` is the only connection that
    may still write, and nobody may use it for that any more. After a fault, all is as before."""
    is_new = not new.exists()
    note = Move(old=str(old), new=str(new))
    remember(home, note)
    made: list[Path] = []
    try:
        make_private(new)
        if (new / UNFINISHED).is_file():
            undo(new, old)  # what an earlier try has left
        (new / UNFINISHED).write_text(
            "GeoDaCat was copying its catalogue into this folder and has not finished.\n",
            encoding="utf-8",
        )
        prove(new)
        settle(db, progress)
        parts = parts_of(old)
        parts["catalogue"] = [old / FILE]
        progress.total = sum(map(size_of, parts.values()))
        progress.stage = "copying"
        copy_many([*parts["previews"], *parts["online"]], old, new, progress, made)
        for kind in DEAR:
            for file in parts[kind]:
                name = file.relative_to(old)
                copy_dear(file, new / name, progress, made)
                note.copied.append(name.as_posix())
        unfinished = new / f"{FILE}.part"
        note.digest = copy(old / FILE, unfinished, progress, made, is_dear=True)
        progress.stage = "checking"
        check(unfinished, progress)
        progress.step()
        made.append(new / FILE)
        unfinished.replace(new / FILE)
        place.keep_names(new)
        remember(home, note)
        place.choose(home, new)  # from here on, the new one counts
    except BaseException:
        if not remove(made) and not remove([new / UNFINISHED]):
            remove_empty(new)
            if is_new:
                with suppress(OSError):
                    new.rmdir()
            with suppress(OSError):
                forget(home)  # or the next start tries to clear away the rest
        raise


def settle(db: sqlite3.Connection, progress: Progress) -> None:
    """Brings everything into the one file. Afterwards it alone is the whole catalogue."""
    end = time.monotonic() + PATIENCE
    db.execute("PRAGMA busy_timeout = 200")
    try:
        while db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            progress.step()
            if time.monotonic() > end:
                raise Refused(
                    "Something is still reading the catalogue, for example an export. Nothing "
                    "was moved. Please try again in a moment."
                )
    finally:
        db.execute("PRAGMA busy_timeout = 10000")


def copy_many(
    files: Sequence[Path], old: Path, new: Path, progress: Progress, made: list[Path]
) -> None:
    """For previews, of which there can be a hundred thousand."""

    def some(batch: Sequence[Path]) -> None:
        for file in batch:
            copy(file, new / file.relative_to(old), progress, made)

    with ThreadPoolExecutor(HANDS) as hands:
        waiting = [hands.submit(some, batch) for batch in batched(files, 32, strict=False)]
        try:
            for one in waiting:
                one.result()
        except BaseException:
            hands.shutdown(cancel_futures=True)  # nothing may be written after clearing away
            raise


def copy_dear(file: Path, target: Path, progress: Progress, made: list[Path]) -> None:
    """Under its own name only when it is complete. Never replaces anything."""
    if target.exists():
        if digest(target) != digest(file):
            raise OSError(f"{target} is there already")
        progress.step(file.stat().st_size)
        return
    unfinished = target.with_name(f"{target.name}.part")
    copy(file, unfinished, progress, made, is_dear=True)
    made.append(target)
    unfinished.replace(target)
    place.keep_names(target.parent)


def copy(
    file: Path, target: Path, progress: Progress, made: list[Path], is_dear: bool = False
) -> str:
    """Reads the copy back, compares it, and gives back its digest. `is_dear`: it must have
    reached the drive itself, and not only the memory of the system."""
    make_private(target.parent)
    before = hashlib.blake2b()
    made.append(target)
    with file.open("rb") as source, target.open("wb") as stream:
        while piece := source.read(PIECE):
            stream.write(piece)
            before.update(piece)
            progress.step(len(piece))
        stream.flush()
        if is_dear:
            os.fsync(stream.fileno())
    if digest(target) != before.digest():
        raise OSError(f"{target} differs from the original")
    with suppress(OSError):
        shutil.copystat(file, target)
    return before.hexdigest()


def check(file: Path, progress: Progress) -> None:
    """The whole database, as thoroughly as SQLite can."""
    with closing(read_only(file)) as db:
        db.set_progress_handler(progress.cancelled.is_set, 100_000)
        try:
            answer = db.execute("PRAGMA integrity_check(1)").fetchone()[0]
        except sqlite3.OperationalError:
            progress.step()  # because it was cancelled
            raise
    if answer != "ok":
        raise Refused(
            f"The catalogue has a fault ({answer}), so it was not moved. Go back to a backup "
            "first, under “Backups”."
        )


# ---------- afterwards ----------


def remember(home: Path, note: Move) -> None:
    place.write_at_once(home / NOTE, note.model_dump_json())


def forget(home: Path) -> None:
    (home / NOTE).unlink(missing_ok=True)


def finish(home: Path, current: Path) -> tuple[list[str], bool]:
    """Deletes the old catalogue once the new one is open, or what an interrupted move has copied.
    Gives back what could not be deleted, and whether the catalogue has moved."""
    try:
        note = Move.model_validate_json((home / NOTE).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return [], False
    except (OSError, ValueError):
        log.exception("The note about a moved catalogue cannot be read")
        forget(home)
        return [], False
    old, new = Path(note.old), Path(note.new)
    if place.same(old, current) or note.digest is None:  # it did not come to the switch
        if not place.same(new, current) and (new / UNFINISHED).is_file():
            undo(new, old)
        forget(home)
        return [], False
    if not old.is_dir():  # its drive is unplugged. Perhaps next time.
        return [], False
    file = old / FILE
    if file.is_file() and digest(file).hex() != note.digest:
        log.warning("%s was used again after the move, so it stays", file)
        forget(home)
        return [str(file)], True
    # Without its catalogue, all has gone already, or this is another drive with the same letter.
    left = clear(old, note.copied) if file.is_file() else []
    remove_empty(old)
    if not place.same(old, home) and old.name.lower() == OUR_NAME.lower():
        with suppress(OSError):  # something else is in it
            old.rmdir()
    if not left:
        forget(home)
    return left, True


def clear(folder: Path, copied: Collection[str]) -> list[str]:
    """Deletes what belongs to a catalogue. Of backups only those that were `copied`. The
    catalogue itself goes at the very end, because it proves that this is the right folder."""
    parts = parts_of(folder)
    itself = parts.pop("catalogue")
    for kind in DEAR:
        parts[kind] = [f for f in parts[kind] if f.relative_to(folder).as_posix() in copied]
    left = remove([
        *(file for some in parts.values() for file in some),
        *(folder / "backups").glob("catalogue *.part"),
        *there(folder / UPGRADING, folder / f"{FILE}.part"),
    ])  # fmt: skip
    if left:
        return left  # the next start needs the proof
    return remove([*there(folder / LOCK), *reversed(itself)])


def undo(new: Path, old: Path) -> None:
    """Clears away what an unfinished move has copied. Nobody has used it yet."""
    copied = [
        name for file in (f for kind in DEAR for f in parts_of(old)[kind])
        if is_same_size(file, new / (name := file.relative_to(old).as_posix()))
    ]  # fmt: skip
    clear(new, copied)
    remove([new / UNFINISHED])
    remove_empty(new)


def is_same_size(one: Path, other: Path) -> bool:
    return other.is_file() and one.stat().st_size == other.stat().st_size


def remove(files: Sequence[Path]) -> list[str]:
    left = []
    for file in files:
        try:
            file.unlink(missing_ok=True)
        except OSError as error:
            log.warning("%s could not be deleted: %s", file, error)
            left.append(str(file))
    return left


def remove_empty(folder: Path) -> None:
    """Only folders inside that are ours and empty."""
    for one in [
        folder / "backups", folder / "services", folder / "temporary",
        *folder.glob("thumbs/*"), folder / "thumbs", *folder.glob("damaged *"),
    ]:  # fmt: skip
        with suppress(OSError):
            one.rmdir()


# ---------- using another catalogue ----------


def adopt(db: sqlite3.Connection | None, folder: Path) -> None:
    """Prepares the catalogue in another folder. It gets the settings of this computer from `db`,
    or none: those of another one could open the computer to the network without a word. Where its
    backups go belongs to it and stays."""
    keys = [key for key in OURS if key not in (KEY, "backup_state", erasing.KEY)]
    marks = ", ".join("?" * len(keys))
    ours = [
        tuple(row)
        for row in (
            db.execute(f"SELECT key, value FROM setting WHERE key IN ({marks})", keys) if db else ()
        )
    ]
    with Catalogue(folder, may_begin=False) as other, other.write() as there:
        there.execute(f"DELETE FROM setting WHERE key IN ({marks})", keys)
        there.executemany("INSERT INTO setting VALUES (?, ?)", ours)
