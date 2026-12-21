"""OpenMapTiles features. All colours and widths are applied after reading."""

from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from geodacat.composer import draw, frames, labels, paint


class Look(NamedTuple):
    ground: str
    green: str
    building: str
    water: str
    road: str
    major: str
    edge: str
    text: str


LOOKS = {
    "streets": Look(
        "#f6f3eb", "#d4e5cf", "#e3dcd4", "#abcfe2", "#ffffff", "#ffdfa1", "#c8bfb3", "#485764"
    ),
    "grey": Look(
        "#f4f4f4", "#e8eae8", "#dedede", "#ced8dc", "#ffffff", "#ffffff", "#c2c4c6", "#57595d"
    ),
    "dark": Look(
        "#252c36", "#263e38", "#35404d", "#16202e", "#495766", "#777e8d", "#222632", "#d4dde7"
    ),
}


def streets(sheet: draw.Sheet, frame: frames.Frame, file: Path, style: str) -> None:
    shapes = paint.Shapes.load(file)
    look = LOOKS[style]
    sheet.fill((0, 0, frame.width, frame.height), look.ground)
    areas = defaultdict(list)
    for key, polygon in zip(shapes.areas.values, shapes.areas.each(), strict=True):
        areas[key].append(polygon)
    for name in ("green", "water", "building"):
        sheet.areas(areas[name], getattr(look, name), None)
    lines = defaultdict(list)
    for key, parts in zip(shapes.lines.values, shapes.lines.each(), strict=True):
        lines[key].extend(parts)
    sheet.lines(lines["water"], draw.Line(look.water, 0.28))
    for name, width in (("minor", 0.26), ("major", 0.56)):
        sheet.lines(
            lines[name],
            draw.Line(
                look.major if name == "major" else look.road,
                width,
                casing=look.edge,
                casing_width=0.08,
            ),
        )
    sheet.lines(lines["boundary"], draw.Line(look.text, 0.16, "dashed"))


def names(
    sheet: draw.Sheet, file: Path, placement: labels.Placement, style: str, font: str
) -> None:
    points = paint.Shapes.load(file).points
    look = LOOKS[style]
    for i, parts in sorted(enumerate(points.each()), key=lambda it: points.values[it[0]]):
        text = points.labels[i]
        if not text:
            continue
        x, y = parts[0][0]
        big = points.values[i] == "city"
        lettering = draw.Lettering(
            8 if big else 7, look.text, bold=big, font=font, halo=look.ground
        )
        w, h = sheet.label_size(text, lettering)
        if placement.reserve((x - w / 2 - 1, y - h / 2 - 1, x + w / 2 + 1, y + h / 2 + 1)):
            sheet.label(x, y, 0, text, lettering)
