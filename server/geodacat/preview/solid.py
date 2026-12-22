"""Draws points and 3D models without a graphics card. Runs only in a worker process.

A model becomes points spread over its surface; `cloud.py` brings the points of clouds. Each
pixel shows the nearest one. Shade comes from the depth around it (eye-dome lighting), which
makes shapes readable without knowing which way a surface faces.

What is flat and wide, such as a survey from the air, is shown from above, so that the picture can
lie on the map. Everything else is shown from the side.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter
from shapely.geometry.base import BaseGeometry

from geodacat.extract import meshes
from geodacat.extract.solids import Model, Scene
from geodacat.geometry import reference
from geodacat.preview import outline
from geodacat.preview.image import NoPreview, Output, Picture, encode
from geodacat.preview.raster import LAND, ramp

Array = NDArray[Any]
Stops = tuple[tuple[float, tuple[int, int, int]], ...]
POINTS = 2_500_000  # of a model that is only points, at most
EDGE = 0.1  # of the size of a triangle that counts even when it is seen from its edge
SAMPLES = 1.0  # on the surface of a model, for each pixel of the picture
ENTRIES = 14_000_000  # points times pixels of each; more takes too much memory
FLAT = 0.3  # height as a share of the width; more is shown from the side
DEGREE = 111_320.0  # metres along a meridian
TURN, TILT = math.radians(-32), math.radians(33)  # where the viewer stands
MARGIN = 0.04
PIECE = 2_000_000  # triangles looked at in one go
LARGEST_CANVAS = 2400  # pixels; larger pictures are enlarged from this
PLAIN = (196, 200, 204)
STRENGTH = 0.9  # of the shade
CELL = 8  # pixels, to estimate how much of the picture is filled
ENOUGH = 4.5  # points for each pixel
LONELY = 8.0  # pixels from one point to the next; no surface can be seen
LIGHT = np.array([-0.45, -0.35, 0.82]) / np.linalg.norm([-0.45, -0.35, 0.82])


def draw(path: Path, format_name: str, output: Output, crs: str | None) -> Picture:
    rng = np.random.default_rng(7)  # the same file always gives the same picture
    is_tiles = format_name == "3D Tiles"
    scene = meshes.load_tiles(path) if is_tiles else meshes.load(path, format_name)
    side = min(output.size * output.detail, LARGEST_CANVAS)
    places, colours = spread(scene, rng, int(SAMPLES * side * side), crs)
    if not is_tiles and len(places):
        places = places + np.array(meshes.find_origin(path).offset)
    places, colours = usable(places, colours)
    if len(places) == 0:
        raise NoPreview("Its content is packed in a way that GeoDaCat cannot draw.")
    return show(places, colours, output, crs, not is_tiles, bool(scene.models))


def usable(places: Array, colours: Array | None) -> tuple[Array, Array | None]:
    good = within(places)
    return places[good], None if colours is None else colours[good]


def within(places: Array) -> Array:
    """Which points belong to the thing. A few far away would shrink everything else to a dot."""
    good: Array = np.isfinite(places).all(axis=1)
    if len(places) > 1000 and good.any():
        some = places[good][:: max(1, len(places) // 500_000)]
        low, high = np.percentile(some, (0.02, 99.98), axis=0)
        pad = (high - low) * 0.15 + 1e-9
        good &= ((places >= low - pad) & (places <= high + pad)).all(axis=1)
    return good


@dataclass(frozen=True)
class Room:
    """Turns coordinates of a file into metres around their middle, and back."""

    middle: Array
    unit: tuple[float, float, float]  # metres for one unit of each axis
    degrees: bool

    @classmethod
    def of(cls, places: Array, crs: str | None) -> "Room":
        low, high = places.min(axis=0), places.max(axis=0)
        ref = reference(crs) if crs else None
        degrees = ref is not None and ref.crs.is_geographic
        middle = (low + high) / 2
        if not degrees:
            return cls(middle, (1.0, 1.0, 1.0), False)
        narrow = max(0.2, math.cos(math.radians(max(-85.0, min(85.0, middle[1])))))
        return cls(middle, (narrow * DEGREE, DEGREE, 1.0), True)

    def inside(self, places: Array) -> Array:
        moved: Array = (places - self.middle) * self.unit
        return moved

    def outside(self, ground: Array) -> Array:
        moved: Array = ground / self.unit[:2] + self.middle[:2]
        return moved


def on_the_map(
    canvas: "Canvas", room: Room, size: tuple[int, int], sampled: bool
) -> tuple[list[tuple[float, float]], BaseGeometry | None]:
    """The corners of a picture from above, and the outline of what is in it."""

    def to_map(pixels: Array) -> Array:
        return room.outside(canvas.to_ground(pixels))

    wide, tall = size
    edge = to_map(np.array([(0, 0), (wide, 0), (wide, tall), (0, tall)], dtype=float))
    found = outline.of_shapes(canvas.used, to_map, sampled=sampled)
    if found is not None and (found.is_empty or found.area == 0):
        found = None
    return [(float(x), float(y)) for x, y in edge], found


def show(
    places: Array,
    colours: Array | None,
    output: Output,
    crs: str | None,
    on_map: bool,
    smooth: bool,
) -> Picture:
    room = Room.of(places, crs)
    local = room.inside(places)
    size = np.maximum(np.ptp(local, axis=0), 1e-9)
    from_above = is_wide(size, room.degrees)
    if colours is None:
        colours = by_height(local[:, 2], height_range(local[:, 2]))
    canvas = Canvas(local, from_above, output)
    image = canvas.image(canvas.pick(colours.__getitem__))
    if smooth:  # single points that shine through a surface
        image = image.filter(ImageFilter.MedianFilter(3))
    if not (from_above and on_map):
        return Picture(encode(image, output))
    corners, found = on_the_map(canvas, room, image.size, sampled=False)
    return Picture(encode(image, output, corners, crs), False, corners, found)


def height_range(heights: Array) -> tuple[float, float]:
    """Where the colours begin and end. Single high and low points do not count."""
    some = heights[:: max(1, len(heights) // 500_000)]
    bottom, top = np.percentile(some, (1, 99))
    return float(bottom), float(top)


def by_height(heights: Array, between: tuple[float, float], stops: Stops = LAND) -> Array:
    bottom, top = between
    share = ((heights - bottom) / max(top - bottom, 1e-9)).clip(0, 1)
    return ramp(share, stops).astype(np.uint8).reshape(-1, 3)


class Canvas:
    """Points seen by a viewer who is infinitely far away."""

    def __init__(self, local: Array, from_above: bool, output: Output) -> None:
        if from_above:
            right, up, near = local[:, 0], local[:, 1], local[:, 2]
        else:
            x = local[:, 0] * math.cos(TURN) - local[:, 1] * math.sin(TURN)
            y = local[:, 0] * math.sin(TURN) + local[:, 1] * math.cos(TURN)
            right = x
            up = y * math.sin(TILT) + local[:, 2] * math.cos(TILT)
            near = local[:, 2] * math.sin(TILT) - y * math.cos(TILT)
        side = min(output.size * output.detail, LARGEST_CANVAS)
        self.left, self.top = float(right.min()), float(up.max())
        width, height = float(np.ptp(right)), float(np.ptp(up))
        room = side * (1 - 2 * MARGIN)
        self.scale = room / max(width, height, 1e-9)
        self.pad = side * MARGIN
        self.width = max(round(width * self.scale + 2 * self.pad), side // 5)
        self.height = max(round(height * self.scale + 2 * self.pad), side // 5)
        self.shift = (
            (self.width - width * self.scale) / 2, (self.height - height * self.scale) / 2
        )  # fmt: skip
        column = ((right - self.left) * self.scale + self.shift[0]).astype(np.int64)
        row = ((self.top - up) * self.scale + self.shift[1]).astype(np.int64)
        self.paint(column, row, near)

    def paint(self, column: Array, row: Array, near: Array) -> None:
        # As large as it takes to close a surface. Points lie by chance, so each place needs a few,
        # or what is behind would shine through.
        coarse = len(np.unique((row // CELL) * self.width + column // CELL)) * CELL * CELL
        self.apart = math.sqrt(coarse / len(column))  # pixels from one point to the next
        dot = int(np.clip(math.ceil(math.sqrt(ENOUGH) * self.apart), 1, 7))
        if self.apart > LONELY:  # nothing to close; each point has to be seen by itself
            dot = min(13, round(self.apart / 2.5))
        while dot > 1 and len(column) * dot * dot > ENTRIES:
            dot -= 1
        order = np.argsort(near, kind="stable")  # the nearest is painted last
        around = np.arange(dot) - dot // 2
        dx, dy = (grid.ravel() for grid in np.meshgrid(around, around))
        if dot > 4:  # round
            inside = np.hypot(dx - around.mean(), dy - around.mean()) <= dot / 2
            dx, dy = dx[inside], dy[inside]
        column, row = column[order].astype(np.int32), row[order].astype(np.int32)
        place = np.arange(len(order), dtype=np.int32)
        # One pass for each pixel of a dot, because all at once would take ten times the memory.
        best = np.full(self.width * self.height, -1, dtype=np.int32)
        for right, down in zip(dx, dy, strict=True):
            at = (row + down).clip(0, self.height - 1) * self.width
            at += (column + right).clip(0, self.width - 1)
            layer = np.full(len(best), -1, dtype=np.int32)
            layer[at] = place
            np.maximum(best, layer, out=best)
        winner = np.where(best >= 0, order[best], -1)
        self.dot = dot
        self.winner = winner.reshape(self.height, self.width)  # -1: nothing there
        self.used = self.winner >= 0
        self.poured = np.zeros_like(self.used)  # closed afterwards
        self.depth = np.full(self.used.shape, np.nan)
        self.depth[self.used] = near[self.winner[self.used]]

    def pick(self, colours: Callable[[Array], Array]) -> Array:
        """The colours of the points that are seen, which are fewer than all. `colours` gets
        their numbers."""
        found = np.zeros((*self.used.shape, 3), dtype=np.float32)
        seen = self.winner >= 0
        found[seen] = colours(self.winner[seen])
        return pour(found, seen, self.poured)

    def close(self, reach: float) -> None:
        """Fills gaps up to about this many pixels from what is around them. Larger ones stay,
        because they say something: water, shadow, or nobody was there."""
        if reach < 1:
            return
        self.poured = closed(self.used, reach) & ~self.used
        self.depth = pour(self.depth[..., None], self.used, self.poured)[..., 0]
        self.used = self.used | self.poured
        self.depth[~self.used] = np.nan

    @cached_property
    def shade(self) -> Array:
        """Darker where something near stands in front of what is around it."""
        total = np.zeros_like(self.depth)
        reach = max(1, round(max(self.width, self.height) / 500))
        known = np.isfinite(self.depth)
        depth = np.where(known, self.depth, -np.inf)
        steps = 0
        for far in (reach, 3 * reach):
            for dx, dy in ((far, 0), (-far, 0), (0, far), (0, -far)):
                other = np.roll(depth, (dy, dx), axis=(0, 1))
                with np.errstate(invalid="ignore"):  # both can be empty
                    rise = np.where(np.isfinite(other), other - depth, 0.0) * self.scale / far
                total += np.clip(np.nan_to_num(rise, nan=0.0, posinf=0.0, neginf=0.0), 0, 4)
                steps += 1
        shaded: Array = np.exp(-STRENGTH * total / steps)
        return shaded

    def image(self, colours: Array, light: Array | None = None) -> Image.Image:
        shade = self.shade
        shade = 0.25 + 0.75 * shade if light is None else (0.45 + 0.55 * shade) * light
        picture = np.zeros((self.height, self.width, 4), dtype=np.uint8)
        picture[..., :3] = (colours * shade[..., None]).clip(0, 255)
        picture[..., 3] = np.where(self.used, 255, 0)
        return Image.fromarray(picture, "RGBA")

    def to_ground(self, pixels: Array) -> Array:
        """From pixels of a picture from above to metres east and north of the middle."""
        x = (pixels[:, 0] - self.shift[0]) / self.scale + self.left
        y = self.top - (pixels[:, 1] - self.shift[1]) / self.scale
        return np.column_stack([x, y])


def closed(used: Array, reach: float) -> Array:
    """The same area with gaps up to `reach` pixels closed. Its outer edge stays where it is."""
    step = max(1, int(reach // 4))
    rows, columns = (math.ceil(n / step) for n in used.shape)
    room = np.zeros((rows * step, columns * step), dtype=bool)
    room[: used.shape[0], : used.shape[1]] = used
    small = room.reshape(rows, step, columns, step).any(axis=(1, 3))
    size = 2 * max(1, math.ceil(reach / step / 2)) + 1
    wide = Image.fromarray(np.pad(small, size).astype(np.uint8) * 255, "L")
    wide = wide.filter(ImageFilter.MaxFilter(size)).filter(ImageFilter.MinFilter(size))
    small = np.asarray(wide)[size:-size, size:-size] > 0
    whole = small.repeat(step, axis=0).repeat(step, axis=1)
    return np.asarray(whole[: used.shape[0], : used.shape[1]])


def pour(values: Array, known: Array, wanted: Array) -> Array:
    """Values for the wanted places from the known ones around them: near ones where there are
    some, else from ever wider surroundings."""
    if not wanted.any():
        return values
    weight = known.astype(np.float32)[..., None]
    value = np.where(known[..., None], values, 0).astype(np.float32)
    levels = [(value, weight)]
    while max(value.shape[:2]) > 1:
        rows, columns = ((n + 1) // 2 for n in value.shape[:2])
        padding = ((0, rows * 2 - value.shape[0]), (0, columns * 2 - value.shape[1]), (0, 0))
        value, weight = (
            np.pad(part, padding).reshape(rows, 2, columns, 2, -1).sum(axis=(1, 3))
            for part in (value, weight)
        )
        most = np.maximum(weight, 1)
        value, weight = (value / most).astype(np.float32), (weight / most).astype(np.float32)
        levels.append((value, weight))
    found: Array = value / np.maximum(weight, 1e-6)
    for value, weight in reversed(levels[:-1]):
        above = found.repeat(2, axis=0).repeat(2, axis=1)[: value.shape[0], : value.shape[1]]
        if min(value.shape[:2]) > 2:  # rounded, or the squares of the wider levels would show
            around = np.pad(above, ((1, 1), (1, 1), (0, 0)), mode="edge")
            above = (around[:-2, 1:-1] + around[2:, 1:-1] + around[1:-1, :-2]
                     + around[1:-1, 2:]) / 4  # fmt: skip
        found = value + (1 - weight) * above
    return np.where(wanted[..., None], found, values)


def is_wide(size: Array, degrees: bool) -> bool:
    """What is flat, or lies on a map, is seen from above."""
    return bool(degrees or size[2] < FLAT * max(size[0], size[1]))


def view_of(scene: Scene, crs: str | None) -> Array:
    """From where the model will be seen, if no single point far away changes that."""
    bounds = scene.bounds
    ref = reference(crs) if crs else None
    if bounds is None or is_wide(bounds[1] - bounds[0], bool(ref and ref.crs.is_geographic)):
        return np.array([0.0, 0.0, 1.0])
    flat = math.cos(TILT)
    return np.array([-math.sin(TURN) * flat, -math.cos(TURN) * flat, math.sin(TILT)])


def spread(
    scene: Scene, rng: np.random.Generator, samples: int, crs: str | None = None
) -> tuple[Array, Array | None]:
    """Points on the surface of a model, more where it looks larger, with the colours there."""
    if not scene.models:
        if len(scene.points) > POINTS:
            some = rng.choice(len(scene.points), POINTS, replace=False)
            own = scene.point_colours
            return scene.points[some], own[some] if own is not None else None
        return scene.points, scene.point_colours
    across = [facing_of(model, view_of(scene, crs)) for model in scene.models]
    total = sum(float(size.sum()) for _, size in across)
    if total <= 0:
        raise NoPreview("The model has no surface.")
    places, colours = [], []
    for model, (light, area) in zip(scene.models, across, strict=True):
        along = np.cumsum(area, dtype=np.float64)
        size = float(along[-1]) if len(along) else 0.0
        if size <= 0:
            continue
        count = max(50, int(samples * size / total))
        # Evenly along the sum of all areas, so that no triangle is missed by chance.
        at = (np.arange(count) + rng.random(count)) * size / count
        face = np.searchsorted(along, at).clip(0, len(area) - 1)
        u, v = rng.random(count, np.float32), rng.random(count, np.float32)
        over = u + v > 1
        u[over], v[over] = 1 - u[over], 1 - v[over]
        weight = (1 - u - v, u, v)
        numbers = model.triangles[face]
        places.append(mixed(model.places, numbers, weight))
        colour = colour_of(model, scene, face, weight) * (0.55 + 0.45 * light[face])[:, None]
        colours.append(colour.astype(np.uint8))
    return np.concatenate(places), np.concatenate(colours)


def facing_of(model: Model, view: Array) -> tuple[Array, Array]:
    """How much light falls on each triangle, and how large it looks. In pieces, to spare memory."""
    lights, sizes = [], []
    for begin in range(0, len(model.triangles), PIECE):
        a, b, c = (model.places[corner] for corner in model.triangles[begin : begin + PIECE].T)
        b, c = (b - a).astype(np.float32), (c - a).astype(np.float32)
        x = b[:, 1] * c[:, 2] - b[:, 2] * c[:, 1]
        y = b[:, 2] * c[:, 0] - b[:, 0] * c[:, 2]
        z = b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0]
        size = np.sqrt(x * x + y * y + z * z)
        size = np.where(np.isfinite(size), size, 0)
        light = np.abs(x * LIGHT[0] + y * LIGHT[1] + z * LIGHT[2]) / np.maximum(size, 1e-30)
        lights.append(np.nan_to_num(light).astype(np.float32))
        looks = np.abs(x * view[0] + y * view[1] + z * view[2])
        # Something of a wall seen from its edge, or a thin model could vanish.
        sizes.append(np.where(np.isfinite(looks), looks, 0) + EDGE * size)
    if not sizes:
        return np.zeros(0, np.float32), np.zeros(0, np.float32)
    return np.concatenate(lights), np.concatenate(sizes)


def mixed(values: Array, numbers: Array, weight: tuple[Array, Array, Array]) -> Array:
    """Between the three corners of a triangle, nearer to those with more weight."""
    found: Array = values[numbers[:, 0]] * weight[0][:, None]
    found += values[numbers[:, 1]] * weight[1][:, None]
    found += values[numbers[:, 2]] * weight[2][:, None]
    return found


def colour_of(model: Model, scene: Scene, face: Array, weight: tuple[Array, Array, Array]) -> Array:
    if model.texture is not None and model.uv is not None:
        picture = scene.textures[model.texture]
        numbers = model.triangles if model.uv_triangles is None else model.uv_triangles
        uv = mixed(model.uv, numbers[face], weight)
        uv = np.nan_to_num(uv) % 1.0
        row = ((1 - uv[:, 1]) * picture.shape[0]).astype(np.int32).clip(0, picture.shape[0] - 1)
        column = (uv[:, 0] * picture.shape[1]).astype(np.int32).clip(0, picture.shape[1] - 1)
        found: Array = picture[row, column].astype(np.float32)
        return found
    if model.colours is not None:
        return model.colours[face].astype(np.float32)
    return np.broadcast_to(np.array(PLAIN, dtype=np.float32), (len(face), 3))
