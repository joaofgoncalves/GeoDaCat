"""Turns a search area into a shape on the globe."""

import shapely
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from geodacat.errors import Refused
from geodacat.geometry import GEOD, near, split_at_meridian
from geodacat.search.query import BoxArea, CircleArea, PolygonArea

STEPS = 72


class BadArea(Refused):
    """The area has no extent. The message is fit to show to the user."""


def shape_of(area: BoxArea | PolygonArea | CircleArea) -> BaseGeometry:
    if isinstance(area, BoxArea):
        east = area.east if area.east >= area.west else area.east + 360
        shape: BaseGeometry = box(area.west, area.south, east, area.north)
    elif isinstance(area, CircleArea):
        shape = circle(area.lon, area.lat, area.radius)
    else:
        shape = shapely.make_valid(Polygon(area.points))
    found = split_at_meridian(shape) if shape.area > 0 else shape
    if found.is_empty or found.area == 0:
        raise BadArea("The area is too small. Please draw a larger one.")
    return found


def circle(lon: float, lat: float, radius: float) -> BaseGeometry:
    """All points within a distance in metres, true on the globe at any latitude."""
    angles = [360 * i / STEPS for i in range(STEPS)]
    lons, lats, _ = GEOD.fwd([lon] * STEPS, [lat] * STEPS, angles, [radius] * STEPS)
    to_pole = min(GEOD.inv(lon, lat, lon, pole)[2] for pole in (-90, 90))
    if to_pole <= radius:
        # The circle runs around a pole, so it has every longitude.
        return box(-180, min(lats), 180, 90) if lat > 0 else box(-180, -90, 180, max(lats))
    return Polygon([(near(x, lon), y) for x, y in zip(lons, lats, strict=True)])
