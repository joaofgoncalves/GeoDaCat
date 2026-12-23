"""Lets the user pick a folder of the host in the interface."""

import ctypes
import os
import re
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from geodacat import desktop_linux, mounts
from geodacat.api.datasets import open_in_explorer
from geodacat.api.security import AnyCaller, Caller, host_only, who_may_change
from geodacat.api.services import OpenCatalogue
from geodacat.network import neighbours, shares_linux
from geodacat.network.addresses import is_on_private_network
from geodacat.paths import answers, cloud_drive, drive_label, extended

router = APIRouter(prefix="/api", tags=["sources"])
HIDDEN, SYSTEM = 0x2, 0x4
DRIVE_TYPES = {2: "Removable", 3: "Local disk", 4: "Network drive", 5: "CD drive"}
MAX_FOLDERS = 2000
FULL_PATH = (
    r"Please give the full path, for example D:\GIS or \\NAS\GIS."
    if sys.platform == "win32"
    else "Please give the full path, for example /home/ana/GIS or /mnt/data."
)
CONNECT = "Open it in the file manager and sign in there. Then choose it here under “Network”."


class FolderEntry(BaseModel):
    name: str
    path: str
    # Why a place on the network is offered: a connected drive, saved in Windows, used here.
    about: Literal["drive", "saved", "catalogue"] | None = None


class Places(BaseModel):
    path: str  # empty for the list of drives, two backslashes for the network
    parent: str | None
    folders: list[FolderEntry]
    cloud: str | None = None  # the name of the cloud drive this is on
    sign_in: bool = False  # another computer wants to know who is asking


class Computers(BaseModel):
    folders: list[FolderEntry]


class Window(BaseModel):
    path: str = Field(max_length=1000)


# Windows signs in to a server just by looking at its folders. A page or a web service could have
# an address opened, but it cannot send this, so the question is no GET.
@router.post("/browse", operation_id="browse", dependencies=[Depends(who_may_change)])
def browse(who: AnyCaller, catalogue: OpenCatalogue, window: Window) -> Places:
    path = window.path.strip().strip('"')
    if path in ("\\\\", "//"):
        with catalogue.read() as db:
            sources = [row[0] for row in db.execute("SELECT path FROM source ORDER BY path")]
        known = [FolderEntry(**asdict(place)) for place in neighbours.known(sources)]
        return Places(path=neighbours.ROOT, parent=None, folders=known)
    path = local(path)
    check_server(who, path)
    if not path:
        return Places(path="", parent=None, folders=starting_points())
    if sys.platform != "win32" and path.startswith(neighbours.ROOT):
        # Connecting a share is up to the file manager, which asks for the password.
        there = [
            FolderEntry(name=share.rpartition("\\")[2], path=folder)
            for folder, share in shares_linux.connected()
            if share.lower().startswith(f"{path}\\".lower())
        ]
        return Places(path=path, parent=neighbours.ROOT, folders=there, sign_in=not there)
    if server := neighbours.server_of(path):
        return shares_of(server)
    folder = Path(path)
    if not folder.is_absolute():
        raise HTTPException(400, "Please give the full path.")
    parent = "" if folder.parent == folder else str(folder.parent)
    if folder.parent == folder and path.startswith(("\\\\", "//")):
        parent = neighbours.ROOT + folder.drive.removeprefix(neighbours.ROOT).split("\\")[0]
    if not answers(folder):
        raise HTTPException(400, f"{path} does not answer. Is the other computer switched on?")
    try:
        found = folders_in(folder)
    except OSError as error:
        if neighbours.wants_sign_in(error) and str(folder).startswith(neighbours.ROOT):
            return Places(path=str(folder), parent=parent, folders=[], sign_in=True)
        raise HTTPException(400, f"{path} cannot be opened: {error.strerror}.") from error
    found.sort(key=lambda place: place.name.casefold())
    return Places(
        path=str(folder), parent=parent, folders=found[:MAX_FOLDERS], cloud=cloud_drive(folder)
    )


def folders_in(folder: Path) -> list[FolderEntry]:
    found = []
    with os.scandir(extended(folder)) as entries:
        for entry in entries:
            try:
                attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
                hidden = attributes & (HIDDEN | SYSTEM) or is_hidden(entry.name)
                if entry.is_dir() and not hidden:
                    found.append(FolderEntry(name=entry.name, path=str(folder / entry.name)))
            except OSError:
                continue  # such as a drive that has lost its connection
    return found


def is_hidden(name: str) -> bool:
    """On Linux, where the name says so. Also names that no text can show."""
    return sys.platform != "win32" and (name.startswith(".") or not name.isprintable())


