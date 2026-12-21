"""Draws prepared layers on a sheet, in the millimetres of their frame."""

from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from geodacat.composer import draw, rasters
from geodacat.composer.model import AreaLook, LineLook, PointLook, RasterStyle, VectorStyle

Array = NDArray[Any]


@dataclass(frozen=True)
class Kind:
    """Shapes of one kind, as `prepare.arrays` writes them."""

    xy: Array
    starts: Array
    shapes: Array
    fids: Array

    def __len__(self) -> int:
        return len(self.shapes) - 1

    def each(self) -> Iterator[list[Array]]:
        """The pieces of every shape: rings of an area, parts of a line, or places."""
        pieces = np.split(self.xy, self.starts[1:-1])
        for first, last in zip(self.shapes[:-1], self.shapes[1:], strict=True):
            yield pieces[first:last]


@dataclass(frozen=True)
class Shapes:
    points: Kind
    lines: Kind
    areas: Kind

    @classmethod
    @lru_cache(maxsize=32)  # the files never change: their names come from what they hold
    def load(cls, file: Path) -> "Shapes":
        with np.load(file) as data:
            kinds = [Kind(*(data[f"{name}_{part}"] for part in ("xy", "starts", "shapes", "fids")))
                     for name in ("point", "line", "area")]  # fmt: skip
        return cls(*kinds)

    def __len__(self) -> int:
        return len(self.points) + len(self.lines) + len(self.areas)


def line_of(look: LineLook) -> draw.Line:
    return draw.Line(look.colour, look.width, look.dash, look.casing, look.casing_width)


def vector(sheet: draw.Sheet, shapes: Shapes, style: VectorStyle) -> None:
    """Areas below lines below points, as on every map."""
    area = style.area
    sheet.areas(shapes.areas.each(), area.fill, line_of(area.outline) if area.outline else None)
    lines = (part for parts in shapes.lines.each() for part in parts)
    sheet.lines(lines, line_of(style.line))
    points(sheet, shapes.points, style.point)


def points(sheet: draw.Sheet, shapes: Kind, look: PointLook) -> None:
    outline = line_of(look.outline) if look.outline else None
    sheet.circles(shapes.xy, look.size, look.fill, outline)


def outlines(sheet: draw.Sheet, shapes: Shapes, look: AreaLook) -> None:
    """Footprints: areas only."""
    outline = line_of(look.outline) if look.outline else None
    sheet.areas(shapes.areas.each(), look.fill, outline)


def raster(
    sheet: draw.Sheet,
    file: Path,
    box: tuple[float, float, float, float],
    style: RasterStyle | None = None,
    scale: float = 1,
) -> None:
    pixels = np.load(file, mmap_mode="r")
    if style is not None and pixels.dtype == np.float32:
        _, rows, columns = pixels.shape
        metres = scale / 1000 * box[2] / (columns - 2)
        pixels = np.vstack(
            [
                rasters.rgba(style, pixels[:, i : min(i + 514, rows)], metres)[1:-1, 1:-1]
                for i in range(0, rows - 2, 512)
            ]
        )
    sheet.picture(np.ascontiguousarray(pixels), box)
