"""Puts a title, a scale bar and a north arrow around a picture, so that it can stand alone.

They go beside the map and never cover it. All sizes follow the longer side of the result, so a
small draft looks like the large picture.
"""

import math
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from geodacat import fonts
from geodacat.geometry import Ground

INK, QUIET, PAPER = (27, 37, 48, 255), (91, 103, 115, 255), (255, 255, 255, 255)
CLEAR = (0, 0, 0, 0)
# In hundredths of the longer side.
MARGIN, GAP, TITLE, TEXT, ARROW, NARROWEST = 2.6, 1.8, 3.4, 1.75, 7.0, 42.0
TITLE_LINES = NOTE_LINES = 2
BAR_SHARE = 0.34  # of the width, at most
STRAIGHT = 0.5  # degrees; less is not visible and only looks like a mistake
# The later ones are for scripts that the first does not have.
PLAIN: tuple[str, ...] = (
    "segoeui.ttf",
    "arial.ttf",
    "msyh.ttc",
    "YuGothM.ttc",
    "malgun.ttf",
    "Nirmala.ttc",
)
BOLD: tuple[str, ...] = (
    "seguisb.ttf",
    "arialbd.ttf",
    "msyhbd.ttc",
    "YuGothB.ttc",
    "malgunbd.ttf",
    "Nirmala.ttc",
)
if sys.platform != "win32":  # after these comes a font of the system, see `load`
    PLAIN = ("Selawik-Regular.ttf", "LiberationSans-Regular.ttf")
    BOLD = ("Selawik-Semibold.ttf", "LiberationSans-Bold.ttf")

Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
Resize = Callable[[Image.Image, tuple[int, int]], Image.Image]


@dataclass(frozen=True)
class Layout:
    title: str = ""
    scale_bar: bool = False
    north_arrow: bool = False
    note: str = ""  # a small line below, such as the coordinate system

    @property
    def is_empty(self) -> bool:
        return not (self.title.strip() or self.scale_bar or self.north_arrow or self.note)


@dataclass(frozen=True)
class Bar:
    metres: float  # length on the ground
    parts: int
    labels: tuple[tuple[float, str], ...]  # position from 0 to 1, text


def choose_bar(longest: float) -> Bar:
    """The longest round distance that fits, with divisions that are round as well."""
    power = 10.0 ** math.floor(math.log10(longest) + 1e-9)
    first = next(n for n in (5, 2, 1) if n * power <= longest * (1 + 1e-9))
    metres = first * power
    if metres >= 1000:
        unit, size = "km", 1000.0
    elif metres >= 1:
        unit, size = "m", 1.0
    else:
        unit, size = "cm", 0.01

    def text(value: float) -> str:
        return f"{value / size:,.10g}"

    ends = ((0.0, "0"), (1.0, f"{text(metres)} {unit}"))
    if first == 5:
        return Bar(metres, 5, ends)
    return Bar(metres, 4, (ends[0], (0.5, text(metres / 2)), ends[1]))


@lru_cache(maxsize=64)
def load(names: tuple[str, ...], size: int, text: str = "") -> Font:
    """The first font that has every letter of the text."""
    if sys.platform == "win32":
        folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    else:
        folder = fonts.STANDINS
    best: Font | None = None
    files = [(folder / name, 0) for name in names]
    if sys.platform != "win32" and (other := fonts.of_the_system(text, names == BOLD)):
        files.append((other.file, other.number))
    for file, number in files:
        try:
            font = ImageFont.truetype(str(file), size, index=number)
        except OSError:
            continue
        best = best or font
        unknown = bytes(font.getmask("\U0010fffe"))
        if not any(bytes(font.getmask(c)) == unknown for c in set(text) if not c.isspace()):
            return font
    return best or ImageFont.load_default(size)


def wrap(text: str, font: Font, width: float, most: int) -> list[str]:
    """Breaks a text into lines. What does not fit ends with three dots."""
    lines: list[str] = []
    rest = text.split()
    while rest and len(lines) < most:
        line = rest.pop(0)
        while rest and font.getlength(f"{line} {rest[0]}") <= width:
            line += f" {rest.pop(0)}"
        is_last = len(lines) == most - 1
        if font.getlength(line) > width or (is_last and rest):
            while line and font.getlength(f"{line}…") > width:
                line = line[:-1]
            line = f"{line.rstrip()}…"
        lines.append(line)
    return lines


