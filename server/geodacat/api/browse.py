"""Lets the user pick a folder of the host in the interface."""

import ctypes
import os
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from geodacat.paths import extended

router = APIRouter(prefix="/api", tags=["sources"])
HIDDEN, SYSTEM = 0x2, 0x4
DRIVE_TYPES = {2: "Removable", 3: "Local disk", 4: "Network drive", 5: "CD drive"}
MAX_FOLDERS = 2000


class FolderEntry(BaseModel):
    name: str
    path: str


class Places(BaseModel):
    path: str  # empty for the list of drives
    parent: str | None
    folders: list[FolderEntry]


@router.get("/browse", operation_id="browse")
def browse(path: str = "") -> Places:
    path = path.strip().strip('"')
    if not path:
        return Places(path="", parent=None, folders=starting_points())
    folder = Path(path)
    if not folder.is_absolute():
        raise HTTPException(400, "Please give the full path.")
    found = []
    try:
        with os.scandir(extended(folder)) as entries:
            for entry in entries:
                attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
                if entry.is_dir() and not attributes & (HIDDEN | SYSTEM):
                    found.append(FolderEntry(name=entry.name, path=str(folder / entry.name)))
    except OSError as error:
        raise HTTPException(400, f"{path} cannot be opened: {error.strerror}.") from error
    found.sort(key=lambda place: place.name.casefold())
    parent = "" if folder.parent == folder else str(folder.parent)
    return Places(path=str(folder), parent=parent, folders=found[:MAX_FOLDERS])


def starting_points() -> list[FolderEntry]:
    home = Path.home()
    places = [FolderEntry(name="Documents", path=str(home / "Documents"))]
    places = [p for p in places if Path(p.path).is_dir()]
    if sys.platform != "win32":
        return [*places, FolderEntry(name="/", path="/")]
    letters = ctypes.windll.kernel32.GetLogicalDrives()
    for number in range(26):
        if letters & (1 << number):
            root = f"{chr(65 + number)}:\\"
            kind = DRIVE_TYPES.get(ctypes.windll.kernel32.GetDriveTypeW(root))
            if kind:
                places.append(
                    FolderEntry(name=f"{root[:2]}  {drive_name(root) or kind}", path=root)
                )
    return places


def drive_name(root: str) -> str:
    if ctypes.windll.kernel32.GetDriveTypeW(root) != 3:
        return ""  # asking an absent network drive or an empty CD drive can take long
    name = ctypes.create_unicode_buffer(261)
    ctypes.windll.kernel32.GetVolumeInformationW(root, name, 261, None, None, None, None, 0)
    return name.value
