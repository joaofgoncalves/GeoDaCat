"""Lists the files under a folder. Opens none of them."""

import os
import stat
from collections.abc import Callable, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import partial
from pathlib import Path

from geodacat.catalog.database import LOCK
from geodacat.mounts import NO_DATA
from geodacat.paths import extended

# Set by OneDrive and others on files whose content is not on this computer:
# RECALL_ON_DATA_ACCESS, RECALL_ON_OPEN and OFFLINE.
CLOUD_ONLY = 0x00400000 | 0x00040000 | 0x00001000

# Never hold the user's own data, but can hold very many files.
SKIPPED_FOLDERS = frozenset(
    {
        "$recycle.bin", "system volume information", "#recycle", "#snapshot", "@eadir",
        ".git", ".svn", "node_modules", "__pycache__", ".venv", ".pixi", ".cache",
        "lost+found", ".snapshot", ".snapshots", ".zfs",
    }
)  # fmt: skip
SKIPPED_PREFIXES = ("._", "~$", ".Trash-")  # leftovers of macOS and Office, bins of Linux


@dataclass(frozen=True, slots=True)
class File:
    name: str
    size: int
    modified_ns: int
    cloud_only: bool = False


@dataclass(slots=True)
class Folder:
    path: str  # relative to the source, with forward slashes; '' is the source itself
    files: list[File] = field(default_factory=list)
    folders: list[str] = field(default_factory=list)
    links: int = 0  # to other places, which are not followed
    # Everything in the folders below, with the path from here as the name. For folders that are
    # one dataset as a whole.
    below: Callable[[], list[File]] = field(default=list)


@dataclass(frozen=True)
class Rules:
    """Which files count. Patterns such as `*.tif` or `old/*`, without regard to case."""

    include: Sequence[str] = ()
    exclude: Sequence[str] = ()
    max_depth: int | None = None

    def wants_folder(self, path: str) -> bool:
        name = path.rsplit("/", 1)[-1].lower()
        return name not in SKIPPED_FOLDERS and not matches(path, self.exclude)

    def wants_file(self, path: str) -> bool:
        if matches(path, self.exclude):
            return False
        return not self.include or matches(path, self.include)

    def allows(self, path: str) -> bool:
        """Whether a listing of the source would come across this file."""
        parts = path.split("/")
        folders = ["/".join(parts[:i]) for i in range(1, len(parts))]
        if self.max_depth is not None and len(folders) > self.max_depth:
            return False
        return all(map(self.wants_folder, folders)) and self.wants_file(path)


def matches(path: str, patterns: Sequence[str]) -> bool:
    path = path.lower()
    name = path.rsplit("/", 1)[-1]
    return any(fnmatchcase(name, p) or fnmatchcase(path, p) for p in map(str.lower, patterns))


def walk(root: str, rules: Rules, problems: list[tuple[str, str]]) -> Iterator[Folder]:
    """Yields each folder before its subfolders, so the caller may empty `folder.folders`.

    Folders that cannot be listed are added to `problems` with the reason.
    """
    base = extended(root)
    waiting = [("", 0)]
    while waiting:
        path, depth = waiting.pop()
        folder = Folder(path)
        place = f"{base.rstrip(os.sep)}{os.sep}{path.replace('/', os.sep)}" if path else base
        if path and place in NO_DATA:
            continue
        try:
            with os.scandir(place) as entries:
                for entry in entries:
                    add(folder, entry, problems)
        except OSError as error:
            problems.append((path, error.strerror or str(error)))
            continue
        if is_ours(folder):
            continue
        folder.below = partial(everything, place, folder.folders.copy())
        yield folder
        if rules.max_depth is None or depth < rules.max_depth:
            for name in reversed(folder.folders):
                child = join(path, name)
                if rules.wants_folder(child):
                    waiting.append((child, depth + 1))


def is_ours(folder: Folder) -> bool:
    """Whether a catalogue of GeoDaCat lies here (ADR 24). Its databases are no data of the user,
    and reading them would get in the way of the program that works with them."""
    return {"catalogue.sqlite", LOCK} <= {file.name for file in folder.files}


def everything(place: str, folders: list[str]) -> list[File]:
    found = []
    waiting = list(folders)
    while waiting:
        path = waiting.pop()
        inner = Folder(path)
        with (
            suppress(OSError),
            os.scandir(f"{place.rstrip(os.sep)}{os.sep}{path.replace('/', os.sep)}") as entries,
        ):
            for entry in entries:
                add(inner, entry, [])
        found += [replace(file, name=join(path, file.name)) for file in inner.files]
        waiting += [join(path, name) for name in inner.folders]
    return found


def join(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


def add(folder: Folder, entry: os.DirEntry[str], problems: list[tuple[str, str]]) -> None:
    name = entry.name
    if name.startswith(SKIPPED_PREFIXES):
        return
    try:
        name.encode()
    except UnicodeEncodeError:
        shown = name.encode(errors="replace").decode()
        problems.append((join(folder.path, shown), "The name contains invalid characters."))
        return
    try:
        if entry.is_symlink() or entry.is_junction():
            folder.links += 1
            return  # leads to another place, possibly back to a folder above
        if entry.is_dir(follow_symlinks=False):
            folder.folders.append(name)
            return
        info = entry.stat(follow_symlinks=False)  # Windows already sent this with the listing
        if not stat.S_ISREG(info.st_mode):
            return  # a pipe or a device, which would keep a reader waiting for ever
    except OSError as error:
        problems.append((join(folder.path, name), error.strerror or str(error)))
        return
    attributes = getattr(info, "st_file_attributes", 0)
    folder.files.append(File(name, info.st_size, info.st_mtime_ns, bool(attributes & CLOUD_ONLY)))


def is_cloud_only(path: str | Path) -> bool:
    """Whether opening the file would download it. The system may have freed its space since the
    last listing."""
    try:
        info = Path(extended(path)).stat()
    except OSError:
        return False
    return bool(getattr(info, "st_file_attributes", 0) & CLOUD_ONLY)
