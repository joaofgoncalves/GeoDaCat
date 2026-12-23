"""Title, scale bar and north arrow around exported pictures."""

import math
from typing import Any

import numpy as np
import pytest
from fixtures import on_linux, on_windows
from PIL import Image

from geodacat import fonts
from geodacat.geometry import Ground, from_globe, measure, place, to_globe
from geodacat.geometry import reference as ref
from geodacat.preview.image import resized
from geodacat.preview.layout import INK, PLAIN, Layout, choose_bar, compose, draw_arrow, load, wrap

LISBON = (-90_000.0, -100_000.0)


def corners(
    at: tuple[float, float], width: float, height: float, turned: float = 0
) -> list[tuple[float, float]]:
    """Clockwise from the top left. `turned` is counter-clockwise, in degrees."""
    a = math.radians(turned)
    right = (math.cos(a) * width, math.sin(a) * width)
    down = (math.sin(a) * height, -math.cos(a) * height)
    x, y = at
    return [
        (x, y), (x + right[0], y + right[1]),
        (x + right[0] + down[0], y + right[1] + down[1]), (x + down[0], y + down[1]),
    ]  # fmt: skip


def test_scale_and_north_on_a_national_grid() -> None:
    ground = measure(corners(LISBON, 20_000, 10_000), (800, 400), "EPSG:3763")
    assert ground and ground.north is not None
    assert ground.metres == pytest.approx(25, rel=0.002)
    assert not ground.varies
    # West of the central meridian of the grid, true north lies a little to the right.
    assert 0.3 < ground.north < 1


@pytest.mark.parametrize("turned", [30, -75, 180])
def test_north_follows_a_turned_raster(turned: float) -> None:
    straight = measure(corners(LISBON, 5000, 4000), (500, 400), "EPSG:3763")
    ground = measure(corners(LISBON, 5000, 4000, turned), (500, 400), "EPSG:3763")
    assert straight and straight.north is not None
    assert ground and ground.north is not None
    difference = (ground.north - straight.north - turned) % 360
    assert min(difference, 360 - difference) < 0.1


def test_a_raster_stored_upside_down_has_north_at_the_bottom() -> None:
    a, b, c, d = corners(LISBON, 5000, 4000)
    ground = measure([d, c, b, a], (500, 400), "EPSG:3763")
    assert ground and ground.north is not None
    assert abs(ground.north) > 179


def test_degrees_are_measured_where_they_are() -> None:
    # At 60 degrees north, a degree of longitude is half as long as at the equator.
    for lat, metres in ((0.0, 111_320), (60.0, 55_800)):
        ground = measure(corners((10, lat + 0.5), 1, 1), (100, 100), "EPSG:4326")
        assert ground and ground.metres == pytest.approx(metres / 100, rel=0.01)
        assert ground.north == pytest.approx(0, abs=0.01)
    world = measure(corners((-180, 80), 360, 160), (900, 400), "EPSG:4326")
    assert world and world.varies


def test_without_a_position_nothing_is_measured() -> None:
    square = corners(LISBON, 10, 10)
    local = 'LOCAL_CS["site",UNIT["metre",1]]'
    for points, crs in ((square, None), (square, local), ([], "EPSG:3763")):
        assert measure(points, (10, 10), crs) is None


def test_places_come_back_from_the_globe() -> None:
    square = corners(LISBON, 1000, 1000)
    reference = ref("EPSG:3763")
    assert reference and place(square, "EPSG:3763").status == "placed"
    back = from_globe(to_globe(square, reference), "EPSG:3763")
    assert np.allclose(back, square, atol=0.01)


@pytest.mark.parametrize(
    ("longest", "metres", "labels"),
    [
        (7300, 5000, ["0", "5 km"]),
        (4999, 2000, ["0", "1", "2 km"]),
        (1000, 1000, ["0", "0.5", "1 km"]),
        (999, 500, ["0", "500 m"]),
        (3.4, 2, ["0", "1", "2 m"]),
        (0.3, 0.2, ["0", "10", "20 cm"]),
        (2_400_000, 2_000_000, ["0", "1,000", "2,000 km"]),
    ],
)
def test_the_bar_has_a_round_length(longest: float, metres: float, labels: list[str]) -> None:
    bar = choose_bar(longest)
    assert bar.metres == pytest.approx(metres)
    assert [text for _, text in bar.labels] == labels


