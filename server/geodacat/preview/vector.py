"""Draws a small picture of a vector layer. Runs only in a worker process."""

import math
import time
from collections.abc import Iterator
from typing import Any

import numpy as np
import shapely
from osgeo import ogr
from PIL import Image, ImageDraw

from geodacat.preview import outline
from geodacat.preview.image import NoPreview, Output, Picture, encode

MOST = 20_000  # features drawn
PATIENCE = 8.0  # seconds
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
    if srs is not None and srs.IsGeographic():
        narrow = max(0.2, math.cos(math.radians(max(-85.0, min(85.0, (south + north) / 2)))))
    canvas = Canvas((west, south, east, north), narrow, output)
    drawn, partial = 0, False
    started = time.monotonic()
    for shape in shapes(layer):
        canvas.add(shape)
        drawn += 1
        if drawn >= MOST or time.monotonic() - started > PATIENCE:
            partial = layer.GetFeatureCount() > drawn
            break
    if drawn == 0:
        raise NoPreview("The layer has no shapes.")
    used = np.asarray(canvas.image)[:, :, 3] > 0
    evenly = partial and drawn >= MOST and can_sample(layer)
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


def can_sample(layer: Any) -> bool:
    return bool(layer.TestCapability(ogr.OLCRandomRead))


def shapes(layer: Any) -> Iterator[Any]:
    """All shapes, or an even selection when there are too many."""
    count = layer.GetFeatureCount()
    if count > MOST and can_sample(layer):
        step = count / MOST
        features: Iterator[Any] = (layer.GetFeature(int(i * step) + 1) for i in range(MOST))
    else:
        layer.ResetReading()
        features = iter(layer.GetNextFeature, None)
    while True:
        try:
            feature = next(features)
        except StopIteration:
            return
        except RuntimeError:
            return  # the rest of the file is damaged; what came before is still useful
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
