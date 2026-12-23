"""How other computers can open the folders of this one."""

import os
import sys
import time
from collections.abc import Iterable
from functools import lru_cache

from geodacat.network import shares_linux
from geodacat.network.addresses import computer_name
from geodacat.paths import key_of

REMEMBER = 10  # seconds
SHARES = r"SYSTEM\CurrentControlSet\Services\LanmanServer\Shares"


def network_path(path: str) -> str | None:
    r"""The path that also works elsewhere, such as `\\NAS\GIS\Maps`, or None."""
    return find(path, int(time.monotonic() / REMEMBER))


@lru_cache(maxsize=512)
def find(path: str, _period: int) -> str | None:
    """Remembered for a moment, because the interface asks about all sources every second."""
    if path.startswith("\\\\"):
        return path
    if sys.platform != "win32":
        there = shares_linux.network_path(path)
        return there or through_share(path, shares_linux.own_shares(), computer_name())
    drive, rest = os.path.splitdrive(path)
    if share := mapped_to(drive):
        return f"{share}{rest}".rstrip("\\")
    return through_share(path, own_shares(), computer_name())


def through_share(path: str, shares: Iterable[tuple[str, str]], computer: str) -> str | None:
    path = path.rstrip(os.sep)
    wanted = key_of(path) + os.sep
    best: tuple[int, str] | None = None
    for name, folder in shares:
        base = folder.rstrip(os.sep)
        if wanted.startswith(key_of(base) + os.sep) and (best is None or len(base) > best[0]):
            inside = path[len(base) :].replace("/", "\\")
            best = (len(base), f"\\\\{computer}\\{name}{inside}")
    return best[1] if best else None


def mapped_to(drive: str) -> str | None:
    r"""`\\NAS\GIS` for a drive letter that stands for a share."""
    if sys.platform != "win32" or not drive:
        return None
    import ctypes
    from ctypes import wintypes

    size = wintypes.DWORD(1024)
    found = ctypes.create_unicode_buffer(size.value)
    failed = ctypes.windll.mpr.WNetGetConnectionW(drive, found, ctypes.byref(size))
    return None if failed or not found.value.startswith("\\\\") else found.value


def own_shares() -> list[tuple[str, str]]:
    """Name and folder of everything shared here. Windows lists them without special rights."""
    if sys.platform != "win32":
        return []
    import winreg

    shares = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SHARES) as key:
            for index in range(winreg.QueryInfoKey(key)[1]):
                name, lines, _ = winreg.EnumValue(key, index)
                facts = dict(line.split("=", 1) for line in lines if "=" in line)
                if facts.get("Type", "0") == "0" and facts.get("Path"):  # 0: files, not a printer
                    shares.append((facts.get("ShareName", name), facts["Path"]))
    except OSError:
        return []
    return shares
