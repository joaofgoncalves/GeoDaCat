"""What Linux says about the drives behind its folders. Asking it never waits for a drive."""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

TABLE = Path("/proc/self/mountinfo")
NETWORK = frozenset({
    "9p", "afs", "autofs", "beegfs", "ceph", "cifs", "davfs", "glusterfs", "gpfs", "lustre",
    "ncpfs", "nfs", "nfs4", "smb3", "smbfs", "vboxsf",
})  # fmt: skip
# Programs that show something of this computer as a drive. Any other may ask the internet.
AT_HOME = frozenset({
    "fuse.bindfs", "fuse.cryfs", "fuse.encfs", "fuse.exfat", "fuse.gocryptfs", "fuse.lxcfs",
    "fuse.mergerfs", "fuse.ntfs-3g", "fuse.portal", "fuse.veracrypt", "fuse.snapfuse",
})  # fmt: skip
CLOUD = {
    "fuse.rclone": "rclone", "fuse.onedriver": "OneDrive", "fuse.pcloud": "pCloud",
    "fuse.google-drive-ocamlfuse": "Google Drive", "fuse.s3fs": "S3", "fuse.goofys": "S3",
    "fuse.gcsfuse": "Google Cloud Storage", "fuse.blobfuse2": "Azure", "fuse.koofr": "Koofr",
}  # fmt: skip
# Views into the system itself, not data. `/run` also holds plugged-in drives, which can be
# added by themselves.
NO_DATA = frozenset({"/proc", "/sys", "/dev", "/run"})
SYSTEM = (
    "/proc", "/sys", "/dev", "/boot", "/efi", "/usr", "/nix", "/snap", "/etc", "/ostree",
    "/sysroot", "/init", "/var/lib", "/var/snap", "/var/log", "/var/cache", "/var/tmp",
    "/mnt/wsl", "/mnt/wslg",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Mount:
    point: str
    kind: str  # such as ext4, nfs4 or fuse.sshfs
    device: str  # such as /dev/sda1, nas:/gis or //NAS/GIS

    @property
    def is_network(self) -> bool:
        return self.kind in NETWORK or (self.kind.startswith("fuse.") and self.kind not in AT_HOME)

    @property
    def cloud(self) -> str | None:
        return CLOUD.get(self.kind)


def plain(text: str) -> str:
    r"""The table writes a space as `\040`."""
    if "\\" not in text:
        return text
    raw = re.sub(
        rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), text.encode("utf-8", "surrogateescape")
    )
    return raw.decode("utf-8", "surrogateescape")


@lru_cache(maxsize=2)
def parsed(table: str) -> tuple[Mount, ...]:
    found = []
    for line in table.splitlines():
        before, _, after = line.partition(" - ")
        about, more = before.split(" "), after.split(" ")
        if len(about) > 4 and len(more) > 1:
            found.append(Mount(plain(about[4]), more[0], plain(more[1])))
    return tuple(found)


def mounts() -> tuple[Mount, ...]:
    """In the order in which they were connected. A later one hides earlier ones at its place."""
    try:
        return parsed(TABLE.read_text(encoding="utf-8", errors="surrogateescape"))
    except OSError:
        return ()


def is_in(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def is_in_system(point: str) -> bool:
    """Drives that hold parts of the system and nothing of the user."""
    if is_in(point, "/run"):
        return not is_in(point, "/run/media")
    return point == "/" or any(is_in(point, folder) for folder in SYSTEM)


def mount_of(path: str) -> Mount | None:
    """The drive that a path lies on. Links in the path are not followed: that could ask a drive
    that does not answer."""
    best = None
    for mount in mounts():
        if is_in(path, mount.point) and (best is None or len(mount.point) >= len(best.point)):
            best = mount
    return best


def drives_in(folder: str) -> list[str]:
    """Where drives are connected at or below a folder, relative to it. `""` when the folder
    itself lies on a drive that can be taken away."""
    own = mount_of(folder)
    found = {""} if own and own.point != "/" else set()
    for mount in mounts():
        if mount.point != folder and is_in(mount.point, folder) and mount.point not in NO_DATA:
            found.add(mount.point[len(folder.rstrip("/")) + 1 :])
    return sorted(found)
