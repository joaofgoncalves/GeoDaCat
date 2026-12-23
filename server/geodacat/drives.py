"""What kind of drive a folder lies on, as far as a database cares."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

if sys.platform == "win32":
    from geodacat import drives_windows as system
else:
    from geodacat import drives_linux as system

# Made for sticks and cameras: a power cut can damage them, and they know no owners of files.
SIMPLE = ("fat", "vfat", "msdos", "exfat")


@dataclass(frozen=True)
class Drive:
    kind: str  # such as NTFS, exFAT or ext4; empty when nobody can tell
    can_leave: bool  # a stick, a card, or a disk on a cable

    @property
    def is_simple(self) -> bool:
        return self.kind.lower().startswith(SIMPLE)


def drive_of(folder: Path) -> Drive:
    return Drive(*system.about(os.path.abspath(folder)))  # noqa: PTH100


# How programs that keep a folder the same on several computers mark it.
MARKS = {
    ".dropbox": "Dropbox", ".dropbox.cache": "Dropbox", ".stfolder": "Syncthing",
    ".seafile-data": "Seafile", ".tmp.driveupload": "Google Drive", ".resilio-sync": "Resilio",
    ".owncloudsync.log": "ownCloud", ".nextcloudsync.log": "Nextcloud", ".sync": "Resilio",
    ".megaignore": "MEGA",
}  # fmt: skip
NAMES = {
    "onedrive": "OneDrive", "dropbox": "Dropbox", "google drive": "Google Drive",
    "iclouddrive": "iCloud", "nextcloud": "Nextcloud", "owncloud": "ownCloud",
    "pcloud drive": "pCloud", "pcloudsync": "pCloud",
}  # fmt: skip


def synced_by(folder: Path) -> str | None:
    """The program that copies this folder to other computers, if one can be recognised."""
    place = Path(os.path.realpath(folder))
    if name := system.synced_by(str(place), str(nearest(place))):
        return name
    for one in (place, *place.parents):
        # Such as "OneDrive - University" and "Dropbox (Work)".
        name = one.name.lower().split(" - ")[0].split(" (")[0]
        if name in NAMES:
            return NAMES[name]
        for mark, program in MARKS.items():
            if (one / mark).exists():
                return program
        try:
            if any(one.glob(".sync_*.db")) or any(one.glob("._sync_*.db")):
                return "Nextcloud"
        except OSError:
            continue
    return None


def nearest(folder: Path) -> Path:
    """The folder itself, or the first one above it that is there."""
    return next((one for one in (folder, *folder.parents) if one.is_dir()), folder)
