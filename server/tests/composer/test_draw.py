"""Looks at single pixels and at the content of PDF files, not at whole pictures, which change with
every version of a library."""

import io
import os
import re
import subprocess
import sys
from typing import Any

import demo_page
import numpy as np
import pytest
from fixtures import pdf_streams
from numpy.typing import NDArray
from PIL import Image

from geodacat.composer import draw
from geodacat.composer.draw import Lettering, Line, Sheet
from geodacat.composer.frames import Frame
from geodacat.geometry import GEOD, reference

Array = NDArray[Any]
DPI = 254  # ten pixels are a millimetre


def drawn(page: draw.Page, width: float = 40, height: float = 40, dpi: float = DPI) -> Array:
    return np.vstack(list(draw.strips(page, width, height, dpi)))


def at(pixels: Array, x: float, y: float) -> list[int]:
    """The colour at a place in millimetres."""
    found: list[int] = pixels[int(y * 10), int(x * 10), :3].tolist()
    return found


# ---------- true lengths ----------

PLACES = [
    ("EPSG:32629", (-8.2, 41.6)),  # UTM
    ("EPSG:3857", (-8.2, 41.6)),  # Web Mercator, which shows everything too large
    ("EPSG:3857", (25.0, 60.2)),  # here by the factor two
    ("EPSG:3035", (25.0, 60.2)),  # Lambert: areas are true, directions differ by 1 %
    ("EPSG:4326", (-8.2, 41.6)),  # degrees
]


def ten_kilometres(frame: Frame, azimuth: float) -> Array:
    """A way of 10 km through the centre, measured on the globe, in millimetres on the map."""
    lon, lat = frame.centre
    ref = reference(frame.crs)
    assert ref
    ends = np.array([GEOD.fwd(lon, lat, turn, 5000)[:2] for turn in (azimuth + 180, azimuth)])
    xs, ys = ref.to_wgs84.transform(ends[:, 0], ends[:, 1], direction="INVERSE")
    return frame.to_page(np.column_stack([xs, ys]))


@pytest.mark.parametrize(("crs", "centre"), PLACES)
def test_ten_kilometres_are_a_hundred_millimetres_at_1_to_100000(
    crs: str, centre: tuple[float, float]
) -> None:
    frame = Frame(crs, centre, 100_000, 160, 160)

    def in_png(page: draw.Page) -> float:
        rows, columns = np.nonzero(drawn(page, 160, 160)[..., 1] < 128)
        # From the middle of the first pixel to the middle of the last one, so one is missing.
        return float(np.hypot(np.ptp(columns), np.ptp(rows)) + 1) / 10

    def in_pdf(page: draw.Page) -> float:
        commands = pdf_streams(draw.pdf(page, 160, 160))
        found = re.search(rb"([\d.]+) ([\d.]+) m ([\d.]+) ([\d.]+) l S", commands)
        assert found
        x0, y0, x1, y1 = map(float, found.groups())
        return float(np.hypot(x1 - x0, y1 - y0) * 25.4 / 72)

    def page_to(azimuth: float) -> draw.Page:
        way = ten_kilometres(frame, azimuth)
        return lambda sheet: sheet.lines([way], Line("#ff0000", 0.2))

    for measured, tolerance in ((in_png, 0.2), (in_pdf, 0.02)):
        east, north = measured(page_to(90)), measured(page_to(0))
        assert np.sqrt(east * north) == pytest.approx(100, abs=tolerance)
        assert (east, north) == pytest.approx((100, 100), abs=0.9)


def test_the_centre_of_the_map_is_the_centre_of_the_frame() -> None:
    frame = Frame("EPSG:3763", (-8.2, 41.6), 25_000, 100, 80)
    assert frame.to_page(np.array([frame.middle]))[0].tolist() == pytest.approx([50, 40])
    west, south, east, north = frame.bounds
    assert east - west == pytest.approx(2500, rel=0.001)
    assert north - south == pytest.approx(2000, rel=0.001)


def test_a_place_that_the_system_cannot_show_is_refused() -> None:
    with pytest.raises(ValueError, match="cannot show"):
        _ = Frame("EPSG:3857", (0, 89.9999999), 1000, 10, 10).bounds


# ---------- what is drawn ----------


