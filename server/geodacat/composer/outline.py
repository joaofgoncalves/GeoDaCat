"""Country outlines for offline locator maps, from the bundled Natural Earth shapes."""

import gzip
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import Transformer

from geodacat.composer import draw, frames

RED = "#b52830"


@lru_cache(maxsize=1)
def land() -> Any:
    data = gzip.decompress(Path(__file__).with_name("countries.wkb.gz").read_bytes())
    return shapely.get_parts(shapely.from_wkb(data))


def locator(parent: frames.Frame, scope: str, width: float, height: float) -> frames.Frame:
    if scope == "world":
        centre, scale = frames.fit((-180, -89.99, 180, 89.99), frames.WORLD, width, height)
        return frames.Frame(frames.WORLD, centre, scale, width, height)
    centre = parent.centre
    across = parent.width * parent.scale / 1000
    if scope == "country":
        pieces = land()
        matches = pieces[shapely.contains_xy(pieces, *centre)]
        if len(matches):
            bounds = matches[0].bounds
            crs = frames.automatic(centre, 111 * (bounds[2] - bounds[0]), [])
            mid, scale = frames.fit(bounds, crs, width, height)
            return frames.Frame(crs, mid, scale, width, height)
    scale = max(across / width, parent.scale * parent.height / 1000 / height) * 4500
    crs = frames.automatic(centre, scale * width / 1e6, [])
    return frames.Frame(crs, centre, scale, width, height)


def project(frame: frames.Frame, crs: str, xy: draw.Array) -> draw.Array:
    if crs != frame.crs:
        transform = Transformer.from_crs(crs, frame.crs, always_xy=True)
        xy = np.column_stack(transform.transform(xy[:, 0], xy[:, 1]))
    return frame.to_page(xy)


@lru_cache(maxsize=4)
def paths(frame: frames.Frame) -> list[list[draw.Array]]:
    pieces = land()
    if frame.crs != frames.WORLD:
        to_world = Transformer.from_crs(frame.crs, "EPSG:4326", always_xy=True)
        w, s, e, n = to_world.transform_bounds(*frame.bounds)
        if e > w and n > s:
            pieces = shapely.clip_by_rect(pieces, w - 0.1, s - 0.1, e + 0.1, n + 0.1)
    tolerance = min(0.45, frame.scale / 1e9)
    pieces = pieces[shapely.area(pieces) > tolerance * tolerance]
    parts = shapely.get_parts(shapely.simplify(pieces, tolerance, preserve_topology=False))
    transform = Transformer.from_crs("EPSG:4326", frame.crs, always_xy=True)
    results = []
    for part in parts:
        if part.geom_type != "Polygon":
            continue
        rings = []
        for ring in [part.exterior, *part.interiors]:
            points = frame.to_page(np.column_stack(transform.transform(*ring.xy)))
            if np.isfinite(points).all():
                rings.append(points)
        if rings:
            results.append(rings)
    return results


def background(sheet: draw.Sheet, frame: frames.Frame) -> None:
    sheet.fill((0, 0, frame.width, frame.height), "#d8e9f2")
    sheet.areas(paths(frame), "#faf7ed", draw.Line("#718792", 0.16))


def extent(sheet: draw.Sheet, frame: frames.Frame, other: frames.Frame) -> None:
    west, south, east, north = other.bounds
    corners = [(west, south), (west, north), (east, north), (east, south), (west, south)]
    edge = np.vstack([np.linspace(a, b, 24) for a, b in pairwise(corners)])
    points = project(frame, other.crs, edge)
    if not np.isfinite(points).all():
        return
    if np.max(np.ptp(points, axis=0)) < 2:
        sheet.circles(points.mean(axis=0, keepdims=True), 2, RED, draw.Line("#ffffff", 0.25))
    else:
        sheet.lines([points], draw.Line(RED, 0.45, casing="#ffffff", casing_width=0.2))
