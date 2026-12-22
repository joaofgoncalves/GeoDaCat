"""Reads OBJ files and the list of materials beside them. Runs only in a worker process."""

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from geodacat.extract.blocks import Block, Ints, Lines, Mask, Unusual, blocks_of
from geodacat.extract.solids import Array, Model, Scene, Survey, bounds_of
from geodacat.paths import extended

LARGEST_LIBRARY = 5_000_000  # bytes of a list of materials
TEXTURE = 2048  # pixels of the longer side; more is not seen in a preview


@dataclass(frozen=True)
class Material:
    colour: tuple[int, int, int] | None = None
    picture: Path | None = None


# ---------- corners of faces ----------


def corners_on(lines: Lines, numbers: Ints) -> tuple[Ints, Ints, Mask]:
    """For each face: how many corners it has, how many numbers belong to each, and whether the
    second of them is a place in the picture. `7`, `7/2`, `7//4` and `7/2/4` are all possible."""
    slashes = lines.per_line(np.flatnonzero(lines.text == ord("/")))
    each = np.select(
        [slashes == 0, numbers == 2 * slashes, numbers == slashes, 2 * numbers == 3 * slashes],
        [1, 2, 2, 3],
        0,
    )
    double = (lines.text[:-1] == ord("/")) & (lines.text[1:] == ord("/"))
    if 2 * int(double.sum()) != int(numbers[(each == 2) & (numbers == slashes)].sum()):
        raise Unusual("The corners of a face are written in an unknown way.")
    if (each == 0).any() or (numbers % np.maximum(each, 1)).any():
        raise Unusual("The corners of a face are written in an unknown way.")
    has_uv = (each == 3) | ((each == 2) & (numbers == 2 * slashes))
    return numbers // each, each, has_uv


@dataclass
class Reading:
    """What has been found so far."""

    path: Path
    only_look: bool
    places: list[Array] = field(default_factory=list)
    colours: list[Array] = field(default_factory=list)
    uv: list[Array] = field(default_factory=list)
    corners: list[Array] = field(default_factory=list)
    uv_corners: list[Array] = field(default_factory=list)
    uses: list[tuple[int, str]] = field(default_factory=list)  # from this triangle on
    library: str = ""
    vertices: int = 0
    uvs: int = 0
    faces: int = 0

    def take(self, data: bytes) -> None:
        if re.search(rb"\\\r?\n", data):
            raise Unusual("A line goes on in the next one.")
        block = Block.of(data)
        first, second = block.first, block.second
        is_place = (first == ord("v")) & block.is_apart
        is_uv = (first == ord("v")) & (second == ord("t"))
        is_face = (first == ord("f")) & block.is_apart
        if not self.library:
            for at in np.flatnonzero((first == ord("m")) & (second == ord("t"))):
                key, _, name = block.line(int(at)).partition(" ")
                if key == "mtllib":
                    self.library = name
                    break
        names = []
        for at in np.flatnonzero((first == ord("u")) & (second == ord("s"))):
            key, _, name = block.line(int(at)).partition(" ")
            if key == "usemtl":
                names.append((int(at), name.strip()))
        self.take_faces(block, is_face, is_place, is_uv, names)
        self.take_places(block, is_place)
        self.take_uv(block, is_uv)

    def take_places(self, block: Block, wanted: Mask) -> None:
        count = int(wanted.sum())
        if count == 0:
            return
        values, width = Lines.of(block, wanted).floats()
        if width.min() != width.max() or width[0] not in (3, 4, 6):
            raise Unusual("The places have different numbers of values.")
        table = values.reshape(count, -1)
        self.places.append(table[:, :3].copy() if table.shape[1] > 3 else table)
        if table.shape[1] == 6 and not self.only_look:
            self.colours.append(table[:, 3:].astype(np.float32))
        self.vertices += count

    def take_uv(self, block: Block, wanted: Mask) -> None:
        count = int(wanted.sum())
        if count and not self.only_look:
            values, width = Lines.of(block, wanted).floats()
            if width.min() != width.max() or width[0] not in (2, 3):
                raise Unusual("The places in the picture have different numbers of values.")
            self.uv.append(values.reshape(count, -1)[:, :2].astype(np.float32))
        self.uvs += count

    def take_faces(
        self, block: Block, wanted: Mask, is_place: Mask, is_uv: Mask, names: list[tuple[int, str]]
    ) -> None:
        """Cuts faces with more than three corners into triangles around the first one."""
        (at,) = np.nonzero(wanted)
        made = np.zeros(0, dtype=np.int64)
        if len(at):
            lines = Lines.of(block, wanted)
            if self.only_look:
                values, numbers = None, lines.per_line(lines.words()[0])
            else:
                values, numbers = lines.integers()
            count, each, has_uv = corners_on(lines, numbers)
            made = np.maximum(count - 2, 0)
        for line, name in names:
            before = int(made[: np.searchsorted(at, line)].sum())
            self.uses.append((self.faces + before, name))
        if len(at) == 0:
            return
        self.faces += int(made.sum())
        if values is None:
            return
        begin = np.concatenate([[0], np.cumsum(numbers)[:-1]])
        if (count == 3).all():
            step = np.zeros(len(at), dtype=np.int64)
            row = np.arange(len(at))
        else:
            row = np.repeat(np.arange(len(at)), made)
            step = np.arange(len(row)) - np.repeat(np.cumsum(made) - made, made)
        size, head = each[row], begin[row]
        corner = np.column_stack([head, head + (step + 1) * size, head + (step + 2) * size])
        known = (self.vertices + np.cumsum(is_place)[at])[row][:, None]
        self.corners.append(counted(values[corner], known))
        if has_uv.any():
            uv_known = (self.uvs + np.cumsum(is_uv)[at])[row][:, None]
            found = counted(values[np.minimum(corner + 1, len(values) - 1)], uv_known)
            found[~has_uv[row]] = -1
        else:
            found = np.full(corner.shape, -1, dtype=np.int32)
        self.uv_corners.append(found)


