"""Draws one page of invented data with everything that is hard to draw.

python scripts/demo_page.py FOLDER     writes page.png, page.pdf and page.svg
"""

import math
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from osgeo import gdal, osr
from pyproj import Transformer

from geodacat.composer import draw
from geodacat.composer.draw import Lettering, Line, Sheet
from geodacat.composer.frames import Frame
from geodacat.preview.raster import LAND, hillshade, ramp

Array = NDArray[Any]
WIDTH, HEIGHT = 210.0, 148.0  # A5, lying
MAP = (10.0, 22.0, 190.0, 100.0)
HOME = (-8.2, 41.6)  # somewhere in the hills of northern Portugal
SOURCE = "EPSG:32629"  # UTM zone 29, the system of the invented elevation
TARGET = "EPSG:3763"  # the national grid, in which the map is drawn
SCALE = 100_000


def elevation() -> Any:
    """Hills, as a raster in memory."""
    x, y = Transformer.from_crs("EPSG:4326", SOURCE, always_xy=True).transform(*HOME)
    size, pixel = 600, 50.0
    rows, columns = np.mgrid[0:size, 0:size] / size
    heights = 400 + 300 * np.sin(columns * 9 + 2 * np.sin(rows * 6)) * np.cos(rows * 7)
    heights += 60 * np.sin(columns * 41) * np.sin(rows * 37)
    ds = gdal.GetDriverByName("MEM").Create("", size, size, 1, gdal.GDT_Float32)
    srs = osr.SpatialReference()
    srs.SetFromUserInput(SOURCE)
    ds.SetSpatialRef(srs)
    ds.SetGeoTransform((x - size * pixel / 2, pixel, 0, y + size * pixel / 2, 0, -pixel))
    ds.GetRasterBand(1).WriteArray(heights.astype(np.float32))
    return ds


def warped(ds: Any, frame: Frame, dpi: float) -> tuple[Array, Array]:
    """The heights under the frame, and where there are any."""
    columns, rows = round(frame.width / draw.INCH * dpi), round(frame.height / draw.INCH * dpi)
    made = gdal.Warp(
        "", ds, format="MEM", dstSRS=frame.crs, outputBounds=frame.bounds, width=columns,
        height=rows, resampleAlg="bilinear", dstAlpha=True,
    )  # fmt: skip
    return made.GetRasterBand(1).ReadAsArray(), made.GetRasterBand(2).ReadAsArray() > 0


def ring(x: float, y: float, radius: float, corners: int = 60) -> Array:
    turn = np.linspace(0, 2 * math.pi, corners, endpoint=False)
    uneven = radius * (1 + 0.18 * np.sin(3 * turn))
    return np.column_stack([x + uneven * np.cos(turn), y + uneven * np.sin(turn)])


