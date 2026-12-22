"""Reads a search area from a file that a user hands over. Runs only in a worker process."""

from pathlib import Path
from typing import Any

import shapely
from osgeo import gdal
from shapely.affinity import translate
from shapely.geometry.base import BaseGeometry

from geodacat.extract.crs import read_crs
from geodacat.geometry import around, place_shape

# Only formats that cannot point to other files on this computer.
DRIVERS = ["GeoJSON", "KML", "LIBKML", "GPX", "GPKG", "FlatGeobuf", "ESRI Shapefile", "GML"]
MOST_FEATURES = 20_000
MOST_POINTS = 1500
SMALL = 0.0005  # degrees around points and lines, about 50 m


def area_in(path: Path) -> dict[str, Any]:
    """One outline around everything in the file, in WGS84.

    `exact` is false when the outline takes in more than the shapes themselves.
    """
    address = f"/vsizip/{path.as_posix()}" if path.suffix.lower() == ".zip" else str(path)
    try:
        ds = gdal.OpenEx(address, gdal.OF_VECTOR | gdal.OF_READONLY, allowed_drivers=DRIVERS)
    except RuntimeError as error:
        raise RuntimeError(
            "GeoDaCat reads search areas from GeoJSON, KML, GPX, GeoPackage, FlatGeobuf and "
            "zipped shapefiles."
        ) from error
    shapes: list[BaseGeometry] = []
    for i in range(ds.GetLayerCount()):
        layer = ds.GetLayer(i)
        crs = read_crs(layer.GetSpatialRef())
        for feature in layer:
            geometry = feature.GetGeometryRef()
            if geometry is None or geometry.IsEmpty():
                continue
            geometry.FlattenTo2D()
            shape = shapely.make_valid(shapely.from_wkb(bytes(geometry.ExportToWkb())))
            shapes.append(on_globe(shape, crs.key if crs else "EPSG:4326"))
            if len(shapes) > MOST_FEATURES:
                raise RuntimeError("This file holds too many shapes for a search area.")
    if not shapes:
        raise RuntimeError("This file holds no shapes.")
    whole = side_by_side(shapely.union_all(shapes))
    ring, exact = single_ring(whole)
    west, south, east, north = ring.bounds
    if west < -180.1 or west > 180.1 or east > 540 or south < -90.1 or north > 90.1:
        raise RuntimeError("The coordinates in this file are not degrees, and it does not say so.")
    return {"points": [list(p) for p in ring.exterior.coords][:-1], "exact": exact,
            "shapes": len(shapes)}  # fmt: skip


def side_by_side(shape: BaseGeometry) -> BaseGeometry:
    """What lies on both sides of the antimeridian, in one piece. Its longitudes go beyond 180."""
    parts = shapely.get_parts(shape)
    west, _, east, _ = around(shapely.bounds(parts))
    if west <= east:
        return shape
    return shapely.union_all(
        [translate(part, 360) if part.bounds[0] < west else part for part in parts], grid_size=1e-9
    )


def on_globe(shape: BaseGeometry, crs: str) -> BaseGeometry:
    """Areas as they are. Lines and points as the smallest area around them."""
    flat = [part for part in shapely.get_parts(shape) if part.area > 0]
    if flat:
        found = place_shape(shapely.multipolygons(flat), crs)
    else:
        hull = shape.convex_hull
        margin = max(hull.length * 0.01, 1e-9)
        found = place_shape(hull.buffer(margin, quad_segs=2), crs)
        if found is not None:
            found = shapely.union(found, found.centroid.buffer(SMALL, quad_segs=2))
    if found is None:
        raise RuntimeError("The coordinate system of this file is not known.")
    return found


def single_ring(shape: BaseGeometry) -> tuple[Any, bool]:
    parts = shapely.get_parts(shape)
    exact = len(parts) == 1 and not parts[0].interiors
    ring = shapely.Polygon(parts[0].exterior) if len(parts) == 1 else shape.convex_hull
    tolerance = 1e-6
    while len(ring.exterior.coords) > MOST_POINTS:
        ring = shapely.simplify(ring, tolerance)
        tolerance *= 2
    return ring, exact
