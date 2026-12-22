"""Draws prepared layers on a sheet, in the millimetres of their frame."""

import math
from bisect import bisect_left
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from geodacat.composer import draw, rasters
from geodacat.composer.model import (
    AreaLook,
    Category,
    Classification,
    LineLook,
    PointLook,
    RasterStyle,
    VectorStyle,
)

Array = NDArray[Any]


@dataclass(frozen=True)
class Kind:
    """Shapes of one kind, as `prepare.arrays` writes them."""

    xy: Array
    starts: Array
    shapes: Array
    fids: Array
    values: list[str]
    labels: list[str]

    def __len__(self) -> int:
        return len(self.shapes) - 1

    def subset(self, ids: frozenset[int], keep: bool) -> "Kind":
        chosen = np.array([i for i, fid in enumerate(self.fids) if (fid in ids) == keep], dtype=int)
        counts = np.diff(self.shapes)[chosen]
        parts = [p for i in chosen for p in range(self.shapes[i], self.shapes[i + 1])]
        lengths = np.diff(self.starts)[parts]
        chunks = [self.xy[self.starts[p] : self.starts[p + 1]] for p in parts]
        return Kind(
            np.concatenate(chunks) if parts else self.xy[:0],
            np.r_[0, np.cumsum(lengths)],
            np.r_[0, np.cumsum(counts)],
            self.fids[chosen],
            [self.values[i] for i in chosen] if self.values else [],
            [self.labels[i] for i in chosen] if self.labels else [],
        )

    def each(self) -> Iterator[list[Array]]:
        """The pieces of every shape: rings of an area, parts of a line, or places."""
        pieces = np.split(self.xy, self.starts[1:-1])
        for first, last in zip(self.shapes[:-1], self.shapes[1:], strict=True):
            yield pieces[first:last]


def strings(data: Any, name: str) -> list[str]:
    blob = data[name].tobytes()
    offsets = data[f"{name}_offsets"]
    return [blob[a:b].decode("utf8") for a, b in pairwise(offsets)]


@dataclass(frozen=True)
class Shapes:
    points: Kind
    lines: Kind
    areas: Kind

    def subset(self, ids: frozenset[int], keep: bool = True) -> "Shapes":
        return Shapes(*(k.subset(ids, keep) for k in (self.points, self.lines, self.areas)))

    @classmethod
    @lru_cache(maxsize=32)  # the files never change: their names come from what they hold
    def load(cls, file: Path) -> "Shapes":
        with np.load(file) as data:
            kinds = [
                Kind(
                    data[f"{name}_xy"],
                    data[f"{name}_starts"],
                    data[f"{name}_shapes"],
                    data[f"{name}_fids"],
                    strings(data, name + "_values"),
                    strings(data, name + "_labels"),
                )
                for name in ("point", "line", "area")
            ]
        return cls(*kinds)

    def __len__(self) -> int:
        return len(self.points) + len(self.lines) + len(self.areas)


def line_of(look: LineLook) -> draw.Line:
    return draw.Line(look.colour, look.width, look.dash, look.casing, look.casing_width)


YES_OR_NO = {"True": 1.0, "False": 0.0}


def class_of(by: Classification, value: str) -> Category | None:
    if by.method == "categories":
        return next((s for s in by.classes if s.value == value), by.other)
    try:
        number = YES_OR_NO[value] if value in YES_OR_NO else float(value)
    except ValueError:
        return by.other
    if not math.isfinite(number):
        return by.other
    return by.classes[min(bisect_left(by.edges, number), len(by.edges) - 1)]


def symbol(style: VectorStyle, colour: str, category: Category | None = None) -> VectorStyle:
    if category and category.look:
        style = style.model_copy(update={k: v for k, v in category.look if v is not None})
    return style.model_copy(
        update={
            "area": style.area.model_copy(update={"fill": colour}),
            "point": style.point.model_copy(update={"fill": colour}),
            "line": style.line.model_copy(update={"colour": colour}),
        }
    )


def vector(sheet: draw.Sheet, shapes: Shapes, style: VectorStyle) -> None:
    by = style.by
    if not by:
        plain(sheet, shapes, style)
        return
    for name, kind in (("area", shapes.areas), ("line", shapes.lines), ("point", shapes.points)):
        groups: dict[int, list[list[Array]]] = {}
        entries: dict[int, Category] = {}
        for value, parts in zip(kind.values, kind.each(), strict=True):
            entry = class_of(by, value)
            if entry and entry.visible:
                groups.setdefault(id(entry), []).append(parts)
                entries[id(entry)] = entry
        for key, pieces in groups.items():
            current = symbol(style, entries[key].colour, entries[key])
            if name == "area":
                areas(sheet, pieces, current.area)
            elif name == "line":
                sheet.lines((p for group in pieces for p in group), line_of(current.line))
            else:
                marks(sheet, np.vstack([p for group in pieces for p in group]), current.point)


def areas(sheet: draw.Sheet, parts: Iterable[Sequence[Array]], look: AreaLook) -> None:
    sheet.areas(
        parts,
        look.fill,
        line_of(look.outline) if look.outline else None,
        look.pattern,
        look.pattern_colour,
    )


def marks(sheet: draw.Sheet, xy: Array, look: PointLook) -> None:
    sheet.marks(
        xy, look.shape, look.size, look.fill, line_of(look.outline) if look.outline else None
    )


def plain(sheet: draw.Sheet, shapes: Shapes, style: VectorStyle) -> None:
    """Areas below lines below points, as on every map."""
    area = style.area
    areas(sheet, shapes.areas.each(), area)
    lines = (part for parts in shapes.lines.each() for part in parts)
    sheet.lines(lines, line_of(style.line))
    marks(sheet, shapes.points.xy, style.point)


def outlines(sheet: draw.Sheet, shapes: Shapes, look: AreaLook) -> None:
    areas(sheet, shapes.areas.each(), look)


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
