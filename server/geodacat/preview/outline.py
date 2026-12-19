"""Finds where in its extent a dataset really has data, from the picture just drawn.

The extent of a coastline covers the whole sea, and that of a satellite scene its black
corners. The drawing already shows which parts are used, so no file is read a second time.
"""

from collections.abc import Callable
from typing import Any

import numpy as np
import shapely
from numpy.typing import NDArray
from shapely.geometry.base import BaseGeometry

RASTER_CELLS = 256  # along the longer side
SHAPE_CELLS = 128
FULL = 0.97  # nearly everything is used: the extent is the better answer
MOST_POINTS = 400
MOST_PARTS = 16
LEAST_REACH = 4.0  # cells
SMALL = 0.004  # holes and specks of a raster below this share of the area are left out
OPENING = 0.08  # gaps in a network of shapes below this share of the area are filled

Mask = NDArray[np.bool_]
ToMap = Callable[[NDArray[Any]], NDArray[Any]]  # pixel corners (column, row) to coordinates


def shrink(mask: Mask, cells: int) -> tuple[Mask, float]:
    """A coarser mask in which a cell counts when anything inside it does, and the cell size."""
    size = max(1, int(np.ceil(max(mask.shape) / cells)))
    rows, columns = (int(np.ceil(n / size)) for n in mask.shape)
    padded = np.zeros((rows * size, columns * size), dtype=bool)
    padded[: mask.shape[0], : mask.shape[1]] = mask
    return padded.reshape(rows, size, columns, size).any(axis=(1, 3)), float(size)


def boxes(cells: Mask) -> BaseGeometry:
    """Neighbouring cells of a row become one box, which keeps the union small."""
    edges = np.diff(np.pad(cells.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    rows, starts = np.nonzero(edges == 1)
    _, ends = np.nonzero(edges == -1)
    return shapely.union_all(shapely.box(starts, rows, ends, rows + 1))


def fill(shape: BaseGeometry, hole: float, speck: float = 0) -> BaseGeometry:
    """Without holes and specks that are smaller than these areas."""
    parts = []
    for part in shapely.get_parts(shape):
        if part.geom_type == "Polygon" and part.area > speck:
            holes = [ring for ring in part.interiors if shapely.Polygon(ring).area > hole]
            parts.append(shapely.Polygon(part.exterior, holes))
    return shapely.union_all(parts)


def simplify(shape: BaseGeometry, tolerance: float) -> BaseGeometry:
    """With few enough points to search and draw quickly."""
    simple = shape.simplify(tolerance)
    while shapely.get_num_coordinates(simple) > MOST_POINTS and tolerance < 20:
        tolerance *= 1.5
        simple = shape.simplify(tolerance)
    return simple


def of_raster(mask: Mask, to_map: ToMap) -> BaseGeometry | None:
    """None when the raster is full, so that its exact rectangle stays."""
    if mask.mean() >= FULL:
        return None
    cells, size = shrink(mask, RASTER_CELLS)
    shape = boxes(cells)
    least = shape.area * SMALL
    # The tolerance turns the stairs along a slanting edge into a straight line.
    shape = simplify(fill(shape, least, least), 1.3)
    return None if shape.is_empty else to_coordinates(shape, size, to_map)


def of_shapes(mask: Mask, to_map: ToMap, sampled: bool) -> BaseGeometry | None:
    """Joins what belongs together, and never loses a part, because a search would miss it.

    What belongs together depends on the data: the typical distance from one group of shapes to
    the next. Weather stations all over a country become one area. An archipelago far from the
    mainland stays apart from it.
    """
    cells, size = shrink(mask, SHAPE_CELLS // 2 if sampled else SHAPE_CELLS)
    if not cells.any():
        return None
    used = boxes(cells)
    groups = shapely.get_parts(used)
    reach = LEAST_REACH
    if len(groups) >= 4:  # two or three groups say nothing about what is typical
        tree = shapely.STRtree(groups)
        _, gaps = tree.query_nearest(groups, return_distance=True, exclusive=True)
        reach = float(np.clip(4 * np.median(gaps), LEAST_REACH, 0.4 * max(cells.shape)))
    while True:
        joined = used.buffer(reach, quad_segs=4).buffer(-reach, quad_segs=4).union(used)
        if len(shapely.get_parts(joined)) <= MOST_PARTS:
            break
        reach *= 1.6
    joined = fill(joined, joined.area * OPENING)
    # Calm lines are easier to read on a map. What they cut off is added again.
    shape = simplify(joined.buffer(0.8, join_style="mitre"), 1.6)
    if not shape.covers(used):
        shape = shape.union(used.difference(shape).buffer(0.4, join_style="mitre"))
    shape = shape.intersection(shapely.box(0, 0, cells.shape[1], cells.shape[0]))
    return None if shape.is_empty else to_coordinates(shape, size, to_map)


def to_coordinates(shape: BaseGeometry, size: float, to_map: ToMap) -> BaseGeometry:
    return shapely.transform(shape, lambda points: to_map(points * size))
