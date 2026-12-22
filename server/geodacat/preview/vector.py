"""Draws a small picture of a vector layer. Runs only in a worker process."""

import itertools
import math
import time
from collections.abc import Iterable, Iterator
from typing import Any

import numpy as np
import shapely
from osgeo import ogr
from PIL import Image, ImageDraw

from geodacat.geometry import around
from geodacat.preview import outline
from geodacat.preview.image import NoPreview, Output, Picture, encode

MOST = 20_000  # features drawn
PATIENCE = 8.0  # seconds
PROBES = 200
MARGIN = 0.05
FILL, LINE, POINT = (47, 102, 207, 70), (31, 78, 168, 255), (47, 102, 207, 230)
CLEAR = (0, 0, 0, 0)
POINT_SIZE = 3.5

Place = tuple[float, float]


def draw(layer: Any, output: Output, crs: str | None = None) -> Picture:
    try:
        west, east, south, north = layer.GetExtent()
    except RuntimeError as error:
        raise NoPreview("The layer has no shapes.") from error
    if not all(map(math.isfinite, (west, east, south, north))):
        raise NoPreview("The layer has no usable extent.")
    srs = layer.GetSpatialRef()
    narrow = 1.0
    in_degrees = srs is not None and srs.IsGeographic()
    if in_degrees:
        narrow = max(0.2, math.cos(math.radians(max(-85.0, min(85.0, (south + north) / 2)))))
    chosen = Choice(layer)
    turn = None  # what begins west of it is drawn 360 degrees farther east
    if in_degrees and west >= -181 and east <= 181 and east - west > 180:
        turn, west, east = side_by_side(chosen, west, east)
    canvas = Canvas((west, south, east, north), narrow, output)
    drawn, in_time = 0, True
    started = time.monotonic()
    for shape in shapes(chosen):
        canvas.add(shape if turn is None else turned(shape, turn))
        drawn += 1
        if time.monotonic() - started > PATIENCE:
            in_time = False
            break
    if drawn == 0:
        raise NoPreview("The layer has no shapes.")
    partial = chosen.step > 1 or not in_time or chosen.is_cut
    used = np.asarray(canvas.image)[:, :, 3] > 0
    evenly = partial and in_time and not chosen.is_cut
    found = outline.of_shapes(used, canvas.to_map, evenly) if evenly or not partial else None
    if found is not None:
        # Symbols are wider than the points they stand for.
        found = found.intersection(shapely.box(west, south, east, north))
    if found is not None and (found.is_empty or found.area == 0):
        found = None
    wide, high = canvas.image.size
    places = canvas.to_map(np.array([(0, 0), (wide, 0), (wide, high), (0, high)], dtype=float))
    corners = [(float(x), float(y)) for x, y in places]
    return Picture(encode(canvas.image, output, corners, crs), partial, corners, found)


def side_by_side(chosen: "Choice", west: float, east: float) -> tuple[float | None, float, float]:
    """Data on both sides of the antimeridian seems to go around the whole Earth. Says from which
    longitude to begin, so that it lies together, and where it ends."""
    started = time.monotonic()
    found = []
    for shape in shapes(chosen):
        found.append(shapely.bounds(shapely.get_parts(shape)))
        if time.monotonic() - started > PATIENCE / 2:
            return None, west, east
    if not found or not np.isfinite(bounds := np.concatenate(found)).all():
        return None, west, east
    first, _, last, _ = around(bounds)
    return (first, first, last + 360) if last < first else (None, west, east)


def turned(shape: Any, turn: float) -> Any:
    parts = shapely.get_parts(shape)
    behind = shapely.bounds(parts)[:, 0] < turn
    parts[behind] = shapely.transform(parts[behind], lambda xy: np.add(xy, (360, 0)))
    return shapely.GeometryCollection(list(parts))