def test_an_area_has_holes() -> None:
    outer = np.array([(5, 5), (35, 5), (35, 35), (5, 35)])
    hole = np.array([(15, 15), (25, 15), (25, 25), (15, 25)])
    pixels = drawn(lambda sheet: sheet.areas([[outer, hole]], "#0000ff", Line("#000000", 1)))
    assert at(pixels, 10, 10) == [0, 0, 255]
    assert at(pixels, 20, 20) == [255, 255, 255]
    assert at(pixels, 15, 20) == [0, 0, 0]  # the hole has an outline too


def test_a_transparent_layer_does_not_show_its_own_overlaps() -> None:
    def page(sheet: Sheet) -> None:
        with sheet.layer(opacity=0.5):
            sheet.fill((0, 0, 25, 40), "#ff0000")
            sheet.fill((15, 0, 25, 40), "#ff0000")

    pixels = drawn(page)
    assert at(pixels, 20, 20) == at(pixels, 5, 20) == pytest.approx([255, 128, 128], abs=1)


def test_relief_darkens_what_lies_below() -> None:
    def page(sheet: Sheet) -> None:
        sheet.fill((0, 0, 40, 40), "#80c040")
        with sheet.layer(blend="multiply"):
            sheet.fill((0, 0, 20, 40), "#ffffff")
            sheet.fill((20, 0, 20, 40), "#808080")

    pixels = drawn(page)
    assert at(pixels, 10, 20) == [0x80, 0xC0, 0x40]
    assert at(pixels, 30, 20) == pytest.approx([0x40, 0x60, 0x20], abs=1)
    assert b"/BM /Multiply" in draw.pdf(page, 40, 40)


@pytest.mark.parametrize(
    ("dash", "pieces"), [("solid", 1), ("dashed", 10), ("dotted", 33), ("dash-dot", 12)]
)
def test_every_kind_of_line_has_its_pieces(dash: draw.Dash, pieces: int) -> None:
    way = np.array([(0, 5), (80, 5)])
    pixels = drawn(lambda sheet: sheet.lines([way], Line("#000000", 1, dash)), 80, 10)
    is_dark = (pixels[50, :, 0] < 128).astype(int)
    starts = int((np.diff(is_dark, prepend=0) == 1).sum())
    assert starts == pytest.approx(pieces, abs=1)


def test_a_road_has_a_casing() -> None:
    way = np.array([(0, 20), (40, 20)])
    look = Line("#ffff00", 2, casing="#000000", casing_width=1)
    pixels = drawn(lambda sheet: sheet.lines([way], look))
    assert at(pixels, 20, 20) == [255, 255, 0]
    assert at(pixels, 20, 21.5) == at(pixels, 20, 18.5) == [0, 0, 0]
    assert at(pixels, 20, 22.5) == [255, 255, 255]


def test_nothing_shows_outside_of_the_map() -> None:
    def page(sheet: Sheet) -> None:
        with sheet.inside((10, 10, 20, 20)):
            sheet.fill((0, 0, 40, 40), "#ff0000")
        sheet.fill((0, 36, 4, 4), "#00ff00")

    pixels = drawn(page)
    assert at(pixels, 20, 20) == [255, 0, 0]
    assert at(pixels, 5, 20) == [255, 255, 255]
    assert at(pixels, 2, 38) == [0, 255, 0]


def test_a_picture_fills_its_box_to_the_edge() -> None:
    picture = np.zeros((2, 2, 4), np.uint8)
    picture[...] = (200, 100, 50, 255)
    picture[0, 0] = (0, 0, 0, 0)  # no data
    pixels = drawn(lambda sheet: sheet.picture(picture, (10, 10, 20, 20), smooth=False))
    assert at(pixels, 29.95, 29.95) == [200, 100, 50]
    assert at(pixels, 30.05, 29.95) == [255, 255, 255]
    assert at(pixels, 12, 12) == [255, 255, 255]
    assert at(pixels, 22, 12) == [200, 100, 50]


# ---------- texts ----------


def test_texts_stay_texts_in_a_pdf() -> None:
    def page(sheet: Sheet) -> None:
        sheet.text(2, 10, "Elevação", Lettering(halo="#ffffff"))
        sheet.text(2, 20, "北京", Lettering())

    made = draw.pdf(page, 40, 40, "Título")
    fonts = set(re.findall(rb"/BaseFont\s*/\w+\+(\w+)", made))
    assert SANS in fonts
    assert len(fonts) == 2  # the other one has the Chinese letters, or boxes for them
    assert b"/Subtype /Image" not in made
    assert b" Tf" in pdf_streams(made)


