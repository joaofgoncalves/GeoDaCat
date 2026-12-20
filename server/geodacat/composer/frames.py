"""Where a map lies on the page, and which part of the world it shows."""

import math
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np
from numpy.typing import NDArray
from pyproj import Transformer

from geodacat.geometry import GEOD, reference

Array = NDArray[Any]
Bounds = tuple[float, float, float, float]
NOT_HERE = "This coordinate system cannot show the centre of the map."
SMALLEST = 1e-3  # metres of ground in a metre of the system; less is a place near its end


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
        step = 1e-4 if ref.crs.is_geographic else 10.0
        xs, ys = [x - step, x + step, x, x], [y, y, y - step, y + step]
        lon, lat = ref.to_wgs84.transform(xs, ys)
        across = GEOD.inv(lon[0], lat[0], lon[1], lat[1])[2] / (2 * step)  # metres in a unit
        down = GEOD.inv(lon[2], lat[2], lon[3], lat[3])[2] / (2 * step)
        if not (across > SMALLEST and down > SMALLEST):
            raise ValueError(NOT_HERE)
        metres = self.scale / 1000  # under a millimetre
        if ref.crs.is_geographic:
            # Degrees are narrower than they are high. Both sides are made true.
            return metres / across, metres / down
        same = metres / math.sqrt(across * down)
        return same, same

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
