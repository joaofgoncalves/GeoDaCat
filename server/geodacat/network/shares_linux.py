r"""Folders of other computers that Linux has connected, and how Windows calls them.

Linux shows a share as a folder of its own, such as `/mnt/nas`. Other computers know it as
`\\NAS\GIS`. Connecting one needs a name and a password, which is up to the file manager.
"""

import os
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote, unquote

from geodacat import mounts

SMB = ("cifs", "smb3", "smbfs")
SAMBA = Path("/etc/samba/smb.conf")
BY_USERS = Path("/var/lib/samba/usershares")
NO_FOLDERS = ("global", "homes", "printers", "print$")


def as_windows(text: str) -> str:
    r"""`smb://NAS/GIS` and `//NAS/GIS` as `\\NAS\GIS`. Anything else as it is."""
    text = re.sub(r"^smb://(?:[^/@]*@)?", "//", text, flags=re.I)
    return text.replace("/", "\\").rstrip("\\") if text.startswith("//") else text


def as_address(path: str) -> str:
    r"""`\\NAS\GIS` as `smb://NAS/GIS`, which file managers open."""
    return "smb:" + quote(path.replace("\\", "/"))


def connected() -> Iterator[tuple[str, str]]:
    r"""Folder and network path, such as `/mnt/nas` and `\\NAS\GIS`."""
    for mount in mounts.mounts():
        if mount.kind in SMB:
            yield mount.point, as_windows(mount.device)
        elif mount.kind == "fuse.gvfsd-fuse":  # GNOME: smb-share:server=nas,share=gis
            for folder in inside(mount.point):
                kind, _, rest = Path(folder).name.partition(":")
                facts = dict(part.split("=", 1) for part in rest.split(",") if "=" in part)
                if kind == "smb-share" and "server" in facts and "share" in facts:
                    server, share = unquote(facts["server"]), unquote(facts["share"])
                    yield folder, f"\\\\{server}\\{share}"
        elif mount.kind == "fuse.kio-fuse":  # KDE: smb/ana@nas/gis
            for server in inside(f"{mount.point}/smb"):
                for folder in inside(server):
                    name = Path(server).name.rpartition("@")[2]
                    yield folder, f"\\\\{name}\\{Path(folder).name}"


def inside(folder: str) -> list[str]:
    try:
        return sorted(entry.path for entry in os.scandir(folder))
    except OSError:
        return []


def network_path(path: str) -> str | None:
    r"""`\\NAS\GIS\Maps` for `/mnt/nas/Maps`, or None."""
    found = [(folder, share) for folder, share in connected() if mounts.is_in(path, folder)]
    if not found:
        return None
    folder, share = max(found, key=lambda pair: len(pair[0]))
    return share + path[len(folder) :].rstrip("/").replace("/", "\\")


def local_place(path: str) -> str | None:
    r"""`/mnt/nas/Maps` for `\\NAS\GIS\Maps`, when that share is connected."""
    path = as_windows(path)
    for folder, share in connected():
        if f"{path}\\".lower().startswith(f"{share}\\".lower()):
            return folder + path[len(share) :].replace("\\", "/")
    return None


def places() -> Iterator[tuple[str, str]]:
    """Name and folder of every connected drive of the network."""
    shares = dict(connected())
    for folder, share in shares.items():
        server, _, rest = share[2:].partition("\\")
        yield f"{rest.rpartition('\\')[2] or server} on {server}", folder
    for mount in mounts.mounts():
        if not mount.is_network or mount.point in shares or mount.kind in (
            "autofs", "fuse.gvfsd-fuse", "fuse.kio-fuse",
        ):  # fmt: skip
            continue
        if mount.cloud:
            yield f"{Path(mount.point).name} ({mount.cloud})", mount.point
            continue
        host, separator, folder = mount.device.partition(":")
        name = Path(folder).name if separator and host else ""
        yield f"{name or Path(mount.point).name} on {host}" if name else mount.point, mount.point


def own_shares(config: Path = SAMBA, by_users: Path = BY_USERS) -> list[tuple[str, str]]:
    """Name and folder of everything that Samba shares here, as far as we may read about it."""
    found = {}
    name = ""
    for line in text_of(config).splitlines():
        line = line.strip()
        if match := re.fullmatch(r"\[(.+)\]", line):
            name = match[1].strip()
        elif name.lower() not in NO_FOLDERS and (
            match := re.fullmatch(r"(?:path|directory)\s*=\s*(/[^%]*)", line, re.I)
        ):
            found[name] = match[1].rstrip("/") or "/"
    for file in inside(str(by_users)):
        if match := re.search(r"^path=(/.*)$", text_of(Path(file)), re.M):
            found[Path(file).name] = match[1].rstrip("/") or "/"
    return list(found.items())


def text_of(file: Path) -> str:
    try:
        return file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
