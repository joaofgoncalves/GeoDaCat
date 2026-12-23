"""Where the catalogue lies (ADR 24).

The folder of GeoDaCat never moves. It holds the logs, what the launcher writes, and a note that
leads to the catalogue when somebody has moved that.
"""

import os
import sys
from contextlib import suppress
from pathlib import Path

from geodacat.errors import Refused
from geodacat.paths import key_of

NOTE = "catalogue folder.txt"


class Unreadable(Exception):
    """There is a note, but nobody can tell where it leads. The message is fit to show."""


def folder_of(home: Path) -> Path:
    try:
        text = (home / NOTE).read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return home
    except (OSError, ValueError) as error:
        raise Unreadable(f"The file {home / NOTE} says where the catalogue lies, but it cannot "
                         f"be read: {error}") from error  # fmt: skip
    if not text or not Path(text).is_absolute():
        raise Unreadable(f"The file {home / NOTE} should say where the catalogue lies, but holds "
                         "no path.")  # fmt: skip
    return Path(text)


def choose(home: Path, folder: Path) -> None:
    """In one step: a power cut leaves either the old note or the new one."""
    if same(folder, home):
        (home / NOTE).unlink(missing_ok=True)
    else:
        write_at_once(home / NOTE, str(folder))
    keep_names(home)


def write_at_once(file: Path, text: str) -> None:
    unfinished = file.with_suffix(".part")
    # The mark at the beginning tells Notepad and the uninstaller how letters are written.
    with unfinished.open("w", encoding="utf-8-sig", newline="") as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    unfinished.replace(file)


def keep_names(folder: Path) -> None:
    """Linux may lose the name of a new file in a power cut, although its content is safe."""
    if sys.platform != "win32":
        with suppress(OSError):  # some drives do not offer it
            handle = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)


def same(one: Path, other: Path) -> bool:
    return key_of(os.path.realpath(one)) == key_of(os.path.realpath(other))


class Closed(Refused):
    """The catalogue is being replaced or moved, or its drive has gone."""

    status = 503

    def __init__(self) -> None:
        super().__init__("GeoDaCat is busy with the catalogue. Please wait a moment.")
