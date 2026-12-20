"""Draws point clouds and 3D models without a graphics card. Runs only in a worker process.

Both become points: those of a cloud as they are, those of a model spread over its surface. Each
pixel shows the nearest one. Shade comes from the depth around it (eye-dome lighting), which
makes shapes readable without knowing which way a surface faces.

What is flat and wide, such as a survey from the air, is shown from above, so that the picture can
lie on the map. Everything else is shown from the side.
"""

import math
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from geodacat.extract import clouds, meshes
from geodacat.geometry import reference
from geodacat.preview import outline
from geodacat.preview.image import NoPreview, Output, Picture, encode
from geodacat.preview.raster import LAND, ramp

Array = NDArray[Any]
POINTS = 2_500_000  # of a cloud, at most
SAMPLES = 1.5  # on the surface of a model, for each pixel of the picture
ENTRIES = 14_000_000  # points times pixels of each; more takes too much memory
FLAT = 0.3  # height as a share of the width; more is shown from the side
TURN, TILT = math.radians(-32), math.radians(33)  # where the viewer stands
MARGIN = 0.04
LARGEST_CANVAS = 2400  # pixels; larger pictures are enlarged from this
PLAIN = (196, 200, 204)
STRENGTH = 0.9  # of the shade
CELL = 8  # pixels, to estimate how much of the picture is filled
ENOUGH = 4.5  # points for each pixel
LIGHT = np.array([-0.45, -0.35, 0.82]) / np.linalg.norm([-0.45, -0.35, 0.82])


def draw(path: Path, format_name: str, output: Output, crs: str | None) -> Picture:
    rng = np.random.default_rng(7)  # the same file always gives the same picture
    places: Array
    colours: Array | None
    whole = True
    scene = meshes.NOTHING
    if format_name == "E57":
        raise NoPreview("GeoDaCat reads the description of E57 files, but not their points.")
    if format_name == "LAS point cloud":
        header, found = clouds.points_to_draw(path, POINTS)
        keep = ~np.isin(found.classes, clouds.NOISE)
        if not keep.any():
            keep[:] = True
        places = found.places[keep]
        colours = found.colours[keep] if found.colours is not None else None
        whole = header.count <= POINTS
    else:
        is_tiles = format_name == "3D Tiles"
        scene = meshes.load_tiles(path) if is_tiles else meshes.load(path, format_name)
        side = min(output.size * output.detail, LARGEST_CANVAS)
        places, colours = spread(scene, rng, int(SAMPLES * side * side))
        if not is_tiles and len(places):
            places = places + np.array(meshes.find_origin(path).offset)
    places, colours = usable(places, colours)
    if len(places) == 0:
        raise NoPreview("Its content is packed in a way that GeoDaCat cannot draw.")
    is_model = format_name != "LAS point cloud" and bool(scene.models)
    return show(places, colours, output, crs, whole, format_name != "3D Tiles", is_model)


def usable(places: Array, colours: Array | None) -> tuple[Array, Array | None]:
    good = np.isfinite(places).all(axis=1)
    if len(places) > 1000:
        # A few points far away would shrink everything else to a dot.
        low, high = np.percentile(places[good], (0.02, 99.98), axis=0)
        pad = (high - low) * 0.15 + 1e-9
        good &= ((places >= low - pad) & (places <= high + pad)).all(axis=1)
    return places[good], None if colours is None else colours[good]


def show(
    places: Array,
    colours: Array | None,
    output: Output,
    crs: str | None,
    whole: bool,
    on_map: bool,
    smooth: bool,
) -> Picture:
    low, high = places.min(axis=0), places.max(axis=0)
    size = np.maximum(high - low, 1e-9)
    ref = reference(crs) if crs else None
    degrees = ref is not None and ref.crs.is_geographic
    narrow = 1.0
    if degrees:
        narrow = max(0.2, math.cos(math.radians(max(-85.0, min(85.0, (low[1] + high[1]) / 2)))))
    metres = 111_320.0 if degrees else 1.0
    from_above = size[2] < FLAT * metres * max(size[0], size[1]) or degrees
    middle = (low + high) / 2
    local = (places - middle) * (narrow * metres, metres, 1.0)
    if colours is None:
        heights = local[:, 2]
        bottom, top = np.percentile(heights, (1, 99))
        share = ((heights - bottom) / max(top - bottom, 1e-9)).clip(0, 1)
        colours = ramp(share, LAND).astype(np.uint8)
    canvas = Canvas(local, colours, from_above, output)
    image = canvas.image()
    if smooth:  # single points that shine through a surface
        image = image.filter(ImageFilter.MedianFilter(3))
    if not (from_above and on_map):
        return Picture(encode(image, output), partial=not whole)

    def to_map(pixels: Array) -> Array:
        ground: Array = canvas.to_ground(pixels) / (narrow * metres, metres) + middle[:2]
        return ground

    wide, tall = image.size
    edge = to_map(np.array([(0, 0), (wide, 0), (wide, tall), (0, tall)], dtype=float))
    corners = [(float(x), float(y)) for x, y in edge]
    found = outline.of_shapes(canvas.used, to_map, sampled=not whole)
    if found is not None and (found.is_empty or found.area == 0):
        found = None
    return Picture(encode(image, output, corners, crs), not whole, corners, found)