def local(path: str) -> str:
    r"""A path as somebody may type it on Linux: `~/data`, or `\\NAS\GIS` and `smb://nas/gis` for
    a share that is connected."""
    if sys.platform == "win32":
        return path
    path = shares_linux.as_windows(path)
    if path.startswith(neighbours.ROOT):
        return shares_linux.local_place(path) or path
    return os.path.expanduser(path)  # noqa: PTH111


def shares_of(server: str) -> Places:
    here = neighbours.ROOT + server
    try:
        names = neighbours.shares(server)
    except neighbours.SignIn:
        return Places(path=here, parent=neighbours.ROOT, folders=[], sign_in=True)
    except neighbours.NoAnswer as error:
        raise HTTPException(
            400, f"{server} does not answer. Is it switched on, and does it share folders?"
        ) from error
    folders = [FolderEntry(name=name, path=f"{here}\\{name}") for name in names]
    return Places(path=here, parent=neighbours.ROOT, folders=folders)


@router.get("/computers", operation_id="listComputers", dependencies=[Depends(who_may_change)])
def list_computers() -> Computers:
    """The computers that Windows finds on this network. Only when somebody asks for them."""
    found = neighbours.computers()
    return Computers(
        folders=[FolderEntry(name=path.removeprefix(neighbours.ROOT), path=path) for path in found]
    )


@router.post(
    "/browse/explorer",
    operation_id="openInExplorer",
    status_code=204,
    dependencies=[Depends(host_only)],
)
def show_in_explorer(window: Window) -> None:
    """Opens a computer of the network in Explorer, where Windows asks for the password.

    Only the computer, whatever stands behind it: Explorer runs a program when it is given one."""
    path = shares_linux.as_windows(window.path).replace("/", "\\")
    server = path.removeprefix(neighbours.ROOT).split("\\")[0]
    if (
        not path.startswith(neighbours.ROOT)
        or '"' in path
        or not neighbours.server_of(neighbours.ROOT + server)
    ):
        raise HTTPException(400, "This is not a place on the network.")
    if sys.platform != "win32":
        share = "\\".join(path.split("\\")[:4])
        desktop_linux.open_address(shares_linux.as_address(share), share)
        return
    open_in_explorer(Path(neighbours.ROOT + server))


def check_server(who: Caller, path: str) -> None:
    """Windows signs in to every server it is sent to. Another computer may not choose one on the
    internet for us."""
    path = path.replace("/", "\\")  # to Windows, both mean the same
    if who.is_host or not path.startswith("\\\\"):
        return
    server = path[2:].split("\\")[0]
    if not is_on_private_network(server):
        raise HTTPException(400, f"{server} was not found on this network.")


def linux_places(home: Path) -> list[FolderEntry]:
    """Home, documents, then the drives as they come. Those of the network have their own list."""
    named = [("Home", home), ("Documents", documents(home))]
    places = [
        FolderEntry(name=name, path=str(p)) for name, p in named if p.is_dir() and p != Path("/")
    ]
    for mount in mounts.mounts():
        is_drive = mount.device.startswith("/dev/") and not mount.device.startswith("/dev/loop")
        if (is_drive or mount.kind == "9p") and not mounts.is_in_system(mount.point):
            places.append(FolderEntry(name=Path(mount.point).name, path=mount.point))
    return [*places, FolderEntry(name="Whole computer (/)", path="/")]


def documents(home: Path) -> Path:
    """The desktop names this folder in the language of the user."""
    base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    try:
        text = (base / "user-dirs.dirs").read_text(encoding="utf-8")
    except (OSError, ValueError):
        text = ""
    found = re.search(r'^XDG_DOCUMENTS_DIR="(?:\$HOME/)?(.+)"$', text, re.M)
    return home / (found[1] if found else "Documents")


def starting_points() -> list[FolderEntry]:
    home = Path.home()
    if sys.platform != "win32":
        return linux_places(home)
    places = [FolderEntry(name="Documents", path=str(home / "Documents"))]
    places = [p for p in places if Path(p.path).is_dir()]
    letters = ctypes.windll.kernel32.GetLogicalDrives()
    for number in range(26):
        if letters & (1 << number):
            root = f"{chr(65 + number)}:\\"
            kind = DRIVE_TYPES.get(ctypes.windll.kernel32.GetDriveTypeW(root))
            if kind:
                places.append(
                    FolderEntry(name=f"{root[:2]}  {drive_label(root) or kind}", path=root)
                )
    return places
