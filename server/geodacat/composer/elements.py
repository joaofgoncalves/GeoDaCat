"""Title, texts, scale bar, scale and north arrow: how large they are and how they are drawn.

Each one is drawn with its top left corner at 0, 0. The page puts it in its place, and the
interface gets the same drawing as SVG, so screen and file cannot differ.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

import numpy as np

from geodacat.composer import draw, legend, store
from geodacat.composer.basemaps import fetch
from geodacat.composer.draw import POINT, Lettering, Line, Sheet
from geodacat.composer.frames import Frame, name_of
from geodacat.composer.model import (
    Credits,
    Element,
    Layer,
    Legend,
    Logo,
    MapDocument,
    NorthArrow,
    ReliefLayer,
    ScaleBar,
    ScaleText,
    TextElement,
)
from geodacat.preview.layout import choose_bar

LINE = 1.25  # height of a line of text, in sizes of the text
ASCENT = 0.8  # of a text, above the line its letters stand on
LONGEST_BAR = 40.0  # millimetres, unless the box of the scale bar is wider
BAR = 1.2  # millimetres high
ARROW = 12.0  # millimetres high
STRAIGHT = 0.5  # degrees; a smaller turn of the north arrow only looks like a mistake
THIN = 0.15  # millimetres, lines inside elements
GROUP = "\u2009"  # a thin space between groups of digits: 1 : 25 000


@dataclass(frozen=True)
class Drawn:
    width: float
    height: float
    paint: Callable[[Sheet], None]

    def svg(self) -> str:
        return draw.svg(self.paint, self.width, self.height).decode("utf-8")


def credits(document: MapDocument, full: bool = False, others: Sequence[str] = ()) -> str:
    """Of backgrounds, and of `others` that must be named too."""
    sources = dict.fromkeys(
        fetch.SOURCES["outline" if f.role == "locator" else f.basemap]
        for f in document.frames
        if f.role == "locator" or f.basemap != "none"
    )
    if any(isinstance(layer, ReliefLayer) for f in document.frames for layer in document.shown(f)):
        sources[fetch.RELIEF] = None
    named = [
        fetch.TERRAIN_NOTES if source == fetch.RELIEF and full else source.credit
        for source in sources
    ]
    return " · ".join(dict.fromkeys([*named, *others]))


def credit_box(document: MapDocument, sheet: Sheet, item: Credits, content: str) -> Drawn:
    page = document.page
    pad = 0.65
    limit = max(1, page.width - 2 * page.margin - 2 * pad)
    width = min(limit, item.box.width or limit)
    look = Lettering(item.size, font=document.font)
    width = max(width, min(limit, max(sheet.width(word, look) for word in content.split())))
    label = lines(wrap(content, look, width, sheet), look, None, sheet)

    def paint(target: Sheet) -> None:
        if item.panel:
            target.fill((0, 0, label.width + 2 * pad, label.height + 2 * pad), "#ffffff")
        target.pen.save()
        target.pen.translate(pad, pad)
        label.paint(target)
        target.pen.restore()

    return Drawn(label.width + 2 * pad, label.height + 2 * pad, paint)


def drawn(
    element: Element,
    font: str,
    frames: dict[str, Frame],
    sheet: Sheet,
    layers: Sequence[Layer] = (),
    details: store.Details | None = None,
) -> Drawn | None:
    """None for what is hidden or empty. `sheet` is only used for measuring."""
    if not element.visible or isinstance(element, Credits):
        return None
    if isinstance(element, Logo):
        pixels = details.logos.get(element.picture) if details and element.picture else None
        if pixels is None:
            return None
        rows, cols = pixels.shape[:2]
        width = element.box.width or 24
        height = width * rows / cols
        return Drawn(width, height, lambda target: target.picture(pixels, (0, 0, width, height)))
    if isinstance(element, TextElement):
        content = expanded(element, frames, details or store.Details())
        return text(element.model_copy(update={"text": content}), font, sheet)
    if isinstance(element, Legend):
        found = legend.layout(element, layers, font, sheet)
        return Drawn(*found) if found else None
    frame = frames.get(element.frame)
    if frame is None:
        return None
    if isinstance(element, ScaleBar):
        return scale_bar(element, font, frame, sheet)
    if isinstance(element, ScaleText):
        look = Lettering(element.size, element.colour, font=font)
        return lines([f"1 : {grouped(frame.scale)}"], look, None, sheet)
    if isinstance(element, NorthArrow):
        return north_arrow(element, font, frame)
    return None


def expanded(item: TextElement, frames: dict[str, Frame], details: store.Details) -> str:
    frame = frames.get(item.frame) if item.frame else next(iter(frames.values()), None)
    values = {
        "scale": f"1 : {grouped(frame.scale)}" if frame else "",
        "crs": name_of(frame.crs) if frame else "",
        "name": details.name,
        "date": date.today().isoformat(),
        "sources": details.sources,
    }
    template = item.text or (
        "{" + item.kind + "}" if item.kind in ("sources", "date", "crs") else ""
    )
    return re.sub(r"{(name|scale|crs|date|sources)}", lambda match: values[match[1]], template)[
        :5000
    ]


def grouped(scale: float) -> str:
    return f"{round(scale):,}".replace(",", GROUP)


# ---------- texts ----------


def text(element: TextElement, font: str, sheet: Sheet) -> Drawn | None:
    if not element.text.strip():
        return None
    look = Lettering(element.size, element.colour, element.bold, element.italic, font,
                     align=element.align)  # fmt: skip
    width = element.box.width
    found = []
    for paragraph in element.text.splitlines() or [""]:
        found += wrap(paragraph, look, width, sheet) if width else [paragraph]
    return lines(found, look, width, sheet)


def wrap(paragraph: str, look: Lettering, width: float, sheet: Sheet) -> list[str]:
    found: list[str] = []
    line = ""
    for word in paragraph.split():
        longer = f"{line} {word}" if line else word
        if line and sheet.width(longer, look) > width:
            found.append(line)
            line = word
        else:
            line = longer
    return [*found, line]


def lines(found: list[str], look: Lettering, width: float | None, sheet: Sheet) -> Drawn:
    step = look.size * POINT * LINE
    wide = width or max(sheet.width(line, look) for line in found)
    x = {"left": 0.0, "middle": wide / 2, "right": wide}[look.align]

    def paint(sheet: Sheet) -> None:
        for number, line in enumerate(found):
            sheet.text(x, number * step + look.size * POINT * ASCENT + (step - look.size * POINT)
                       / 2, line, look)  # fmt: skip

    return Drawn(wide, step * len(found), paint)


# ---------- scale bar ----------


def scale_bar(element: ScaleBar, font: str, frame: Frame, sheet: Sheet) -> Drawn:
    """Blocks of a round length, true at the centre of the map."""
    metres = frame.across  # under a millimetre of paper
    bar = choose_bar((element.box.width or LONGEST_BAR) * metres)
    length = bar.metres / metres
    look = Lettering(element.size, element.colour, font=font)
    labels = [(position * length, text) for position, text in bar.labels]
    number, _, unit = labels[-1][1].partition(" ")
    reach = sheet.width(number, look) / 2 + sheet.width(f" {unit}", look)
    note = ["Scale at the centre of the map"] if frame.varies() else []
    height = BAR + 0.6 + look.size * POINT * LINE * (1 + len(note))
    edges = np.linspace(0, length, bar.parts + 1)

    def paint(sheet: Sheet) -> None:
        for i, (start, end) in enumerate(pairwise(edges.tolist())):
            box = (float(start), 0.0, float(end - start), BAR)
            sheet.fill(box, element.colour if i % 2 == 0 else "#ffffff")
            sheet.frame(box, Line(element.colour, THIN))
        y = BAR + 0.6 + look.size * POINT * ASCENT
        for at, label in labels:
            if at == 0:
                sheet.text(0, y, label, look)
                continue
            value, _, after = label.partition(" ")
            start = at - sheet.width(value, look) / 2
            sheet.text(start, y, f"{value} {after}".rstrip(), look)
        for line in note:
            quiet = Lettering(element.size * 0.85, element.colour, font=font, italic=True)
            sheet.text(0, y + look.size * POINT * LINE, line, quiet)

    widest = max([length + reach, *(sheet.width(line, look) for line in note)])
    return Drawn(widest, height, paint)


# ---------- north arrow ----------


def north_arrow(element: NorthArrow, font: str, frame: Frame) -> Drawn:
    """A needle to true north, with the letter above it. It turns where the map does."""
    size = element.box.height or ARROW
    north = frame.north() or 0.0
    turn = 0.0 if abs(north) < STRAIGHT else math.radians(north)
    middle = size / 2

    def place(x: float, y: float) -> tuple[float, float]:
        """From the needle, whose tip is at (0, -1), to millimetres in the box."""
        return (middle + middle * (x * math.cos(turn) - y * math.sin(turn)),
                middle + middle * (x * math.sin(turn) + y * math.cos(turn)))  # fmt: skip

    tip, tail = place(0, -0.45), place(0, 0.62)
    west, east = place(-0.34, 0.95), place(0.34, 0.95)
    letter = Lettering(size * 0.3 / POINT, element.colour, bold=True, font=font, align="middle")

    def paint(sheet: Sheet) -> None:
        line = Line(element.colour, THIN)
        sheet.areas([[np.array([tip, tail, west])]], element.colour, line)
        sheet.areas([[np.array([tip, east, tail])]], "#ffffff", line)
        x, y = place(0, -0.78)
        sheet.text(x, y + size * 0.3 * 0.35, "N", letter)

    return Drawn(size, size, paint)