def counted(numbers: Array, known: Array) -> NDArray[np.int32]:
    """From 1 for the first to 0 for it. Numbers below zero count back from what is there."""
    return np.where(numbers < 0, known + numbers, numbers - 1).astype(np.int32)


def read_all(path: Path, only_look: bool) -> Reading:
    found = Reading(path, only_look)
    for data in blocks_of(path):
        found.take(data)
    return found


# ---------- materials ----------


def beside(folder: Path, name: str) -> Path | None:
    """A file that a model names. Only on the same disk: a name can also lead to a stranger's
    server, and Windows would sign in there. Paths of another computer are tried without folders."""
    name = name.strip().strip('"').replace("\\", "/")
    options = [name, name.split(" ")[-1]]  # settings can stand before the name
    for option in options:
        if option.startswith("/") or ":" in option:
            option = option.rsplit("/", 1)[-1]
        if option and ":" not in option:
            file = folder / option
            try:
                if Path(extended(file)).is_file():
                    return file
            except (OSError, ValueError):
                continue
    return None


def materials_of(path: Path, library: str) -> dict[str, Material]:
    file = beside(path.parent, library) if library else None
    if file is None or Path(extended(file)).stat().st_size > LARGEST_LIBRARY:
        return {}
    found: dict[str, Material] = {}
    name = None
    text = Path(extended(file)).read_text(encoding="utf-8-sig", errors="replace")
    for line in text.splitlines():
        key, _, rest = line.strip().replace("\t", " ").partition(" ")
        rest = rest.strip()
        if key.lower() == "newmtl":
            name = rest
            found[name] = Material()
        elif name is not None and key.lower() == "kd":
            try:
                red, green, blue = (float(part) for part in rest.split()[:3])
            except ValueError:
                continue
            colour = tuple(round(255 * min(1.0, max(0.0, part))) for part in (red, green, blue))
            found[name] = Material((colour[0], colour[1], colour[2]), found[name].picture)
        elif name is not None and key.lower() == "map_kd":
            found[name] = Material(found[name].colour, beside(file.parent, rest))
    return found


def picture_of(file: Path) -> Array | None:
    """A picture that is missing or damaged must not hide the shape."""
    try:
        with Image.open(extended(file)) as image:
            image.thumbnail((TEXTURE, TEXTURE))
            return np.asarray(image.convert("RGB"))
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


# ---------- together ----------


def survey(path: Path) -> Survey:
    """Raises Unusual when another reader should try."""
    found = read_all(path, only_look=True)
    known = materials_of(path, found.library)
    used = {name for _, name in found.uses}
    return Survey(
        bounds=bounds_of(found.places),
        vertices=found.vertices,
        faces=found.faces,
        parts=max(1, len(used)) if found.vertices else 0,
        textures=sum(1 for name in used if name in known and known[name].picture),
    )


def scene(path: Path) -> Scene:
    """Raises Unusual when another reader should try."""
    found = read_all(path, only_look=False)
    places = np.concatenate(found.places) if found.places else np.zeros((0, 3))
    colours = None
    if found.colours and sum(map(len, found.colours)) == len(places):
        table = np.concatenate(found.colours)
        colours = (table * (255 if table.max(initial=0) <= 1 else 1)).clip(0, 255).astype(np.uint8)
    if not found.corners:
        return Scene([], places, colours, [], found.vertices, 0, 1 if len(places) else 0)
    corners = np.concatenate(found.corners)
    uv_corners = np.concatenate(found.uv_corners)
    # The last row stands for corners without a place in the picture.
    uv = np.concatenate([*found.uv, np.zeros((1, 2), dtype=np.float32)])
    uv_corners[(uv_corners < 0) | (uv_corners >= len(uv) - 1)] = len(uv) - 1
    known = materials_of(path, found.library)
    numbers: dict[str, int] = {}
    starts = [0, *(at for at, _ in found.uses)]
    order = [numbers.setdefault(name, len(numbers)) for name in ["", *(n for _, n in found.uses)]]
    owner = np.repeat(order, np.diff([*starts, len(corners)]))
    good = ((corners >= 0) & (corners < len(places))).all(axis=1)
    models: list[Model] = []
    textures: list[Array] = []
    for name, number in numbers.items():
        mine = good & (owner == number) if len(numbers) > 1 else good
        if not mine.any():
            continue
        triangles = corners if mine.all() else corners[mine]
        material = known.get(name, Material())
        picture = picture_of(material.picture) if material.picture and found.uv else None
        if picture is not None:
            textures.append(picture)
            own = uv_corners if mine.all() else uv_corners[mine]
            models.append(Model(places, triangles, None, uv, own, len(textures) - 1))
            continue
        paint: Array | None = None
        if colours is not None:
            paint = colours[triangles].mean(axis=1).astype(np.uint8)
        elif material.colour:
            paint = np.broadcast_to(np.array(material.colour, np.uint8), (len(triangles), 3))
        models.append(Model(places, triangles, paint))
    return Scene(models, places[:0], None, textures, found.vertices, len(corners), len(models))
