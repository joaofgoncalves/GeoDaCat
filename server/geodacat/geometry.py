"""Turns native coordinates into a place on Earth. Used by readers and server, without GDAL."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import shapely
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
