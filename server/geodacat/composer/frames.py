"""Where a map lies on the page, and which part of the world it shows."""

import math
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np
from numpy.typing import NDArray
from pyproj import Transformer

from geodacat.geometry import GEOD, measure, reference

Array = NDArray[Any]
Bounds = tuple[float, float, float, float]
NOT_HERE = "This coordinate system cannot show the centre of the map."
SMALLEST = 1e-3  # metres of ground in a metre of the system; less is a place near its end
NICE = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.5)  # times a power of ten
ROOM = 1.08  # around what a map is fitted to
UTM_WIDEST = 6.0  # degrees of longitude a map may show in a UTM zone
REGION_WIDEST = 70.0  # degrees for an equal-area projection around the centre
WORLD = "EPSG:8857"  # Equal Earth


NET = 13  # places along each side of the net in `Frame.places`
# Longitude, latitude, and how much more of the system lies under a millimetre than at the centre,
# across and down, for a map of the same scale there.
Place = tuple[float, float, float, float]


def metres_in(ref: Any, x: Array, y: Array) -> tuple[Array, Array]:
    """Metres of ground in a unit of the system at some places, across and down. NaN or tiny where
    the system ends."""
    step = 1e-4 if ref.crs.is_geographic else 10.0

    def length(right: float, up: float) -> Array:
        ends = [ref.to_wgs84.transform(x + sign * right, y + sign * up) for sign in (-1, 1)]
        flat = np.array([ends[0][0], ends[0][1], ends[1][0], ends[1][1]], dtype=np.float64)
        good = np.isfinite(flat).all(axis=0)
        long = np.asarray(GEOD.inv(*np.where(good, flat, 0))[2])
        return np.where(good & (long > 0), long / (2 * step), np.nan)

    return length(step, 0), length(0, step)


@dataclass(frozen=True)
class Frame:
    """A rectangle of paper, in millimetres, with a map whose scale is true at its centre."""

    crs: str
    centre: tuple[float, float]  # longitude and latitude, so that it survives another system
    scale: float  # 25000 for 1 : 25,000
    width: float
    height: float

    @cached_property
    def middle(self) -> tuple[float, float]:
        """The centre in the coordinate system of the map."""
        x, y = Transformer.from_crs("EPSG:4326", self.crs, always_xy=True).transform(*self.centre)
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(NOT_HERE)
        return x, y

    @cached_property
    def unit(self) -> tuple[float, float]:
        """How much of the coordinate system lies under a millimetre of paper, across and down.

        Systems that do not keep angles stretch one direction more than the other. Their scale is
        true on average of both.
        """
        ref = reference(self.crs)
        if ref is None:
            raise ValueError(f"{self.crs} is no coordinate system for a map.")
        x, y = self.middle
        across, down = (float(one[0]) for one in metres_in(ref, np.array([x]), np.array([y])))
        if not (across > SMALLEST and down > SMALLEST):
            raise ValueError(NOT_HERE)
        metres = self.scale / 1000  # under a millimetre
        if ref.crs.is_geographic:
            # Degrees are narrower than they are high. Both sides are made true.
            return metres / across, metres / down
        same = metres / math.sqrt(across * down)
        return same, same

    @cached_property
    def across(self) -> float:
        """Metres of ground under a millimetre of paper from left to right, at the centre."""
        ref = reference(self.crs)
        assert ref is not None  # or there would be no unit
        x, y = self.middle
        reach = self.unit[0] / 2
        lon, lat = ref.to_wgs84.transform([x - reach, x + reach], [y, y])
        length = float(GEOD.inv(lon[0], lat[0], lon[1], lat[1])[2])
        return length if math.isfinite(length) and length > 0 else self.scale / 1000

    def places(self) -> list[Place | None]:
        """What lies where, in a net from one map to the left and above to one to the right and
        below, row by row. With it a browser moves a finished picture exactly as the map will move.
        """
        ref = reference(self.crs)
        assert ref is not None  # or there would be no unit
        (x, y), (across, down) = self.middle, self.unit
        side = np.linspace(-1, 1, NET)
        net = np.meshgrid(x + side * self.width * across, y - side * self.height * down)
        xs, ys = (np.ravel(one) for one in net)
        lon, lat = (np.asarray(one) for one in ref.to_wgs84.transform(xs, ys))
        wide, high = metres_in(ref, xs, ys)
        here = metres_in(ref, np.array([x]), np.array([y]))
        if ref.crs.is_geographic:
            wider, higher = here[0][0] / wide, here[1][0] / high
        else:
            wider = higher = np.sqrt(here[0][0] * here[1][0] / (wide * high))
        found = np.column_stack([lon, lat, wider, higher])
        good = np.isfinite(found).all(axis=1) & (np.abs(lat) <= 90) & (np.abs(lon) <= 540)
        return [
            (round(one[0], 9), round(one[1], 9), round(one[2], 6), round(one[3], 6))
            if fine else None
            for one, fine in zip(found.tolist(), good, strict=True)
        ]  # fmt: skip

    @property
    def bounds(self) -> Bounds:
        """West, south, east and north, in the coordinate system of the map."""
        (x, y), (across, down) = self.middle, self.unit
        wide, high = self.width / 2 * across, self.height / 2 * down
        return x - wide, y - high, x + wide, y + high

    def bounds_of(self, left: float, top: float, width: float, height: float) -> Bounds:
        """West, south, east and north of a part of the frame, given in millimetres."""
        west, _, _, north = self.bounds
        across, down = self.unit
        return (west + left * across, north - (top + height) * down,
                west + (left + width) * across, north - top * down)  # fmt: skip

    def to_page(self, places: Array) -> Array:
        """From the coordinate system of the map to millimetres from the top left corner."""
        west, _, _, north = self.bounds
        across, down = self.unit
        places = np.asarray(places, dtype=np.float64)
        return np.column_stack([(places[:, 0] - west) / across, (north - places[:, 1]) / down])

    def north(self) -> float | None:
        """Where true north points, in degrees clockwise from the top of the page."""
        ground = self.ground()
        return ground.north if ground else None

    def varies(self) -> bool:
        """Whether the scale is clearly different at the edges, as in maps of large areas."""
        ground = self.ground()
        return bool(ground and ground.varies)

    def ground(self) -> Any:
        west, south, east, north = self.bounds
        corners = [(west, north), (east, north), (east, south), (west, south)]
        return measure(corners, (round(self.width * 10), round(self.height * 10)), self.crs)


