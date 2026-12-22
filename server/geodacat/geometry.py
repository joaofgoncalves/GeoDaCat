"""Turns native coordinates into a place on Earth. Used by readers and server, without GDAL."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import numpy as np
import shapely
from numpy.typing import ArrayLike
from pyproj import CRS, Geod, Transformer
from pyproj.exceptions import CRSError
from shapely.affinity import translate
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.base import BaseGeometry

Status = Literal["placed", "doubtful", "no-crs", "implausible", "empty", "none"]
Point = tuple[float, float]

WORLD = box(-180, -90, 180, 90)
GEOD = Geod(ellps="WGS84")
STEPS = 100  # points along the outline; straight edges become curves on the globe
SMALLEST = 1e-6  # degrees, about 10 cm: gives single points an area that can be found
TOLERANCE = 5.0  # degrees outside a CRS's official area before a place looks wrong


@dataclass(frozen=True)
class Reference:
    """A coordinate system that can be placed on Earth."""

    name: str
    crs: CRS
    to_wgs84: Transformer


@dataclass(frozen=True)
class Place:
    status: Status
    shape: BaseGeometry | None = None


@lru_cache(maxsize=256)
def reference(text: str) -> Reference | None:
    """From a code such as EPSG:3763 or from WKT.

    None when it describes no position on Earth, such as a local building grid.
    """
    try:
        crs = CRS.from_user_input(text)
    except CRSError:
        return None
    if crs.is_compound:
        crs = crs.sub_crs_list[0]
    if not (crs.is_geographic or crs.is_projected):
        return None
    name = crs.name
    if name.lower() in ("unnamed", "unknown", "undefined", ""):
        operation = crs.coordinate_operation
        name = f"Unnamed {operation.method_name if operation else 'geographic'}"
    return Reference(
        name=name,
        crs=crs,
        to_wgs84=Transformer.from_crs(crs, "EPSG:4326", always_xy=True),
    )


def near(value: float, target: float) -> float:
    """Adds or removes full turns until `value` is within half a turn of `target`."""
    return value - 360 * round((value - target) / 360)


def to_globe(points: Sequence[Point], ref: Reference) -> list[Point]:
    xs, ys = zip(*points, strict=True)
    lons, lats = ref.to_wgs84.transform(xs, ys)
    return list(zip(lons, lats, strict=True))


def from_globe(points: Sequence[Point], crs: str) -> list[Point]:
    """The way back, for places that were brought to the globe before."""
    ref = reference(crs)
    if ref is None:
        return []
    lons, lats = zip(*points, strict=True)
    xs, ys = ref.to_wgs84.transform(lons, lats, direction="INVERSE")
    found = list(zip(xs, ys, strict=True))
    return found if len(finite(found)) == len(found) else []


def split_at_meridian(shape: BaseGeometry) -> BaseGeometry:
    """Brings a shape that runs past 180 degrees back as parts on both sides."""
    west, _, east, _ = shape.bounds
    if east - west >= 360 - 1e-9:
        return box(-180, shape.bounds[1], 180, shape.bounds[3])
    turns = [translate(shape, xoff=turn).intersection(WORLD) for turn in (-360, 0, 360)]
    return shapely.union_all([part for part in turns if part.area > 0])


def outline(points: list[Point], geographic: bool, corners: Sequence[Point]) -> BaseGeometry:
    """Polygon on the globe from an outline in order, unbroken at the 180th meridian."""
    ring = [points[0]]
    if geographic:
        # Keep the file's own choice of 0..360 or -180..180.
        ring = [(near(lon, x), lat) for (lon, lat), (x, _) in zip(points, corners, strict=True)]
    else:
        for lon, lat in points[1:]:
            ring.append((near(lon, ring[-1][0]), lat))
        if abs(ring[-1][0] - ring[0][0]) > 180:  # went once around: a pole is inside
            lats = [lat for _, lat in ring]
            north = sum(lats) > 0
            return box(-180, min(lats) if north else -90, 180, 90 if north else max(lats))
    shape: BaseGeometry = Polygon(ring)
    if not shape.is_valid or shape.area == 0:
        west, south, east, north_edge = LineString(ring).bounds
        pad = SMALLEST / 2
        shape = box(west - pad, south - pad, east + pad, north_edge + pad)
    return split_at_meridian(shape)


def finite(points: Sequence[Point]) -> list[Point]:
    return [p for p in points if math.isfinite(p[0]) and math.isfinite(p[1])]


def is_expected(shape: BaseGeometry, crs: CRS) -> bool:
    """False when data lies far from where its coordinate system is meant to be used."""
    area = crs.area_of_use
    if area is None:
        return True
    pad = TOLERANCE
    east = area.east if area.east >= area.west else area.east + 360
    if east - area.west + 2 * pad >= 360:
        return True
    usual = box(area.west - pad, area.south - pad, east + pad, area.north + pad)
    return bool(split_at_meridian(usual).intersects(shape))


def place(corners: Sequence[Point], crs: str | None) -> Place:
    """Places an outline given by its corners in native coordinates."""
    if not corners or len(finite(corners)) < len(corners):
        return Place("empty")
    ref = reference(crs) if crs else None
    if ref is None:
        return Place("no-crs")
    ring = LineString([*corners, corners[0]])
    native = list(corners) * 2
    if ring.length > 0:
        native = [(x, y) for x, y in shapely.segmentize(ring, ring.length / STEPS).coords]
    if ref.crs.is_geographic:
        # A global raster may reach half a pixel past the poles.
        if any(abs(x) > 540 or abs(y) > 91 for x, y in corners):
            return Place("implausible")
        native = [(x, max(-90.0, min(90.0, y))) for x, y in native]
    globe = to_globe(native, ref)
    if len(finite(globe)) == len(globe):
        shape = outline(globe, ref.crs.is_geographic, native)
    else:
        # Corners of some world projections lie outside the Earth. Look at the inside.
        west, south, east, north = ring.bounds
        inside = [
            (west + (east - west) * i / 20, south + (north - south) * j / 20)
            for i in range(21)
            for j in range(21)
        ]
        seen = finite(to_globe(inside, ref))
        if len(seen) < 3:
            return Place("implausible")
        lons, lats = zip(*seen, strict=True)
        shape = box(min(lons), min(lats), max(lons), max(lats))
    if shape.is_empty:
        return Place("implausible")
    return Place("placed" if is_expected(shape, ref.crs) else "doubtful", shape)


def place_shape(shape: BaseGeometry, crs: str) -> BaseGeometry | None:
    """Brings polygons from native coordinates to the globe. None when that fails anywhere."""
    ref = reference(crs)
    if ref is None:
        return None

    def ring(points: Sequence[Point]) -> BaseGeometry | None:
        line = LineString(points)
        dense = [(x, y) for x, y in shapely.segmentize(line, line.length / STEPS).coords]
        if ref.crs.is_geographic:
            dense = [(x, max(-90.0, min(90.0, y))) for x, y in dense]
        globe = to_globe(dense, ref)
        if len(finite(globe)) < len(globe):
            return None
        return outline(globe, ref.crs.is_geographic, dense)

    parts = []
    for polygon in shapely.get_parts(shape):
        outside = ring(polygon.exterior.coords)
        if outside is None:
            return None
        for hole in polygon.interiors:
            inside = ring(hole.coords)
            if inside is not None:
                outside = outside.difference(inside)
        parts.append(outside)
    found = shapely.union_all(parts)
    return None if found.is_empty else found


def picture_corners(corners: Sequence[Point], crs: str) -> list[Point] | None:
    """Where the corners of a preview lie, if it can be laid on a web map without visible error."""
    ref = reference(crs)
    if ref is None or len(corners) != 4:
        return None
    middle = (sum(x for x, _ in corners) / 4, sum(y for _, y in corners) / 4)
    globe = to_globe([*corners, middle], ref)
    if len(finite(globe)) < 5 or any(abs(lat) > 80 for _, lat in globe):
        return None
    *found, centre = [(near(lon, globe[0][0]), lat) for lon, lat in globe]
    if max(lon for lon, _ in found) - min(lon for lon, _ in found) > 60:
        return None

    def mercator(point: Point) -> Point:
        lon, lat = point
        return lon, math.degrees(math.asinh(math.tan(math.radians(lat))))

    flat = [mercator(point) for point in found]
    x, y = mercator(centre)
    off = math.hypot(sum(p[0] for p in flat) / 4 - x, sum(p[1] for p in flat) / 4 - y)
    size = math.dist(flat[0], flat[2])
    return found if size > 0 and off / size < 0.01 else None


def ground_size(point: Point, right: Point, below: Point, crs: str | None) -> float | None:
    """Typical pixel size in metres, from a pixel's corner and the two corners next to it."""
    ref = reference(crs) if crs else None
    if ref is None:
        return None
    globe = to_globe([point, right, below], ref)
    if len(finite(globe)) < 3:
        return None
    (lon, lat), *others = globe
    sides = [GEOD.inv(lon, lat, x, y)[2] for x, y in others]
    size = math.sqrt(sides[0] * sides[1])
    return size if math.isfinite(size) and size > 0 else None


