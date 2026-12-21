"""An overlay in paper millimetres. Keep numbers outside the map and thin crowded labels."""

import math
from collections.abc import Iterator
from itertools import pairwise

import numpy as np
from pyproj import Transformer

from geodacat.composer import draw, frames
from geodacat.composer.elements import Drawn
from geodacat.composer.model import Grid
from geodacat.geometry import reference

PAD = 4.0


def system(frame: frames.Frame, settings: Grid) -> str:
    if settings.units == "degrees":
        return "EPSG:4326"
    ref = reference(frame.crs)
    if (
        ref
        and ref.crs.is_projected
        and all(axis.unit_name == "metre" for axis in ref.crs.axis_info)
    ):
        return frame.crs
    return frames.automatic(frame.centre, 1, [])


def steps(low: float, high: float, mm: float, interval: float | None) -> list[float]:
    if not (math.isfinite(low) and math.isfinite(high)) or high <= low:
        return []
    # Unlike a map scale, an interval in degrees is often much smaller than one.
    span = high - low
    wanted = max(1e-8, span / 80, interval or span / max(2, mm / 27))
    magnitude = 10.0 ** math.floor(math.log10(wanted))
    size = (
        interval
        if interval and interval >= span / 80
        else magnitude * frames.nice_scale(wanted / magnitude)
    )
    a = math.ceil(low / size)
    return [i * size for i in range(a, math.floor(high / size) + 1)]


def label(value: float, vertical: bool, degrees: bool) -> str:
    if not degrees:
        return f"{value:.8f}".rstrip("0").rstrip(".") + " m"
    if vertical:
        value = (value + 180) % 360 - 180
    suffix = ("E" if value > 0 else "W") if vertical else ("N" if value > 0 else "S")
    return f"{abs(value):.8f}".rstrip("0").rstrip(".") + "°" + (suffix if value else "")


def crossing(points: draw.Array, axis: int, edge: float, length: float) -> Iterator[float]:
    for a, b in pairwise(points):
        if a[axis] == b[axis] or (a[axis] - edge) * (b[axis] - edge) > 0:
            continue
        fraction = (edge - a[axis]) / (b[axis] - a[axis])
        at = a[1 - axis] + fraction * (b[1 - axis] - a[1 - axis])
        if 0 < at < length:
            yield float(at)


def overlay(frame: frames.Frame, settings: Grid, font: str) -> Drawn:
    width, height = frame.width, frame.height
    crs = system(frame, settings)
    convert = Transformer.from_crs(frame.crs, crs, always_xy=True)
    west, south, east, north = convert.transform_bounds(*frame.bounds, densify_pts=41)
    degrees = settings.units == "degrees"
    if degrees and east < west:
        east += 360
    xs = steps(west, east, width, settings.interval)
    ys = steps(south, north, height, settings.interval)

    def paper(x: draw.Array, y: draw.Array) -> draw.Array:
        return frame.to_page(np.column_stack(convert.transform(x, y, direction="INVERSE")))

    lines: list[draw.Array] = []
    ticks: list[draw.Array] = []
    labels: list[tuple[float, float, float, str]] = []
    look = draw.Lettering(7, settings.colour, font=font)
    ruler = draw.measuring()
    if all(math.isfinite(a) for a in (west, east, south, north)):
        for vertical, values in ((True, xs), (False, ys)):
            used: list[tuple[float, float]] = []
            low, high = (south, north) if vertical else (west, east)
            extra = (high - low) * 0.001
            along = np.linspace(low - extra, high + extra, 97)
            if degrees and vertical:
                along = np.clip(along, -90, 90)
            for value in values:
                fixed = np.full_like(along, value)
                points = paper(fixed, along) if vertical else paper(along, fixed)
                # Interrupted projections can wrap from one edge of the page to the other.
                breaks = (
                    np.flatnonzero(
                        np.any(np.abs(np.diff(points, axis=0)) > [width / 2, height / 2], axis=1)
                    )
                    + 1
                )
                for path in np.split(points, breaks):
                    if len(path) < 2 or not np.isfinite(path).all():
                        continue
                    if settings.style == "lines":
                        lines.append(path)
                    for edge in (0.0, height if vertical else width):
                        length = width if vertical else height
                        for at in crossing(path, int(vertical), edge, length):
                            end = edge + (1 if edge == 0 else -1) * 1.3
                            ticks.append(
                                np.array(
                                    [[at, edge], [at, end]] if vertical else [[edge, at], [end, at]]
                                )
                            )
                            if (
                                not settings.labels
                                or (vertical and edge == 0)
                                or (not vertical and edge != 0)
                            ):
                                continue
                            text = label(value, vertical, degrees)
                            half = ruler.label_size(text, look)[0] / 2 + 1
                            if (
                                at < half
                                or at > length - half
                                or any(lo < at + half and hi > at - half for lo, hi in used)
                            ):
                                continue
                            used.append((at - half, at + half))
                            labels.append(
                                (at, height + 1.9, 0.0, text)
                                if vertical
                                else (-1.9, at, -math.pi / 2, text)
                            )
        if settings.style == "crosses" and xs and ys:
            xx, yy = np.meshgrid(xs, ys)
            for x, y in paper(xx.ravel(), yy.ravel()):
                if 0 < x < width and 0 < y < height:
                    lines.extend(
                        (np.array([[x - 1, y], [x + 1, y]]), np.array([[x, y - 1], [x, y + 1]]))
                    )

    def paint(sheet: draw.Sheet) -> None:
        sheet.pen.save()
        sheet.pen.translate(PAD, PAD)
        with sheet.inside((0, 0, width, height)):
            with sheet.layer(0.5):
                sheet.lines(lines, draw.Line(settings.colour, 0.13))
            sheet.lines(ticks, draw.Line(settings.colour, 0.22))
        for x, y, angle, text in labels:
            sheet.label(x, y, angle, text, look)
        sheet.pen.restore()

    return Drawn(width + 2 * PAD, height + 2 * PAD, paint)
