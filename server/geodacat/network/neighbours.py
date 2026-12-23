"""Folders on other computers: known places, the computers of this network and what they share.

GeoDaCat never asks for a password of another computer. Windows does that in Explorer, and
remembers it for all programs of the user."""

import ctypes
import json
import logging
import os
import re
import socket
import struct
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from geodacat.network import shares_linux
from geodacat.network.shares import mapped_to

log = logging.getLogger(__name__)
ROOT = "\\\\"
SERVER = re.compile(r"\w[\w.\-]{0,254}")
FILE_SHARING = 445  # the port of it
QUICK = 3.0  # seconds; a computer that is there answers at once
PATIENCE = 25.0  # seconds for the list that Windows makes
DISK = 0  # the kind of an ordinary shared folder
# What Windows says when it wants to know who is asking.
SIGN_IN = frozenset((5, 86, 1219, 1326, 1327, 1328, 1330, 1331, 1907, 1909, 2242))

# "Network" of Windows Explorer. It finds computers in several ways, and knows more than any
# single question to the network. Items without such a path are printers, televisions and so on.
LIST = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$network = (New-Object -ComObject Shell.Application).NameSpace(0x12)
$found = @($network.Items() | Where-Object { $_.Path -like '\\*' } | ForEach-Object { $_.Path })
ConvertTo-Json -Compress -InputObject $found
"""


class NoAnswer(Exception):
    """The computer is off, or shares nothing with this one."""


class SignIn(Exception):
    """The computer wants a name and a password."""


@dataclass(frozen=True)
class Place:
    name: str
    path: str
    about: Literal["drive", "saved", "catalogue"]


def server_of(path: str) -> str | None:
    r"""`NAS` for `\\NAS`, but None for a share or a folder in it."""
    text = path.replace("/", "\\").rstrip("\\")
    name = text.removeprefix(ROOT)
    return name if text.startswith(ROOT) and SERVER.fullmatch(name) else None


def wants_sign_in(error: OSError) -> bool:
    return getattr(error, "winerror", None) in SIGN_IN


# ---------- known places ----------


def known(sources: Iterable[str]) -> list[Place]:
    """Without asking the network: what the user has used in Windows or here before."""
    if sys.platform != "win32":
        return [Place(name, folder, "drive") for name, folder in shares_linux.places()]
    drives, connected = drives_of_user()
    found = [*drives, *saved_places()]
    for path in sources:
        if path.startswith(ROOT):
            share = "\\".join(path.split("\\")[:4])
            found.append(Place(spoken(share), share, "catalogue"))
    seen, result = set(connected), []
    for place in found:
        key = place.path.rstrip("\\").lower()
        if key not in seen:
            seen.add(key)
            result.append(place)
    return result


def spoken(path: str) -> str:
    r"""`Maps on NAS` for `\\NAS\GIS\Maps`."""
    server, *rest = path.removeprefix(ROOT).rstrip("\\").split("\\")
    return f"{rest[-1]} on {server}" if rest else server


def drives_of_user() -> tuple[list[Place], set[str]]:
    """Letters that stand for shares, and the shares that need not be offered a second time."""
    if sys.platform != "win32":
        return [], set()
    import winreg

    places, connected = [], set()
    letters = ctypes.windll.kernel32.GetLogicalDrives()
    for number in range(26):
        drive = f"{chr(65 + number)}:"
        if letters & (1 << number) and (share := mapped_to(drive)):
            places.append(Place(f"{spoken(share)} ({drive})", f"{drive}\\", "drive"))
            connected.add(share.rstrip("\\").lower())
    try:  # those that Windows could not connect at sign-in
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Network") as key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                letter = winreg.EnumKey(key, index)
                with winreg.OpenKey(key, letter) as drive_key:
                    share = str(winreg.QueryValueEx(drive_key, "RemotePath")[0])
                if share.startswith(ROOT) and share.rstrip("\\").lower() not in connected:
                    places.append(Place(f"{spoken(share)} ({letter.upper()}:)", share, "drive"))
    except OSError:
        pass  # there are none
    return places, connected


def saved_places(folder: Path | None = None) -> list[Place]:
    """What somebody added in Explorer with "Add a network location"."""
    if folder is None:
        folder = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Network Shortcuts"
    found = []
    try:
        for entry in sorted(folder.iterdir()):
            link = entry if entry.suffix.lower() == ".lnk" else entry / "target.lnk"
            if link.is_file() and (target := target_of(link.read_bytes())):
                found.append(Place(entry.name.removesuffix(".lnk"), target, "saved"))
    except OSError:
        pass  # nobody ever added one, or we may not look
    return found


def target_of(link: bytes) -> str | None:
    """The share that a shortcut leads to. Microsoft describes the layout in MS-SHLLINK."""
    try:
        size, flags = struct.unpack_from("<I16xI", link)
        at = size
        if flags & 1:  # a list of items for Explorer comes first
            at += 2 + struct.unpack_from("<H", link, at)[0]
        if not flags & 2:
            return None
        head, parts, _, _, net, suffix = struct.unpack_from("<6I", link, at + 4)
        if not parts & 2:
            return None  # it leads to a folder of this computer
        wide = struct.unpack_from("<I", link, at + 32)[0] if head >= 0x24 else 0
        net += at
        name = struct.unpack_from("<I", link, net + 8)[0]
        if name > 0x14:
            share = wide_text(link, net + struct.unpack_from("<I", link, net + 20)[0])
        else:
            share = narrow_text(link, net + name)
        rest = wide_text(link, at + wide) if wide else narrow_text(link, at + suffix)
    except (struct.error, ValueError):
        return None  # not a shortcut, or a damaged one
    path = f"{share}\\{rest}".rstrip("\\")
    return path if path.startswith(ROOT) else None


def narrow_text(data: bytes, at: int) -> str:
    return data[at : data.index(b"\0", at)].decode("mbcs" if os.name == "nt" else "latin-1")


def wide_text(data: bytes, at: int) -> str:
    end = at
    while data[end : end + 2] not in (b"\0\0", b""):
        end += 2
    return data[at:end].decode("utf-16-le")


# ---------- computers and their shares ----------


def computers() -> list[str]:
    r"""Paths such as `\\NAS` that Windows finds now. May take some seconds."""
    if sys.platform != "win32":
        return []
    shell = Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        # In a process of its own, because Explorer's parts can wait for ever.
        done = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command", LIST],
            capture_output=True, timeout=PATIENCE, check=True, stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )  # fmt: skip
        paths = json.loads(done.stdout.decode("utf-8-sig") or "[]")
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        log.warning("Windows could not list the computers of the network: %s", error)
        return []
    names = {name.lower(): name for path in paths if (name := server_of(str(path)))}
    own = socket.gethostname().lower()
    return [ROOT + names[key] for key in sorted(names) if key != own]


def shares(server: str) -> list[str]:
    """The names of the folders that a computer shares. Windows keeps hidden ones to itself."""
    try:
        socket.create_connection((server, FILE_SHARING), timeout=QUICK).close()
    except (OSError, UnicodeError) as error:
        raise NoAnswer from error
    code, found = listed(server)
    if code in SIGN_IN:
        raise SignIn
    if code:
        raise NoAnswer
    names = [name for name, kind in found if kind == DISK and not name.endswith("$")]
    return sorted(names, key=str.casefold)


def listed(server: str) -> tuple[int, list[tuple[str, int]]]:
    """Names and kinds of all shares, or the number of the error."""
    if sys.platform != "win32":
        return 50, []
    from ctypes import wintypes

    class Share(ctypes.Structure):
        _fields_ = [
            ("name", wintypes.LPWSTR),
            ("kind", wintypes.DWORD),
            ("remark", wintypes.LPWSTR),
        ]

    data = ctypes.POINTER(Share)()
    read, total = wintypes.DWORD(), wintypes.DWORD()
    code = ctypes.windll.netapi32.NetShareEnum(
        ctypes.c_wchar_p(ROOT + server), 1, ctypes.byref(data), wintypes.DWORD(0xFFFFFFFF),
        ctypes.byref(read), ctypes.byref(total), None,
    )  # fmt: skip
    try:
        found = [(data[i].name, int(data[i].kind)) for i in range(read.value)] if data else []
    finally:
        if data:
            ctypes.windll.netapi32.NetApiBufferFree(data)
    return code, found