def page(dpi: float = 300) -> draw.Page:
    frame = Frame(TARGET, HOME, SCALE, MAP[2], MAP[3])
    heights, seen = warped(elevation(), frame, dpi)
    metres = frame.scale / 1000 * draw.INCH / dpi
    low, high = float(heights[seen].min()), float(heights[seen].max())
    colours = ramp((heights - low) / (high - low), LAND)
    shade = np.clip(hillshade(np.where(seen, heights, np.nan), metres) * 255, 0, 255)
    opacity = np.where(seen, 255, 0)
    coloured = np.dstack([colours, opacity]).clip(0, 255).astype(np.uint8)
    relief = np.dstack([shade, shade, shade, opacity]).astype(np.uint8)

    x, y = frame.middle
    west, south, east, north = frame.bounds
    way = np.linspace(west, east, 80)
    road = np.column_stack([way, y - 2200 + 900 * np.sin((way - x) / 2500)])
    path, track = road - (0, 600), road - (0, 900)
    river = np.column_stack([way, y + 1900 + 500 * np.sin((way - x) / 1300)])
    border = np.column_stack([x + 1500 + 700 * np.sin(np.linspace(0, 6, 60)),
                              np.linspace(south, north, 60)])  # fmt: skip
    lake = [ring(x - 5200, y + 300, 1500), ring(x - 5000, y + 350, 420)]
    park = [ring(x + 5200, y - 400, 2100)]
    ten_km = np.array([(x - 5000, south + 600), (x + 5000, south + 600)])
    towns = {"São João": (-3300, 2900), "Αθήνα": (3900, 2700), "Київ": (900, -900),
             "北京": (6900, 3300), "Vila Nova": (-7000, -3300)}  # fmt: skip

    def draw_page(sheet: Sheet) -> None:
        sheet.text(10, 15, "Elevation and waters of an invented place", Lettering(16, bold=True))
        left, top = MAP[:2]
        with sheet.inside(MAP):
            sheet.picture(coloured, MAP)
            with sheet.layer(blend="multiply"):
                sheet.picture(relief, MAP)
            sheet.pen.translate(left, top)
            to = frame.to_page
            with sheet.layer(opacity=0.55):
                sheet.areas([[to(r) for r in park]], "#3f8f4f", Line("#1f5f2f", 0.4))
            sheet.areas([[to(r) for r in lake]], "#8fc1e3", Line("#2b6ca3", 0.3))
            sheet.lines([to(river)], Line("#2b6ca3", 0.6))
            sheet.lines([to(border)], Line("#5b2c83", 0.4, "dash-dot"))
            sheet.lines([to(road)], Line("#ffd166", 0.9, casing="#7a4b00"))
            sheet.lines([to(path)], Line("#7a3b12", 0.35, "dashed"))
            sheet.lines([to(track)], Line("#1b2530", 0.5, "dotted"))
            sheet.lines([to(ten_km)], Line("#d00000", 0.5))
            for name, (dx, dy) in towns.items():
                place = to(np.array([(x + dx, y + dy)]))
                sheet.circles(place, 2, "#ffffff", Line("#1b2530", 0.4))
                sheet.text(place[0, 0] + 1.8, place[0, 1] - 1.2, name, Lettering(9, halo="#ffffff"))
            sheet.pen.translate(-left, -top)
        sheet.frame(MAP, Line("#1b2530", 0.3))
        for i, shape in enumerate(
            ("circle", "square", "diamond", "triangle", "star", "hexagon", "plus", "cross")
        ):
            sheet.marks(np.array([[50 + 6 * i, 128]]), shape, 3.8, "#257de0", Line(width=0.2))
        for i, pattern in enumerate(("diagonal", "dots", "crosshatch")):
            ring = np.array([[0, 125], [8, 125], [8, 131], [0, 131]]) + np.array([102 + 11 * i, 0])
            sheet.areas([[ring]], "#c9dcef", Line(width=0.2), pattern, "#1757ac")
        sheet.text(10, 128, f"1 : {SCALE:,}".replace(",", "\u2009"), Lettering(9))
        sheet.text(200, 128, "Invented data. ETRS89 / Portugal TM06", Lettering(
            7, "#5b6773", italic=True, align="right"))  # fmt: skip
        sheet.text(10, 135, "The red line is 10 km long: 100 mm on paper.", Lettering(7, "#5b6773"))

    return draw_page


def main(folder: Path) -> None:
    gdal.UseExceptions()
    folder.mkdir(parents=True, exist_ok=True)
    made: dict[str, Callable[[], bytes]] = {
        "page.png": lambda: draw.png(page(300), WIDTH, HEIGHT, 300),
        "screen.png": lambda: draw.png(page(110), WIDTH, HEIGHT, 110),
        "page.pdf": lambda: draw.pdf(page(300), WIDTH, HEIGHT, "Invented place"),
        "page.svg": lambda: draw.svg(page(150), WIDTH, HEIGHT),
    }
    for name, make in made.items():
        started = time.perf_counter()
        data = make()
        (folder / name).write_bytes(data)
        print(f"{name}: {len(data) / 1000:,.0f} kB in {time.perf_counter() - started:.2f} s")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
