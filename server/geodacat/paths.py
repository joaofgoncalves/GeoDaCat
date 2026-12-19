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