class Canvas:
    """Points seen by a viewer who is infinitely far away."""

    def __init__(self, local: Array, colours: Array, from_above: bool, output: Output) -> None:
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
        self.paint(column, row, near, colours)

    def paint(self, column: Array, row: Array, near: Array, colours: Array) -> None:
        # As large as it takes to close a surface. Points lie by chance, so each place needs a few,
        # or what is behind would shine through.
        coarse = len(np.unique((row // CELL) * self.width + column // CELL)) * CELL * CELL
        dot = int(np.clip(math.ceil(math.sqrt(ENOUGH * coarse / len(column))), 1, 7))
        while dot > 1 and len(column) * dot * dot > ENTRIES:
            dot -= 1
        order = np.argsort(near, kind="stable")  # the nearest is painted last
        around = np.arange(dot) - dot // 2
        dx, dy = (grid.ravel() for grid in np.meshgrid(around, around))
        columns = (column[order][:, None] + dx).clip(0, self.width - 1)
        rows = (row[order][:, None] + dy).clip(0, self.height - 1)
        at = (rows * self.width + columns).ravel()
        winner = np.full(self.width * self.height, -1, dtype=np.int64)
        winner[at] = np.repeat(np.arange(len(order)), dot * dot)
        shown = winner >= 0
        self.used = shown.reshape(self.height, self.width)
        depth = np.full(len(winner), np.nan)
        depth[shown] = near[order][winner[shown]]
        self.depth = depth.reshape(self.height, self.width)
        painted = np.zeros((len(winner), 3), dtype=np.float64)
        painted[shown] = colours[order][winner[shown]]
        self.colours = painted.reshape(self.height, self.width, 3)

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

    def image(self) -> Image.Image:
        shade = self.shade()[..., None]
        picture = np.zeros((self.height, self.width, 4), dtype=np.uint8)
        picture[..., :3] = (self.colours * (0.25 + 0.75 * shade)).clip(0, 255)
        picture[..., 3] = np.where(self.used, 255, 0)
        return Image.fromarray(picture, "RGBA")

    def to_ground(self, pixels: Array) -> Array:
        """From pixels of a picture from above to metres east and north of the middle."""
        x = (pixels[:, 0] - self.shift[0]) / self.scale + self.left
        y = self.top - (pixels[:, 1] - self.shift[1]) / self.scale
        return np.column_stack([x, y])


def spread(
    scene: meshes.Scene, rng: np.random.Generator, samples: int
) -> tuple[Array, Array | None]:
    """Points on the surface of a model, more where it is larger, with the colours there."""
    if not scene.models:
        if len(scene.points) > POINTS:
            some = rng.choice(len(scene.points), POINTS, replace=False)
            own = scene.point_colours
            return scene.points[some], own[some] if own is not None else None
        return scene.points, scene.point_colours
    areas = []
    for model in scene.models:
        a, b, c = (model.corners[:, i] for i in range(3))
        areas.append(np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2)
    total = sum(float(a.sum()) for a in areas)
    if total <= 0:
        raise NoPreview("The model has no surface.")
    places, colours = [], []
    for model, area in zip(scene.models, areas, strict=True):
        size = float(area.sum())
        if size <= 0:
            continue
        count = max(50, int(samples * size / total))
        # Evenly along the sum of all areas, so that no triangle is missed by chance.
        along = (np.arange(count) + rng.random(count)) * size / count
        face = np.searchsorted(np.cumsum(area), along).clip(0, len(area) - 1)
        u, v = rng.random(count), rng.random(count)
        over = u + v > 1
        u[over], v[over] = 1 - u[over], 1 - v[over]
        weight = np.column_stack([1 - u - v, u, v])
        corners = model.corners[face]
        places.append(np.einsum("ij,ijk->ik", weight, corners))
        colour = colour_of(model, scene, face, weight)
        up = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        facing = np.abs(up @ LIGHT) / np.maximum(np.linalg.norm(up, axis=1), 1e-12)
        colours.append((colour * (0.55 + 0.45 * facing[:, None])).astype(np.uint8))
    return np.concatenate(places), np.concatenate(colours)


def colour_of(model: meshes.Model, scene: meshes.Scene, face: Array, weight: Array) -> Array:
    if model.texture is not None and model.uv is not None:
        picture = scene.textures[model.texture]
        uv = np.einsum("ij,ijk->ik", weight, model.uv[face])
        uv = np.nan_to_num(uv) % 1.0
        row = ((1 - uv[:, 1]) * picture.shape[0]).astype(np.int64).clip(0, picture.shape[0] - 1)
        column = (uv[:, 0] * picture.shape[1]).astype(np.int64).clip(0, picture.shape[1] - 1)
        found: Array = picture[row, column].astype(np.float64)
        return found
    if model.colours is not None:
        return model.colours[face].astype(np.float64)
    return np.tile(np.array(PLAIN, dtype=np.float64), (len(face), 1))
