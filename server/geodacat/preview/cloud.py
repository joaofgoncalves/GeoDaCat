"""Draws point clouds in several looks. Runs only in a worker process.

Seen from above when the points form a landscape, however steep, and from the side when they form
something that stands: a building, a tree, a room. The other view is one of the looks. A room is
shown without its ceiling, or there would be nothing to see but a box.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Timer
from typing import Any

import numpy as np
from numpy.typing import NDArray

from geodacat.extract import clouds, points
from geodacat.paths import extended
from geodacat.preview import solid
from geodacat.preview.image import SIZE, NoPreview, Output, Picture, encode
from geodacat.preview.raster import LAND, VALUES, hillshade

Array = NDArray[Any]
FEWEST, MOST = 3_000_000, 8_000_000  # points that are drawn
FOR_A_PIXEL = 3.0  # points; so many show the top of what is there
SECONDS, LONGER = 12.0, 40.0  # for reading an ordinary and a large picture
KEPT = 60.0  # seconds
CELLS = 48  # small areas along the longer side
# Height as a share of the width: always from above, perhaps, and never.
LOW, MIDDLE, TALL = 0.12, 0.25, 1.2
WALLS = 0.25  # typical height within a small area as a share of the whole; more has walls
STANDS = 0.6  # the same for the few highest: a tower above a plain
LID = 0.55  # share of small areas with something at the bottom and at the top: a ceiling
OPENED = 0.7  # of the height is left when the ceiling is taken away
DENSE = 5.0  # pixels between points; with more there is no surface to close
UNEVEN = 1.5  # times the distance between the pieces that were read is closed
LARGEST_GAP = 0.05  # of the longer side of the picture


def draw(path: Path, output: Output, crs: str | None) -> Picture:
    if output.look or output.size != SIZE:
        drawing = kept(path, output, crs)  # somebody is looking, and will want another look
    else:
        drawing = prepared(path, output, crs)
    looks = clouds.looks_of(drawing.found, drawing.from_above)
    if output.look == "*":
        return Picture(b"", looks={look: drawing.look(look, output)[0] for look in looks[1:]})
    look = output.look if output.look in looks else looks[0]
    data, corners, outline = drawing.look(look, output)
    return Picture(data, not drawing.found.even, corners, outline, drawing.facts)


def prepared(path: Path, output: Output, crs: str | None) -> "Drawing":
    side = min(output.size * output.detail, solid.LARGEST_CANVAS)
    wanted = int(np.clip(FOR_A_PIXEL * side * side, FEWEST, MOST))
    header = points.read_header(path)
    found = points.read_points(path, header, wanted, SECONDS if side <= 1200 else LONGER)
    keep = ~np.isin(found.classes, clouds.NOISE)
    if not keep.any():
        keep[:] = True
    keep[keep] = solid.within(found.places[keep])
    if not keep.any():
        raise NoPreview("Its content is packed in a way that GeoDaCat cannot draw.")
    drawing = Drawing(found, keep, output, crs)
    drawing.facts = clouds.measured(header, found, keep, crs, drawing.from_above) | {
        "ramp": drawing.ramp, "opened": drawing.opened,
    }  # fmt: skip
    return drawing


_last: dict[tuple[Any, ...], "Drawing"] = {}
_letting_go: list[Timer] = []


def kept(path: Path, output: Output, crs: str | None) -> "Drawing":
    """The points of one cloud stay ready for a while, because they take much room."""
    changed = Path(extended(path)).stat().st_mtime_ns
    key = (str(path), changed, output.size, output.detail, crs)
    while _letting_go:
        _letting_go.pop().cancel()
    if key not in _last:
        _last.clear()  # before the next one is read
        _last[key] = prepared(path, output, crs)
    timer = Timer(KEPT, _last.clear)
    timer.daemon = True
    timer.start()
    _letting_go.append(timer)
    return _last[key]


class Drawing:
    """The canvases of one cloud, each made when it is needed."""

    def __init__(self, found: points.Points, keep: Array, output: Output, crs: str | None) -> None:
        self.found, self.keep, self.output, self.crs = found, keep, output, crs
        places = found.places[keep]
        self.room = solid.Room.of(places, crs)
        self.local = self.room.inside(places)
        form = Form.of(self.local)
        self.from_above = self.room.degrees or form.is_landscape
        self.opened = form.has_lid
        if form.has_lid:
            height = self.local[:, 2]
            below = height < height.min() + OPENED * np.ptp(height)
            self.local = self.local[below]
            self.keep = keep.copy()
            self.keep[keep] = below
        self.canvases: dict[bool, solid.Canvas] = {}
        self.sun: Array | None = None
        self.facts: dict[str, Any] = {}
        # White peaks are lost on a white page when they are single points.
        lonely = self.canvas(self.from_above).apart > solid.LONELY
        self.stops = VALUES if lonely else LAND
        low, high = self.between = solid.height_range(self.local[:, 2])
        middle = float(self.room.middle[2])
        self.ramp = {
            "from": low + middle, "to": high + middle,
            "colours": ["#" + bytes(colour).hex() for _, colour in self.stops],
            "at": [place for place, _ in self.stops],
        }  # fmt: skip

    def canvas(self, from_above: bool) -> solid.Canvas:
        if from_above not in self.canvases:
            made = solid.Canvas(self.local, from_above, self.output)
            # From above, gaps between the points of a surface are closed. From the side there
            # may be nothing behind a gap, so only the pinholes go.
            reach = made.dot + 1.0
            if from_above:
                reach = max(reach, 2 * made.apart)
                if not self.found.even:
                    area = made.width * made.height
                    reach = max(reach, UNEVEN * math.sqrt(area / self.found.pieces))
                reach = min(reach, LARGEST_GAP * max(made.width, made.height))
            if made.apart < DENSE:
                made.close(reach)
            self.canvases[from_above] = made
        return self.canvases[from_above]

    def look(self, name: str, output: Output) -> tuple[bytes, Any, Any]:
        from_above = {"above": True, "side": False}.get(name, self.from_above)
        canvas = self.canvas(from_above)
        image = canvas.image(canvas.pick(self.colours(name)), self.light(from_above))
        if not from_above:
            return encode(image, output), (), None
        corners, outline = solid.on_the_map(canvas, self.room, image.size, not self.found.even)
        return encode(image, output, corners, self.crs), corners, outline

    def light(self, from_above: bool) -> Array | None:
        """The sun on a landscape, the same for all its looks."""
        if not from_above:
            return None
        if self.sun is None:
            canvas = self.canvas(True)
            steps = np.where(canvas.used, canvas.depth, np.nanmin(canvas.depth))
            self.sun = hillshade(steps, 1 / canvas.scale)
        return self.sun

    def colours(self, name: str) -> Callable[[Array], Array]:
        """Colours for the points with some numbers."""
        found, places = self.found, np.flatnonzero(self.keep)
        if name == "classes":
            table = np.array([clouds.colour_of(code) for code in range(256)], dtype=np.uint8)
            return lambda which: table[found.classes[places[which]]]
        if name == "intensity":
            low, high = np.percentile(clouds.few(found.intensity[self.keep]), (2, 98))

            def grey(which: Array) -> Array:
                values = found.intensity[places[which]].astype(np.float32)
                share = ((values - low) / max(high - low, 1e-9)).clip(0, 1) ** 0.8
                return np.repeat(share[:, None] * 235 + 15, 3, axis=1)

            return grey
        own = found.colours
        if name != "heights" and own is not None and clouds.has_colours(found):
            return lambda which: lively(own[places[which]])
        return lambda which: solid.by_height(self.local[which, 2], self.between, self.stops)


def lively(colours: Array) -> Array:
    """Colours of a flight are often dark and dull. They get the range that a screen has, all
    channels alike, so that no tint appears."""
    some = colours[:: max(1, len(colours) // 200_000)].astype(np.float32).mean(axis=1)
    low, high = np.percentile(some, (1, 99))
    low = min(low, 40) * 0.5
    gain = min(1.7, 205 / max(high - low, 1))
    if gain <= 1.05:
        return colours
    return ((colours.astype(np.float32) - low) * gain).clip(0, 255).astype(np.uint8)


@dataclass(frozen=True)
class Form:
    """What the points form as a whole."""

    is_landscape: bool  # one look from above shows nearly everything
    has_lid: bool  # there is a ceiling over nearly all of it

    @classmethod
    def of(cls, local: Array) -> "Form":
        size = np.maximum(np.ptp(local, axis=0), 1e-9)
        wide, high = max(size[0], size[1]), size[2]
        share = high / wide
        # Small areas, and how high the points reach in each of them.
        some = local[:: max(1, len(local) // 400_000)]
        cell = wide / CELLS
        column, row = (np.floor((some[:, i] - some[:, i].min()) / cell) for i in (0, 1))
        order = np.argsort(column * 1000 + row, kind="stable")
        key, heights = (column * 1000 + row)[order], some[order, 2]
        starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
        filled = np.diff(np.r_[starts, len(key)]) >= 5
        if filled.sum() < 4:
            return cls(bool(share < solid.FLAT), False)
        top = np.maximum.reduceat(heights, starts)[filled]
        bottom = np.minimum.reduceat(heights, starts)[filled]
        lowest, highest = heights.min(), heights.max()
        lid = (top > highest - 0.12 * high) & (bottom < lowest + 0.12 * high)
        has_lid = bool(lid.mean() > LID) and is_flat(some[some[:, 2] > highest - 0.12 * high], high)
        span = (top - bottom) / high
        stands = np.median(span) > WALLS or (share > MIDDLE and np.percentile(span, 98.5) > STANDS)
        return cls(bool(share < LOW or (share < TALL and not stands)), has_lid)


def is_flat(some: Array, high: float) -> bool:
    """Whether the highest points form one or two level surfaces, unlike the tops of trees."""
    numbers, _ = np.histogram(some[:, 2], bins=24)
    return bool(np.sort(numbers)[-3:].sum() > 0.6 * len(some))
