"""Decides which files belong together. Looks at names only and opens nothing."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass

from geodacat.crawl.listing import File, Folder, Rules, join
from geodacat.formats import BY_SUFFIX
from geodacat.scenes import (
    ABOUT,
    ARCHIVES,
    band_file,
    is_colour,
    is_product_folder,
)
from geodacat.scenes import FORMAT as SCENE

# Found beside `name.tif` as `name.tfw` ...
SAME_STEM = (
    ".prj", ".aux.xml", ".aux", ".ovr", ".rrd", ".xml", ".iso.xml", ".qmd", ".qml", ".sld", ".rpb",
    ".wld", ".tfw", ".tifw", ".tfwx", ".jgw", ".jpgw", ".jpegw", ".pgw", ".pngw", ".bpw", ".bmpw",
    ".gfw", ".gifw", ".j2w", ".jp2w", ".blw", ".bqw",
)  # fmt: skip
# ... and as `name.tif.aux.xml`. A `-wal` file holds the newest changes to an SQLite file.
WHOLE_NAME = (".aux.xml", ".ovr", ".msk", ".xml", ".vat.dbf", ".vat.cpg", ".hdr", "-wal")
OWN_PARTS = {
    ".shp": (
        ".shx", ".dbf", ".cpg", ".cst", ".sbn", ".sbx", ".qix", ".fbn", ".fbx", ".ain", ".aih",
        ".atx", ".ixs", ".mxs", ".shp.xml", ".qpj",
    ),
    ".tab": (".dat", ".map", ".id", ".ind"),
    ".mif": (".mid",),
    ".img": (".ige", ".hdr"),
    ".bil": (".hdr", ".clr", ".stx"),
    ".bip": (".hdr", ".clr", ".stx"),
    ".bsq": (".hdr", ".clr", ".stx"),
    ".flt": (".hdr",),
    ".obj": (".mtl",),
    ".gltf": (".bin",),
}  # fmt: skip
PICTURES = (".jpg", ".jpeg", ".png", ".bmp", ".gif")
HEADER_DATA = ("", ".dat", ".raw", ".bin")  # what `name.hdr` may describe, besides known formats


@dataclass(frozen=True, slots=True)
class Asset:
    path: str  # relative to the source; a folder for geodatabases and Esri grids
    folder: str  # the folder it is shown in
    name: str
    format: str
    members: tuple[str, ...]
    size: int
    modified_ns: int
    signature: str
    cloud_only: bool


class Names:
    """The files of a folder by their names, without regard to case. On Linux `a.dbf` may lie
    beside `A.dbf`. Then the one that is written more like the main file belongs to it."""

    def __init__(self, files: Iterable[File]) -> None:
        self.files: dict[str, list[File]] = {}
        for file in files:
            self.files.setdefault(file.name.lower(), []).append(file)

    def __contains__(self, name: str) -> bool:
        return name in self.files

    def beside(self, main: str, name: str) -> File:
        found = self.files[name]
        return max(found, key=lambda f: sum(map(str.__eq__, f.name, main)))


def group(folder: Folder, rules: Rules) -> list[Asset]:
    """The assets in one folder. Empties `folder.folders` when the folder itself is an asset."""
    whole = whole_folder_format(folder)
    if whole:
        folder.folders.clear()
        parent, _, name = folder.path.rpartition("/")
        files = [f for f in folder.files if not f.name.lower().endswith(".lock")]
        if whole == SCENE:
            files += folder.below()
        if not files or not rules.wants_file(folder.path):
            return []
        return [make(folder.path, parent, name, whole, files)]

    found = scenes_in(folder, rules)
    in_scenes = {name for asset in found for name in asset.members}
    names = Names(folder.files)
    for file in folder.files:
        if file.name in in_scenes:
            continue
        path = join(folder.path, file.name)
        format_name = file_format(file.name, names)
        if format_name and rules.wants_file(path):
            parts = [file, *companions(file.name, names)]
            found.append(make(path, folder.path, file.name, format_name, parts))
    return found


def scenes_in(folder: Folder, rules: Rules) -> list[Asset]:
    """Band files of one scene that lie side by side, such as `LC08_..._B4.TIF`."""
    bands: dict[str, list[File]] = {}
    about: dict[str, list[File]] = {}
    for file in folder.files:
        if one := band_file(file.name):
            if rules.wants_file(join(folder.path, file.name)):
                bands.setdefault(one.scene.upper(), []).append(file)
        elif match := ABOUT.fullmatch(file.name):
            about.setdefault(match["scene"].upper(), []).append(file)
    names = Names(folder.files)
    found = []
    for scene, files in bands.items():
        if len(files) < 2:
            continue
        # Its path stands for the scene, so a real band is better than a mask.
        first = min(files, key=lambda f: (not is_colour(f.name), f.name.lower()))
        beside = [c for f in files for c in companions(f.name, names)]
        parts = {f.name: f for f in (*files, *beside, *about.get(scene, ()))}
        path = join(folder.path, first.name)
        found.append(make(path, folder.path, first.name, SCENE, parts.values()))
    return found


def whole_folder_format(folder: Folder) -> str | None:
    if not folder.path:
        return None
    if folder.path.lower().endswith(".gdb"):
        return "File geodatabase"
    names = {f.name.lower() for f in folder.files}
    if "hdr.adf" in names:
        return "Esri grid"
    if "tileset.json" in names:
        return "3D Tiles"
    if is_product_folder(folder.path, names):
        return SCENE
    return None


def split(name: str) -> tuple[str, str]:
    stem, dot, suffix = name.rpartition(".")
    return (stem, dot + suffix) if stem else (name, "")


def file_format(main: str, names: Names) -> str | None:
    name = main.lower()
    if ARCHIVES.fullmatch(name):
        return SCENE
    stem, suffix = split(name)
    # `town.city.json` is more than a `.json`.
    fmt = BY_SUFFIX.get(split(stem)[1] + suffix) or BY_SUFFIX.get(suffix)
    has_header = f"{stem}.hdr" in names or f"{name}.hdr" in names
    if fmt is None:
        # ENVI data files can have any ending or none. Their header gives them away.
        return "Raw raster" if suffix in HEADER_DATA and has_header else None
    if fmt.name == "Raw raster" and not has_header:
        return None
    if suffix in PICTURES and not companions(main, names):
        return None  # a photo, not a map
    return fmt.name


def companions(main: str, names: Names) -> list[File]:
    name = main.lower()
    stem, suffix = split(name)
    wanted = [stem + part for part in (*OWN_PARTS.get(suffix, ()), *SAME_STEM)]
    wanted += [name + part for part in WHOLE_NAME]
    return [names.beside(main, n) for n in dict.fromkeys(wanted) if n in names and n != name]


def make(path: str, folder: str, name: str, format_name: str, files: Iterable[File]) -> Asset:
    parts = sorted(files, key=lambda f: f.name.lower())
    text = "\n".join(f"{f.name.lower()}|{f.size}|{f.modified_ns}" for f in parts)
    return Asset(
        path=path,
        folder=folder,
        name=name,
        format=format_name,
        members=tuple(f.name for f in parts),
        size=sum(f.size for f in parts),
        modified_ns=max(f.modified_ns for f in parts),
        signature=hashlib.blake2b(text.encode(), digest_size=16).hexdigest(),
        cloud_only=any(f.cloud_only for f in parts),
    )
