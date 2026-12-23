"""Draws the Windows icon and the pictures of the installer from web/public/icon.svg,
and its sizes up to 24 pixels from icon-small.svg, where fine lines would blur.

python scripts/make_icons.py            the icon, after changing an SVG file
python scripts/make_icons.py pictures   the pictures of the installer, into build/pictures
python scripts/make_icons.py lines      only the contour lines, for the banner of the README
"""

import io
import re
import shutil
import sys
from collections.abc import Iterator
from itertools import batched
from pathlib import Path
from xml.etree import ElementTree

import cairo
import numpy as np
from osgeo import gdal, ogr
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "web" / "public" / "icon.svg"
SMALL = SVG.with_name("icon-small.svg")
ICON = ROOT / "native" / "winres" / "icon.ico"
TRAY = ICON.with_suffix(".png")  # for Linux, where panels make one picture smaller themselves
PICTURES = ROOT / "build" / "pictures"
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
LINUX_SIZES = [16, 22, 24, 32, 48, 64, 128, 256]
SMALL_UP_TO = 24
SQUARE = 32  # what the SVG file is drawn on
NUMBERS = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0}
type Context = cairo.Context[cairo.ImageSurface]


def colour(text: str) -> tuple[float, float, float]:
    text = text.lstrip("#")
    digits = text if len(text) == 6 else "".join(c * 2 for c in text)
    red, green, blue = (int("".join(pair), 16) / 255 for pair in batched(digits, 2, strict=True))
    return red, green, blue


def steps(path: str) -> Iterator[tuple[str, list[float]]]:
    """The commands of a path. The icon must use only those in NUMBERS."""
    for letter, rest in re.findall(r"([A-Za-z])([^A-Za-z]*)", path):
        values = [float(n) for n in re.findall(r"-?\d*\.?\d+", rest)]
        count = NUMBERS[letter]
        if not count:
            yield letter, []
        for i in range(0, len(values), count or 1):
            yield letter, values[i : i + count]


def trace(pen: Context, path: str) -> None:
    for letter, values in steps(path):
        if letter == "M":
            pen.move_to(*values)
        elif letter == "L":
            pen.line_to(*values)
        elif letter == "C":
            pen.curve_to(*values)
        elif letter == "Q":
            (x, y), (a, b, c, d) = pen.get_current_point(), values
            pen.curve_to((x + 2 * a) / 3, (y + 2 * b) / 3, (c + 2 * a) / 3, (d + 2 * b) / 3, c, d)
        else:
            pen.close_path()


def shape(pen: Context, node: ElementTree.Element) -> None:
    kind = node.tag.rpartition("}")[2]
    pen.save()
    for name, numbers in re.findall(r"(\w+)\(([^)]*)\)", node.get("transform", "")):
        x, y = ([float(n) for n in numbers.split()] * 2)[:2]
        (pen.translate if name == "translate" else pen.scale)(x, y)
    value = {key: float(text) for key, text in node.items() if re.fullmatch(r"[\d.]+", text)}
    if kind == "rect":
        w, h, r = value["width"], value["height"], value.get("rx", 0)
        for turn, (x, y) in enumerate(((w - r, h - r), (r, h - r), (r, r), (w - r, r))):
            pen.arc(x, y, r, turn * np.pi / 2, (turn + 1) * np.pi / 2)
        pen.close_path()
    elif kind == "circle":
        pen.arc(value["cx"], value["cy"], value["r"], 0, 2 * np.pi)
    elif kind == "path":
        trace(pen, node.get("d", ""))
    if kind in ("rect", "circle", "path"):
        pen.set_source_rgb(*colour(node.get("fill", "#000")))
        pen.fill_preserve()
        if stroke := node.get("stroke"):
            pen.set_source_rgb(*colour(stroke))
            pen.set_line_width(value.get("stroke-width", 1))
            pen.set_line_join(cairo.LINE_JOIN_ROUND)
            pen.stroke()
        pen.new_path()
    for child in node:
        shape(pen, child)
    pen.restore()


def icon(pen: Context, x: float, y: float, size: float, simple: bool = False) -> None:
    source = SMALL if simple or size <= SMALL_UP_TO else SVG
    pen.save()
    pen.translate(x, y)
    pen.scale(size / SQUARE, size / SQUARE)
    shape(pen, ElementTree.parse(source).getroot())
    pen.restore()


def picture(surface: cairo.ImageSurface) -> Image.Image:
    file = io.BytesIO()
    surface.write_to_png(file)
    return Image.open(file)


