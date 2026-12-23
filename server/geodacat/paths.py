"""What paths mean on this system.

Windows refuses paths over 260 characters unless they carry a prefix. Only file access needs it:
the catalogue and the interface always use the normal form.
"""

import ctypes
import os
import sys
import threading
from pathlib import Path

from geodacat import mounts

PREFIX = "\\\\?\\"
DRIVE_REMOTE = 4
LIMIT = 240  # a margin below 260, for the names that programs append
PATIENCE = 20.0  # seconds that a drive in the network may take to answer
asked: dict[str, threading.Event] = {}  # drives that have not answered yet


def key_of(path: str) -> str:
    """What tells two paths apart. For Windows `A.tif` and `a.tif` are one file, for Linux two."""
    return path.lower() if os.name == "nt" else path


def separator_of(root: str) -> str:
    """Also for the paths in a catalogue that comes from another system."""
    windows = os.name == "nt" or root.startswith("\\\\") or root[1:2] == ":"
    return "\\" if windows else "/"


def bare(folder: str) -> str:
    """Without the separator at its end."""
    return folder.rstrip("\\/" if separator_of(folder) == "\\" else "/")


def below(folder: str, root: str) -> str:
    """The part of a path behind a folder that it lies in, as the catalogue writes it."""
    inside = bare(folder)[len(bare(root)) + 1 :]
    return inside.replace("\\", "/") if separator_of(root) == "\\" else inside


def is_inside(path: str, folder: str) -> bool:
    """Whether a path is a folder or lies below it. Looks at the names only."""
    inner, outer = key_of(bare(path)), key_of(bare(folder))
    separator = separator_of(folder)
    return f"{inner}{separator}".startswith(f"{outer}{separator}")


def extended(path: str | Path) -> str:
    """The form that works at any length."""
    text = os.path.abspath(path)  # noqa: PTH100  (resolve() would follow links)
    if os.name != "nt" or text.startswith(PREFIX):
        return text
    if text.startswith("\\\\"):
        return f"{PREFIX}UNC{text[1:]}"
    return PREFIX + text


def openable(path: str | Path) -> str:
    """The normal form where it works, because some format libraries do not know the prefix."""
    text = os.path.abspath(path)  # noqa: PTH100
    return extended(text) if len(text) >= LIMIT else text


def make_private(folder: Path) -> None:
    """A folder of ours that no other user of the computer can look into. Windows sees to that by
    itself below the user's profile. A folder that is there already stays as it is."""
    if sys.platform != "win32" and not folder.is_dir():
        folder.parent.mkdir(parents=True, exist_ok=True)
        folder.mkdir(mode=0o700, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)


def on_network(folder: Path) -> bool:
    """True for shares, also when they have a drive letter."""
    if sys.platform != "win32":
        drive = mounts.mount_of(os.path.abspath(folder))  # noqa: PTH100
        return drive is not None and drive.is_network

    def is_share(path: str) -> bool:
        return path.startswith("\\\\") and not path.startswith(("\\\\?\\", "\\\\.\\"))

    if is_share(str(folder)):
        return True
    path = os.path.realpath(folder)  # also resolves mapped drives and links to their target
    if is_share(path):
        return True
    root = os.path.splitdrive(path)[0] + "\\"
    return bool(ctypes.windll.kernel32.GetDriveTypeW(root) == DRIVE_REMOTE)


def has_content(folder: str | Path) -> bool:
    """A share without connection can look like an empty folder."""
    if not answers(folder):
        return False
    try:
        return next(Path(extended(folder)).iterdir(), None) is not None
    except OSError:
        return False


def look_at(place: str) -> None:
    Path(place).stat()


def answers(folder: str | Path) -> bool:
    """False when a drive in the network keeps us waiting. Windows gives up by itself. Linux may
    wait for ever, and whoever asked can then do nothing else. So a thread asks that nobody needs,
    and never a second one while the first is still waiting."""
    place = os.path.abspath(folder)  # noqa: PTH100
    if sys.platform == "win32" or not on_network(Path(place)):
        return True
    done = asked.get(place)
    if done is None:
        done = asked[place] = threading.Event()

        def ask(place: str, done: threading.Event) -> None:
            try:
                look_at(place)
            except OSError:
                pass  # an answer too
            finally:
                asked.pop(place, None)
                done.set()

        threading.Thread(target=ask, args=(place, done), name="ask-drive", daemon=True).start()
        return done.wait(PATIENCE)
    return done.wait(0.1)


# Programs that show files which are not on this computer as an ordinary local drive.
CLOUD_DRIVES = ("google drive", "pcloud", "box", "dropbox", "icloud", "mega", "onedrive", "koofr")


def drive_label(root: str) -> str:
    """The name of a local drive such as `D:\\`, or nothing."""
    if sys.platform != "win32" or ctypes.windll.kernel32.GetDriveTypeW(root) != 3:
        return ""  # asking an absent network drive or an empty CD drive can take long
    name = ctypes.create_unicode_buffer(261)
    ctypes.windll.kernel32.GetVolumeInformationW(root, name, 261, None, None, None, None, 0)
    return name.value


def cloud_drive(path: str | Path) -> str | None:
    """The name of the cloud drive a path lies on. Reading there downloads every file."""
    if sys.platform != "win32":
        drive = mounts.mount_of(os.path.abspath(path))  # noqa: PTH100
        return drive.cloud if drive else None
    label = drive_label(os.path.splitdrive(os.path.abspath(path))[0] + "\\")  # noqa: PTH100
    return label if label.lower().startswith(CLOUD_DRIVES) else None