def draw(size: tuple[int, int], longer: int, layout: Layout, ground: Ground | None) -> Image.Image:
    return compose(Image.new("RGBA", size, (120, 160, 90, 255)), longer, layout, ground, resized)


def test_the_bar_is_as_long_as_it_says() -> None:
    page = draw((800, 600), 2000, Layout(scale_bar=True), Ground(25, 0, varies=False))
    pixels = np.asarray(page)
    map_rows, map_columns = np.nonzero((pixels == (120, 160, 90, 255)).all(axis=2))
    map_width = map_columns.max() - map_columns.min() + 1
    ink = (pixels == INK).all(axis=2)
    below = ink[map_rows.max() + 5 :]
    outline = next(row for row in below if row.any())  # the upper edge of the bar
    columns = np.nonzero(outline)[0]
    metres = (columns.max() - columns.min()) * 25 * 800 / map_width
    assert metres == pytest.approx(5000, rel=0.01)


@pytest.mark.parametrize("size", [(800, 600), (600, 800), (30, 900), (900, 30), (1, 1)])
@pytest.mark.parametrize("longer", [50, 333, 1600])
def test_the_longer_side_is_exact_and_the_map_keeps_its_shape(
    size: tuple[int, int], longer: int
) -> None:
    everything = Layout("A title of some length", True, True, "ETRS89 / Portugal TM06 (EPSG:3763)")
    page = draw(size, longer, everything, Ground(1, 12, varies=True))
    assert max(page.size) == longer
    if longer == 1600 and min(size) > 100:
        green = (np.asarray(page) == (120, 160, 90, 255)).all(axis=2)
        rows, columns = np.nonzero(green)
        shape = (columns.max() - columns.min()) / (rows.max() - rows.min())
        assert shape == pytest.approx(size[0] / size[1], rel=0.01)


def test_the_arrow_points_north() -> None:
    def arrow(north: float) -> Any:
        page = Image.new("RGBA", (200, 200), "white")
        draw_arrow(page, (0, 0), 200, north)
        return np.asarray(page.convert("L"), dtype=float)

    upright = arrow(0)
    assert np.array_equal(upright, arrow(0.2))  # too little to see, so it is drawn upright
    # A quarter turn clockwise brings the tail to the left. The letter stays upright.
    turned, expected = arrow(90)[:, :120], np.rot90(upright, -1)[:, :120]
    mirrored = np.rot90(upright, 1)[:, :120]
    assert np.abs(turned - expected).mean() < 3
    assert np.abs(turned - mirrored).mean() > 12


def test_long_titles_are_broken_and_cut() -> None:
    font = load(PLAIN[:1], 20)
    assert wrap("", font, 100, 2) == []
    lines = wrap("one two three four five six seven eight nine ten eleven twelve", font, 160, 2)
    assert len(lines) == 2
    assert lines[1].endswith("…")
    assert all(font.getlength(line) <= 160 for line in lines)
    (long,) = wrap("x" * 500, font, 160, 1)
    assert long.endswith("…")
    assert font.getlength(long) <= 160


@on_linux
def test_other_scripts_get_a_font_of_the_system() -> None:
    def name(text: str) -> str:
        return str(load(PLAIN, 20, text).getname()[0])  # type: ignore[union-attr]

    assert name("Estradas é São") == "Selawik"
    assert name("Москва, Αθήνα") == "Liberation Sans"
    if (found := fonts.of_the_system("地图")) and "CJK" in found.name:
        assert name("地图") == found.name


@on_windows
def test_a_title_in_another_script_gets_a_font_that_has_it() -> None:
    names = ("segoeui.ttf", "msyh.ttc")
    assert load(names, 20, "Estradas é São").getname()[0] == "Segoe UI"  # type: ignore[union-attr]
    if load(("msyh.ttc",), 20).getname()[0] == "Microsoft YaHei":  # type: ignore[union-attr]
        chosen = load(names, 20, "地图").getname()[0]  # type: ignore[union-attr]
        assert chosen == "Microsoft YaHei"