def nice_scale(wanted: float) -> float:
    """The next round scale that shows at least as much: 1 : 25,000 rather than 1 : 23,817."""
    power = 10.0 ** math.floor(math.log10(max(wanted, 1.0)))
    return next((n * power for n in NICE if n * power >= wanted * (1 - 1e-9)), 10 * power)


def automatic(centre: tuple[float, float], width: float, systems: list[str]) -> str:
    """A coordinate system for a map of this centre and width in kilometres.

    The first of `systems` (those of the layers, top first) that is projected in metres and made
    for this place; else a UTM zone, an equal-area projection around the centre, or Equal Earth.
    """
    lon, lat = centre
    for code in systems:
        ref = reference(code)
        area = ref.crs.area_of_use if ref else None
        if ref is None or not ref.crs.is_projected or area is None:
            continue
        units = {axis.unit_name for axis in ref.crs.axis_info}
        if units <= {"metre"} and area.west <= lon <= area.east and area.south <= lat <= area.north:
            return code
    degrees = width / (111.32 * max(0.05, math.cos(math.radians(lat))))
    if degrees <= UTM_WIDEST and abs(lat) <= 80:
        return f"EPSG:{(32600 if lat >= 0 else 32700) + min(60, int((lon + 180) // 6) + 1)}"
    if degrees <= REGION_WIDEST:
        return f"+proj=laea +lat_0={lat:.0f} +lon_0={lon:.0f} +datum=WGS84 +units=m +no_defs"
    return WORLD


def name_of(crs: str) -> str:
    """For people: "ETRS89 / Portugal TM06", or what a projection of our own is."""
    if crs.startswith("+proj=laea"):
        parts = dict(part.split("=") for part in crs.split() if part.count("=") == 1)
        lat, lon = float(parts["+lat_0"]), float(parts["+lon_0"])
        return (f"Equal area around {abs(lat):.0f}° {'N' if lat >= 0 else 'S'}, "
                f"{abs(lon):.0f}° {'E' if lon >= 0 else 'W'}")  # fmt: skip
    ref = reference(crs)
    return ref.name if ref else crs


def middle_of(area: Bounds) -> tuple[tuple[float, float], float]:
    """The centre of an area in degrees, and its width in kilometres."""
    west, south, east, north = area
    if east < west:
        east += 360
    lat = (south + north) / 2
    width = 111.32 * max(east - west, 1e-6) * max(0.05, math.cos(math.radians(lat)))
    return (((west + east) / 2 + 180) % 360 - 180, lat), width


def fit(area: Bounds, crs: str, width: float, height: float) -> tuple[tuple[float, float], float]:
    """Centre and round scale of a map of this size that shows the whole area (in degrees)."""
    west, south, east, north = area
    if east < west:  # over the antimeridian
        east += 360
    lon = (west + east) / 2
    centre = ((lon + 180) % 360 - 180, (south + north) / 2)
    edge = np.linspace(0, 1, 21)
    lons = np.concatenate([west + (east - west) * edge, np.full(21, east),
                           west + (east - west) * edge, np.full(21, west)])  # fmt: skip
    lats = np.concatenate([np.full(21, north), south + (north - south) * edge,
                           np.full(21, south), south + (north - south) * edge])  # fmt: skip
    unit = Frame(crs, centre, 1000, width, height)  # at 1 : 1000, a millimetre is a metre
    x, y = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lons, lats)
    seen = np.isfinite(x) & np.isfinite(y)
    if not seen.any():
        return centre, nice_scale(1e8)
    places = unit.to_page(np.column_stack([x[seen], y[seen]]))
    # Centred on the middle of the area as the map shows it, not as degrees do.
    middle = (places.min(axis=0) + places.max(axis=0)) / 2
    lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(
        *unit.bounds_of(middle[0], middle[1], 0, 0)[:2]
    )
    wide, high = np.ptp(places, axis=0)
    wanted = 1000 * max(wide / width, high / height, 1e-6) * ROOM
    return (float(lon), float(lat)), nice_scale(float(wanted))