SANS = b"SegoeUI" if sys.platform == "win32" else b"Selawik"
# Millimetres in plain, bold, italic and both, measured on Windows.
WIDTHS = {
    "Segoe UI": (85.15, 90.31, 83.57, 90.24),
    "Arial": (88.64, 92.94, 88.64, 92.94),
    "Calibri": (78.13, 79.52, 78.06, 79.6),
    "Times New Roman": (78.77, 82.32, 79.36, 80.94),
    "Georgia": (85.55, 98.57, 87.36, 100.11),
    "IBM Plex Sans Condensed": (78.97, 82.02, 78.76, 80.98),
}


@pytest.mark.parametrize("font", WIDTHS)
def test_a_thin_space_is_never_a_box(font: str) -> None:
    """Between the digits of a scale, 1 : 25 000. Some fonts have only the normal space."""
    ruler, look = draw.measuring(), Lettering(font=font)
    thin, normal = (ruler.width(f"25{space}000", look) for space in ("\u2009", " "))
    assert ruler.width("25000", look) < thin <= normal


@pytest.mark.parametrize("font", WIDTHS)
def test_lines_break_at_the_same_places_on_every_system(font: str) -> None:
    text, ruler = "Estradas e caminhos de Vale Novo, São João 1 : 25 000", draw.measuring()
    for number, expected in enumerate(WIDTHS[font]):
        bold, italic = number in (1, 3), number in (2, 3)
        width = ruler.width(text, Lettering(10, bold=bold, italic=italic, font=font))
        # What stands in for Segoe UI on Linux has no italic of its own.
        near = 0.02 if italic and font == "Segoe UI" else 0.001
        assert width == pytest.approx(expected, rel=near)


def test_a_text_leans_also_without_an_italic_font() -> None:
    def tops(italic: bool) -> float:
        def page(sheet: Sheet) -> None:
            sheet.text(5, 20, "l", Lettering(40, italic=italic))

        pixels = drawn(page)
        rows, columns = np.nonzero(pixels[..., 0] < 128)
        return float(columns[rows == rows.min()].mean() - columns[rows == rows.max()].mean())

    assert abs(tops(italic=False)) < 1
    assert tops(italic=True) > 3


def test_a_text_is_as_wide_on_the_screen_as_in_print() -> None:
    widths = []

    def page(sheet: Sheet) -> None:
        widths.append(sheet.text(2, 10, "São João da Madeira", Lettering(7)))

    drawn(page, dpi=96)
    drawn(page, dpi=600)
    draw.pdf(page, 40, 40)
    assert widths == pytest.approx([widths[0]] * 3, rel=0.002)


def test_texts_can_stand_left_right_and_in_the_middle() -> None:
    def ends(align: draw.Align) -> tuple[int, int]:
        def page(sheet: Sheet) -> None:
            sheet.text(20, 20, "HHHH", Lettering(align=align))

        pixels = drawn(page)
        columns = np.nonzero(pixels[..., 0].min(axis=0) < 128)[0]
        return int(columns.min()), int(columns.max())

    assert ends("left")[0] == pytest.approx(200, abs=6)
    assert ends("right")[1] == pytest.approx(200, abs=6)
    assert sum(ends("middle")) / 2 == pytest.approx(200, abs=6)


# ---------- files ----------


def test_strips_fit_together() -> None:
    page = demo_page.page(100)
    size = demo_page.WIDTH, demo_page.HEIGHT, 100
    whole = np.vstack(list(draw.strips(page, *size, rows=100_000)))
    pieces = np.vstack(list(draw.strips(page, *size, rows=97)))
    assert whole.shape == pieces.shape == (583, 827, 4)
    # Pictures are stretched a little differently at the edge of a strip.
    assert np.abs(whole.astype(int) - pieces.astype(int)).max() <= 2


def test_a_png_knows_its_size_on_paper() -> None:
    made = Image.open(io.BytesIO(draw.png(lambda sheet: None, 210, 148, 300)))
    assert made.size == (2480, 1748)
    assert made.info["dpi"] == pytest.approx((300, 300), abs=0.1)


