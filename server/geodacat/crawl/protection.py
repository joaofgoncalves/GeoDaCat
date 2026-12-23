"""Takes away a process's right to change files (ADR 9)."""

import ctypes
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from geodacat.paths import make_private

if sys.platform == "win32":
    from geodacat.crawl import rights_windows
else:
    import resource

    from geodacat.crawl import rights_linux

NO_CRASH_WINDOWS = 0x0001 | 0x0002 | 0x8000
OUR_FOLDER = "GEODACAT_TEMP_DIR"


def is_ours(path: Path) -> bool:
    """Whether this user, an administrator or the system has made a file or folder, and no other
    account on this computer."""
    try:
        if sys.platform == "win32":
            trusted = {*rights_windows.KEEPERS, rights_windows.own_account()}
            return rights_windows.owner_of(path) in trusted
        else:
            return path.stat().st_uid in (0, os.getuid())
    except OSError:
        return False


def lower_own_rights(may_connect: bool = False) -> bool:
    """Afterwards the system refuses writes to normal folders. This cannot be undone. False when
    this computer cannot do that, so that only our own care protects the data."""
    if sys.platform == "win32":
        rights_windows.lower_own_rights()
        return True
    else:
        folder = temporary_folder()
        return rights_linux.give_up_writing(folder if folder.is_dir() else None, may_connect)


def can_protect() -> bool:
    if sys.platform == "win32":
        return True
    else:
        return rights_linux.level() > 0


def temporary_folder() -> Path:
    if sys.platform == "win32":
        return Path(tempfile.gettempdir()) / "GeoDaCat readers"
    # Not in `/tmp`, where others could have made the folder first, and which often lies in memory.
    if chosen := os.environ.get(OUR_FOLDER):
        return Path(chosen)
    base = Path(os.environ.get("XDG_CACHE_HOME", ""))
    return (base if base.is_absolute() else Path.home() / ".cache") / "GeoDaCat" / "temporary"


def remove_old_folders(home: Path, prefix: str) -> None:
    """Discard folders left behind for more than a day by other reader pools."""
    cutoff = time.time() - 86_400
    for left in home.parent.glob(f"{prefix}*"):
        if left == home:
            continue
        try:
            modified = left.stat().st_mtime
        except FileNotFoundError:
            continue  # another pool closed after the listing
        if modified < cutoff:
            shutil.rmtree(left, ignore_errors=True)


def use_own_temporary_folder() -> None:
    """The only place where a process without rights can write. To be called before losing them.

    Libraries need it: SQLite, for example, sorts long lists in a file, also inside PROJ.
    """
    folder = make_temporary_folder()
    for name in ("TMP", "TEMP") if sys.platform == "win32" else ("TMPDIR", "SQLITE_TMPDIR"):
        os.environ[name] = str(folder)
    tempfile.tempdir = None  # a library may have asked for the folder before


def make_temporary_folder() -> Path:
    """It is missing on a new computer, and after somebody has emptied the temporary files."""
    folder = temporary_folder()
    make_private(folder)
    if sys.platform == "win32":
        rights_windows.let_readers_write(folder)
    elif not is_ours(folder):
        raise PermissionError(f"The folder {folder} belongs to somebody else.")
    return folder


def crash_quietly() -> None:
    """No "program has stopped working" window, which would keep a crashed reader alive, and no
    copy of its memory on the disk."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetErrorMode(NO_CRASH_WINDOWS)
    else:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