@dataclass(frozen=True)
class Ground:
    """What a picture of a map shows at its centre."""

    metres: float  # on the ground, for one pixel to the right
    north: float | None  # direction of true north, degrees clockwise from the top of the picture
    varies: bool  # the scale is clearly different elsewhere in the picture


def measure(corners: Sequence[Point], size: tuple[int, int], crs: str | None) -> Ground | None:
    """Scale and north of a picture with these corners, clockwise from the top left.

    Measured on the globe, because maps stretch distances, and turn away from true north.
    """
    ref = reference(crs) if crs else None
    if ref is None or len(corners) != 4 or min(size) < 1:
        return None
    width, height = size
    step = 0.005  # of the width or height, to both sides

    def at(u: float, v: float) -> Point:
        weights = ((1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v)
        return (
            sum(w * x for w, (x, _) in zip(weights, corners, strict=True)),
            sum(w * y for w, (_, y) in zip(weights, corners, strict=True)),
        )

    def metres_along(u: float, v: float, du: float, dv: float) -> tuple[float, float] | None:
        """East and north, in metres, of a short way through the picture."""
        ends = to_globe([at(u - du, v - dv), at(u + du, v + dv)], ref)
        if len(finite(ends)) < 2:
            return None
        azimuth, _, distance = GEOD.inv(*ends[0], *ends[1])
        turn = math.radians(azimuth)
        return distance * math.sin(turn), distance * math.cos(turn)

    right, down = metres_along(0.5, 0.5, step, 0), metres_along(0.5, 0.5, 0, step)
    if right is None or math.hypot(*right) == 0:
        return None
    metres = math.hypot(*right) / (2 * step * width)
    places = ((0.5, 0.05), (0.5, 0.95), (0.05, 0.5), (0.95, 0.5))
    others = [metres_along(u, v, step, 0) for u, v in places]
    scales = [math.hypot(*way) / (2 * step * width) / metres if way else 0 for way in others]
    varies = min(scales) < 0.9 or max(scales) > 1.1

    north = None
    if down is not None:
        # Which way through the picture leads north and neither east nor west?
        a, b = right[0] / width, down[0] / height
        c, d = right[1] / width, down[1] / height
        turned = a * d - b * c
        if turned:
            x, y = -b / turned, a / turned  # the y of a picture grows downwards
            north = math.degrees(math.atan2(x, -y))
    return Ground(metres, north, varies)


def around(boxes: ArrayLike) -> tuple[float, float, float, float]:
    """West, south, east and north of boxes in degrees. West is greater than east when they lie
    on both sides of the antimeridian and are closer together that way."""
    west, south, east, north = np.asarray(boxes, dtype=np.float64).T
    order = np.argsort(west)
    reached = np.maximum.accumulate(east[order])
    gaps = west[order][1:] - reached[:-1]  # between one group of boxes and the next
    if len(gaps):
        widest = int(np.argmax(gaps))
        if gaps[widest] > west.min() + 360 - east.max():
            return (float(west[order][widest + 1]), float(south.min()),
                    float(reached[widest]), float(north.max()))  # fmt: skip
    return float(west.min()), float(south.min()), float(east.max()), float(north.max())