def compose(
    image: Image.Image, size: int, layout: Layout, ground: Ground | None, resize: Resize
) -> Image.Image:
    """The picture with its surroundings. The longer side becomes exactly `size`."""
    unit = size / 100
    margin, gap = round(MARGIN * unit), round(GAP * unit)
    title_font = load(BOLD, max(6, round(TITLE * unit)), layout.title)
    font = load(PLAIN, max(5, round(TEXT * unit)), layout.note)
    title_line, line = round(TITLE * 1.3 * unit), round(TEXT * 1.5 * unit)
    north = ground.north if ground and layout.north_arrow else None
    arrow = round(ARROW * unit) if north is not None else 0
    notes = [layout.note] if layout.note else []
    if ground and layout.scale_bar and ground.varies:
        notes.append("Scale at the centre of the map")

    bar_height = round(1.0 * unit) + line if ground and layout.scale_bar else 0
    width, lines, small, wide, high, below = size, [], [], 0, 0, 0
    for _ in range(3):  # the texts may need more lines in a narrow picture
        lines = wrap(layout.title, title_font, width - 2 * margin, TITLE_LINES)
        beside_arrow = width - 2 * margin - (arrow + gap if arrow else 0)
        small = [part for note in notes for part in wrap(note, font, beside_arrow, NOTE_LINES)]
        below = max(arrow, bar_height + line * len(small))
        bottom = margin + (below + gap if below else 0)
        top = margin + (title_line * len(lines) + gap if lines else 0)
        room = size - 2 * margin, max(1, size - top - bottom)
        factor = min(room[0] / image.width, room[1] / image.height)
        wide = min(room[0], max(1, round(image.width * factor)))
        high = min(room[1], max(1, round(image.height * factor)))
        found = min(size, max(wide + 2 * margin, round(NARROWEST * unit)))
        if found == width:
            break
        width = found
    page = Image.new("RGBA", (width, top + high + bottom), CLEAR)
    pen = ImageDraw.Draw(page)
    for i, text in enumerate(lines):
        pen.text((margin, margin + i * title_line), text, font=title_font, fill=INK)

    left = (width - wide) // 2
    page.paste(resize(image, (wide, high)), (left, top))
    thin = max(1, round(0.08 * unit))
    pen.rectangle((left, top, left + wide - 1, top + high - 1), outline=QUIET, width=thin)

    y = top + high + gap
    if ground and layout.scale_bar:
        # The map was enlarged or reduced on its way into the page.
        metres = ground.metres * image.width / wide
        bar = choose_bar(metres * BAR_SHARE * (width - 2 * margin))
        draw_bar(pen, (margin, y), bar, bar.metres / metres, unit, font)
        y += bar_height
    if north is not None:
        corner = (width - margin - arrow, top + high + gap + (below - arrow) // 2)
        draw_arrow(page, corner, arrow, north)
    for text in small:
        pen.text((margin, y), text, font=font, fill=QUIET)
        y += line
    return page


def draw_bar(
    pen: ImageDraw.ImageDraw, at: tuple[int, int], bar: Bar, length: float, unit: float, font: Font
) -> None:
    x, y = at
    height, thin = max(3, round(0.8 * unit)), max(1, round(0.1 * unit))
    edges = [x + round(length * i / bar.parts) for i in range(bar.parts + 1)]
    for i, (start, end) in enumerate(pairwise(edges)):
        fill = INK if i % 2 == 0 else PAPER
        pen.rectangle((start, y, end, y + height), fill=fill, outline=INK, width=thin)
    for position, text in bar.labels:
        number = text.split(" ")[0]
        shift = 0.0 if position == 0 else font.getlength(number) / 2
        pen.text((x + length * position - shift, y + height + thin), text, font=font, fill=INK)


def draw_arrow(page: Image.Image, at: tuple[int, int], size: int, north: float) -> None:
    """A needle to true north, with the letter at its tip. Drawn large and reduced."""
    turn = 0.0 if abs(north) < STRAIGHT else math.radians(north)
    fine = 4
    middle = size * fine / 2
    sheet = Image.new("RGBA", (size * fine, size * fine), CLEAR)
    pen = ImageDraw.Draw(sheet)

    def place(x: float, y: float) -> tuple[float, float]:
        """From the needle, whose tip is at (0, -1), to the sheet."""
        return (
            middle + middle * (x * math.cos(turn) - y * math.sin(turn)),
            middle + middle * (x * math.sin(turn) + y * math.cos(turn)),
        )

    tip, tail = place(0, -0.5), place(0, 0.62)
    west, east = place(-0.36, 0.95), place(0.36, 0.95)
    thick = max(1, round(middle * 0.035))
    pen.polygon((tip, tail, west), fill=INK)
    pen.polygon((tip, east, tail), fill=PAPER)
    pen.line((tip, east, tail, west, tip, tail), fill=INK, width=thick, joint="curve")
    letter = load(BOLD, max(6, round(middle * 0.42)))
    pen.text(place(0, -0.77), "N", font=letter, fill=INK, anchor="mm")
    page.alpha_composite(sheet.resize((size, size), Image.Resampling.LANCZOS), at)
