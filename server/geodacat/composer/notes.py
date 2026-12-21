"""Notes are saved in degrees. Project again for each screen view and export."""

import math

import numpy as np
from pyproj import Transformer

from geodacat.composer import draw
from geodacat.composer.frames import Frame
from geodacat.composer.model import Location, Note


def location(frame: Frame, x: float, y: float) -> Location:
    point = frame.bounds_of(frame.width * x, frame.height * y, 0, 0)[:2]
    lon, lat = Transformer.from_crs(frame.crs, "EPSG:4326", always_xy=True).transform(*point)
    if not math.isfinite(lon) or not -90 <= lat <= 90:
        raise ValueError("Choose a point inside the map.")
    return ((lon + 180) % 360 - 180, lat)


def draw_notes(sheet: draw.Sheet, frame: Frame, notes: list[Note], font: str) -> None:
    if not notes:
        return
    project = Transformer.from_crs("EPSG:4326", frame.crs, always_xy=True)
    for note in notes:
        coords = np.array([project.transform(*p) for p in (note.start, note.end)])
        points = frame.to_page(coords)
        if not np.isfinite(points).all() or np.max(np.abs(points)) > 1e6:
            continue
        start, end = points
        x, y = start
        u, v = end
        line = draw.Line(note.colour, note.width)
        radius = math.hypot(u - x, v - y)
        if note.kind == "circle":
            sheet.circles(points[:1], 2 * radius, None, line)
        elif note.kind == "box":
            sheet.frame((min(x, u), min(y, v), abs(x - u), abs(y - v)), line)
        else:
            if note.kind != "arrow":
                sheet.lines([points], line)
            if note.kind == "text":
                sheet.circles(points[1:], max(1.5, 2 * note.width), note.colour)
                sheet.label(
                    x,
                    y,
                    0,
                    note.text,
                    draw.Lettering(note.size, note.colour, font=font, halo="#ffffff"),
                )
            elif note.kind == "arrow" and radius:
                dx, dy = (end - start) / radius * min(radius, 3 + 2 * note.width)
                edge = end - [dx, dy]
                sheet.lines([np.array([start, edge])], line)
                wing = np.array([-dy, dx]) * 0.45
                sheet.areas([[np.array([edge + wing, end, edge - wing, edge + wing])]], note.colour)