def test_a_page_can_be_transparent() -> None:
    def page(sheet: Sheet) -> None:
        with sheet.layer(opacity=0.5):
            sheet.fill((0, 0, 20, 40), "#ff8000")

    made = np.asarray(Image.open(io.BytesIO(draw.png(page, 40, 40, DPI, background=None))))
    assert made[200, 100].tolist() == pytest.approx([255, 128, 0, 128], abs=1)
    assert made[200, 300, 3] == 0


def test_a_page_has_limits() -> None:
    with pytest.raises(ValueError, match="too many pixels"):
        draw.png(lambda sheet: None, 841, 1189, 600)


def test_the_svg_has_its_size_and_no_pictures() -> None:
    made = draw.svg(lambda sheet: sheet.fill((0, 0, 5, 5), "#ff0000"), 40, 20).decode()
    assert 'viewBox="0 0 113.385827 56.692913"' in made
    assert "<image" not in made


WITHOUT_RIGHTS = """
import sys
from geodacat.crawl.protection import lower_own_rights, use_own_temporary_folder
use_own_temporary_folder()
lower_own_rights()
from geodacat.composer import draw
def page(sheet):
    with sheet.layer(opacity=0.5):
        sheet.text(2, 10, "Elevação", draw.Lettering(halo="#ffffff"))
sys.stdout.buffer.write(draw.pdf(page, 40, 40))
"""


def test_drawing_works_without_the_right_to_write() -> None:
    done = subprocess.run(
        [sys.executable, "-c", WITHOUT_RIGHTS], capture_output=True, timeout=60, check=False,
        env={**os.environ, "PYTHONUTF8": "1"},
    )  # fmt: skip
    assert done.returncode == 0, done.stderr.decode()
    assert SANS in done.stdout


def test_photos_are_small_in_a_pdf_and_classes_stay_exact() -> None:
    noise = np.random.default_rng(1).normal(0, 12, (600, 800, 3))
    slope = np.linspace(40, 200, 800)[None, :, None]
    photo = np.dstack([(slope + noise).clip(0, 255), np.full((600, 800), 255)]).astype(np.uint8)
    photo[:, :200] = 0  # nothing there
    classes = np.full((600, 800, 4), (200, 30, 30, 255), np.uint8)
    classes[:300] = (30, 200, 30, 255)

    def made(pixels: Array) -> bytes:
        def page(sheet: Sheet) -> None:
            sheet.fill((0, 0, 80, 60), "#0000ff")
            sheet.picture(pixels, (0, 0, 80, 60))

        return draw.pdf(page, 80, 60)

    small, exact = made(photo), made(classes)
    assert b"/DCTDecode" in small + pdf_streams(small) and b"/DCTDecode" not in exact + pdf_streams(
        exact
    )
    assert b"/SMask" in small + pdf_streams(small)  # what is empty stays empty
    assert len(small) < 600 * 800 * 3 * 0.6 / 2
    assert draw.photo_of(classes) is None
    found = draw.photo_of(photo)
    assert found is not None and (found[0][..., 3] == 255).all()


FREED = """
import ctypes, sys
import numpy as np
from geodacat.composer import draw
c = ctypes.CDLL("ucrtbase" if sys.platform == "win32" else None)
c.malloc.restype, c.malloc.argtypes = ctypes.c_void_p, [ctypes.c_size_t]
c.memset.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t]
photo = np.random.default_rng(1).integers(0, 255, (300, 400, 4), np.uint8)
photo[..., 3] = 255
photo[:50, :50] = 0
def page(sheet):
    sheet.picture(photo, (0, 0, 100, 80))
    for size in range(16, 1600, 16):
        for _ in range(300):
            c.memset(c.malloc(size), 0x41, size)
    assert len(draw._attached) == 1
for make in (draw.pdf, draw.svg):
    assert b"JFIF" in make(page, 200, 100) or make is draw.svg
    assert not draw._attached
print("fine")
"""


def test_a_photo_in_a_file_outlives_its_picture() -> None:
    """Other threads use freed memory at once. A second look at it ended the program."""
    done = subprocess.run([sys.executable, "-c", FREED], capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout.strip() == "fine", done.stderr
