"""What Linux says about a drive. Asks only its own tables, never the drive."""

import os
from pathlib import Path

from geodacat import mounts

DEVICES = Path("/sys/class/block")


def about(folder: str) -> tuple[str, bool]:
    drive = mounts.mount_of(os.path.realpath(folder))
    if drive is None:
        return "", False
    return drive.kind, can_leave(Path(drive.device).name)


def can_leave(device: str) -> bool:
    """For `sdb1` of a USB disk, the folder of the system leads through its USB port."""
    place = Path(os.path.realpath(DEVICES / device))
    if not device or not place.is_dir():
        return False
    if any(part.startswith("usb") for part in place.parts):
        return True
    for one in (place, place.parent):  # the partition does not know, its disk does
        try:
            return (one / "removable").read_text().strip() == "1"
        except OSError:
            continue
    return False


def synced_by(place: str, nearest: str) -> str | None:
    return None  # marks and names tell, see `drives.py`