class Choice:
    """The features of a layer, or an even selection when there are too many."""

    def __init__(self, layer: Any) -> None:
        self.layer = layer
        self.count = layer.GetFeatureCount()
        self.step = max(1.0, self.count / MOST)
        self.is_cut = False  # the rest of the file is damaged

    def __iter__(self) -> Iterator[Any]:
        first = self.first_number() if self.step > 1 else None
        if first is not None:
            for i in range(MOST):
                yield self.get(first + int(i * self.step))
            return
        self.layer.ResetReading()
        wanted = 0.0
        for number in itertools.count():
            try:
                feature = self.layer.GetNextFeature()
            except RuntimeError:
                self.is_cut = True  # what came before is still useful
                return
            if feature is None:
                return
            if number >= int(wanted):
                wanted += self.step
                yield feature

    def get(self, number: int) -> Any:
        try:
            return self.layer.GetFeature(number)
        except RuntimeError:
            return None

    def first_number(self) -> int | None:
        """Where the numbers begin, if they go on without gaps. Rows that were deleted, and tables
        with numbers of their own, would otherwise show only a corner of the data."""
        if not self.layer.TestCapability(ogr.OLCRandomRead):
            return None
        first = 1 if self.get(0) is None else 0
        last = first + self.count - 1
        probes = {first + self.count * i // PROBES for i in range(PROBES)}
        if self.get(last + 1) is not None or any(self.get(n) is None for n in {*probes, last}):
            return None
        return first


def shapes(features: Iterable[Any]) -> Iterator[Any]:
    for feature in features:
        shape = feature.GetGeometryRef() if feature is not None else None
        if shape is None or shape.IsEmpty():
            continue
        if shape.HasCurveGeometry():
            shape = shape.GetLinearGeometry()
        flat = shape.Clone()
        flat.FlattenTo2D()
        try:
            yield shapely.from_wkb(bytes(flat.ExportToWkb()))
        except shapely.errors.ShapelyError:
            continue


class Canvas:
    def __init__(
        self, extent: tuple[float, float, float, float], narrow: float, output: Output
    ) -> None:
        west, south, east, north = extent
        side = output.size * output.detail
        self.unit = output.detail * output.weight  # pixels of the canvas per pixel of a line
        width, height = max(0.0, east - west) * narrow, max(0.0, north - south)
        largest = max(width, height)
        if largest <= 0:  # a single point
            largest = 1.0
        room = side * (1 - 2 * MARGIN)
        self.scale = room / largest
        # A straight line of points still gets a picture with some height.
        self.width = max(round(width * self.scale + side * 2 * MARGIN), side // 4)
        self.height = max(round(height * self.scale + side * 2 * MARGIN), side // 4)
        self.left = west - ((self.width / self.scale) - width) / 2 / narrow
        self.top = north + ((self.height / self.scale) - height) / 2
        self.narrow = narrow
        self.image = Image.new("RGBA", (self.width, self.height), CLEAR)
        self.pen = ImageDraw.Draw(self.image, "RGBA")
        self.stroke = max(1, round(2 * self.unit))
        self.tolerance = 0.6 / self.scale

    def to_map(self, points: Any) -> Any:
        """From pixels of the canvas to coordinates of the file."""
        x = self.left + points[:, 0] / (self.narrow * self.scale)
        y = self.top - points[:, 1] / self.scale
        return np.column_stack([x, y])

    def at(self, points: Any) -> list[Place]:
        return [
            ((x - self.left) * self.narrow * self.scale, (self.top - y) * self.scale)
            for x, y in points
        ]

    def add(self, shape: Any) -> None:
        kind = shape.geom_type
        if kind == "GeometryCollection" or kind.startswith("Multi"):
            for part in shape.geoms:
                self.add(part)
        elif kind == "Point":
            ((x, y),) = self.at(shape.coords)
            r = POINT_SIZE * self.unit
            self.pen.ellipse((x - r, y - r, x + r, y + r), fill=POINT)
        elif kind in ("LineString", "LinearRing"):
            self.line(shape)
        elif kind == "Polygon" and not shape.is_empty:
            self.polygon(shape)

    def line(self, shape: Any) -> None:
        points = self.at(shape.simplify(self.tolerance, preserve_topology=False).coords)
        if len(points) > 1:
            self.pen.line(points, fill=LINE, width=self.stroke, joint="curve")

    def polygon(self, shape: Any) -> None:
        rings = [shape.exterior, *shape.interiors]
        places = [
            self.at(r.simplify(self.tolerance, preserve_topology=False).coords) for r in rings
        ]
        if len(places[0]) < 3:  # smaller than a pixel
            x, y = self.at(shape.exterior.coords[:1])[0]
            self.pen.rectangle((x, y, x + self.unit, y + self.unit), fill=LINE)
            return
        self.pen.polygon(places[0], fill=FILL)
        for hole in places[1:]:
            if len(hole) >= 3:
                self.pen.polygon(hole, fill=CLEAR)
        for ring in places:
            if len(ring) >= 2:
                self.pen.line([*ring, ring[0]], fill=LINE, width=max(1, round(self.unit)))
