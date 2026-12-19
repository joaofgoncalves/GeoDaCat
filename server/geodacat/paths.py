"""Windows refuses paths over 260 characters unless they carry a prefix. Only file access needs
it: the catalogue and the interface always use the normal form."""

import ctypes
import os
import sys
from pathlib import Path

PREFIX = "\\\\?\\"
DRIVE_REMOTE = 4
LIMIT = 240  # a margin below 260, for the names that programs append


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


def on_network(folder: Path) -> bool:
    """True for shares, also when they have a drive letter."""
    if sys.platform != "win32":
        return False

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
    try:
        return next(Path(extended(folder)).iterdir(), None) is not None
    except OSError:
        return False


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
    label = drive_label(os.path.splitdrive(os.path.abspath(path))[0] + "\\")  # noqa: PTH100
    return label if label.lower().startswith(CLOUD_DRIVES) else None