def one_icon(size: int, simple: bool = False) -> Image.Image:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    pen = cairo.Context(surface)
    pen.set_antialias(cairo.ANTIALIAS_BEST)
    icon(pen, 0, 0, size, simple)
    return picture(surface)


def contours() -> list[list[tuple[float, float]]]:
    """Height lines of the example island, in cells of its grid."""
    from geodacat.example.__main__ import Island, smooth

    heights = smooth(Island().heights, 5).astype(np.float32)
    size = len(heights)
    ground = gdal.GetDriverByName("MEM").Create("", size, size, 1, gdal.GDT_Float32)
    ground.SetGeoTransform((0, 1, 0, 0, 0, 1))
    ground.GetRasterBand(1).WriteArray(heights)
    store = ogr.GetDriverByName("MEM").CreateDataSource("")
    lines = store.CreateLayer("lines")
    options = ["FIXED_LEVELS=" + ",".join(str(n) for n in (1, *range(25, 900, 25)))]
    gdal.ContourGenerateEx(ground.GetRasterBand(1), lines, options=options)
    found = [feature.GetGeometryRef().GetPoints() for feature in lines]
    return [[(point[0], point[1]) for point in line] for line in found if len(line) > 40]


def side(lines: list[list[tuple[float, float]]], scale: float) -> Image.Image:
    """The tall picture beside the last page of the installer."""
    wide, high = 164, 314
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, round(wide * scale), round(high * scale))
    pen = cairo.Context(surface)
    pen.scale(scale, scale)
    shade = cairo.LinearGradient(0, 0, 0, high)
    shade.add_color_stop_rgb(0, *colour("#0d7580"))
    shade.add_color_stop_rgb(1, *colour("#07444c"))
    pen.set_source(shade)
    pen.paint()
    pen.save()
    pen.translate(-34, -30)  # an ear and an eye
    pen.scale(0.32, 0.32)
    pen.set_line_width(2.4)
    pen.set_source_rgba(1, 1, 1, 0.26)
    for line in lines:
        pen.move_to(*line[0])
        for point in line[1:]:
            pen.line_to(*point)
    pen.stroke()
    pen.restore()
    icon(pen, 16, 206, 44)
    pen.set_source_rgb(1, 1, 1)
    pen.select_font_face("Segoe UI", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    pen.set_font_size(19)
    pen.move_to(16, 274)
    pen.show_text("GeoDaCat")
    pen.select_font_face("Segoe UI")
    pen.set_font_size(10.5)
    pen.move_to(16, 291)
    pen.show_text("Geospatial Data Catalogue")
    return picture(surface)


def drawing(lines: list[list[tuple[float, float]]]) -> str:
    """The same lines as SVG. `web/e2e/pictures.ts` puts them behind the name."""
    path = "".join(
        "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in [*line[::2], line[-1]]) for line in lines
    )
    size = round(max(max(point) for line in lines for point in line))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">'
        f'<path d="{path}" fill="none" stroke="#fff" stroke-width="1.5"/></svg>'
    )


def corner(size: int) -> Image.Image:
    """The small picture on the other pages, on their white."""
    page = Image.new("RGB", (size, size), "white")
    inner = round(size * 0.84)
    drawn = one_icon(inner)
    page.paste(drawn, ((size - inner) // 2,) * 2, drawn)
    return page


def linux(folder: Path) -> None:
    """The sizes that menus of Linux desktops look for. They draw the others from the SVG file."""
    folder.mkdir(parents=True, exist_ok=True)
    for size in LINUX_SIZES:
        one_icon(size).save(folder / f"{size}.png", optimize=True)
    shutil.copyfile(SVG, folder / "geodacat.svg")


def main() -> None:
    gdal.UseExceptions()
    if "lines" in sys.argv:
        PICTURES.mkdir(parents=True, exist_ok=True)
        (PICTURES / "lines.svg").write_text(drawing(contours()), encoding="utf-8")
        return
    if "pictures" in sys.argv:
        PICTURES.mkdir(parents=True, exist_ok=True)
        lines = contours()
        for percent in (100, 150, 200):
            side(lines, percent / 100).convert("RGB").save(PICTURES / f"side-{percent}.bmp")
            corner(round(55 * percent / 100)).save(PICTURES / f"corner-{percent}.bmp")
        return
    images = [one_icon(size) for size in SIZES]
    images[-1].save(ICON, sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    one_icon(48, simple=True).save(TRAY, optimize=True)
    print(f"{ICON} ({ICON.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
