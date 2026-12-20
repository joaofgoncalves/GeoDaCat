"""The coordinate system, scale and north of a map."""

import math

import numpy as np
import pytest
from pyproj import Transformer

from geodacat.composer import frames
from geodacat.composer.frames import Frame
from geodacat.geometry import GEOD


@pytest.mark.parametrize(
    ("wanted", "found"),
    [(1, 1), (23_817, 25_000), (25_000, 25_000), (80_001, 100_000), (1_234_567, 1_250_000),
     (2_900, 3_000), (7_000, 7_500)],
)  # fmt: skip
def test_scales_are_round(wanted: float, found: float) -> None:
    assert frames.nice_scale(wanted) == found


@pytest.mark.parametrize(
    ("centre", "width", "systems", "expected"),
    [
        ((-8.4, 41.5), 20, ["EPSG:3763"], "EPSG:3763"),  # the system of the data
        ((-8.4, 41.5), 20, ["EPSG:4326", "EPSG:3763"], "EPSG:3763"),  # degrees do not count
        ((-8.4, 41.5), 20, ["EPSG:27700"], "EPSG:32629"),  # made for Britain
        ((-8.4, 41.5), 20, [], "EPSG:32629"),
        ((151.2, -33.9), 50, [], "EPSG:32756"),  # south of the equator
        ((15.0, 50.0), 3000, [], "+proj=laea +lat_0=50 +lon_0=15 +datum=WGS84 +units=m +no_defs"),
        ((0.0, 0.0), 30_000, [], "EPSG:8857"),
    ],
)
def test_a_map_chooses_a_fitting_system(
    centre: tuple[float, float], width: float, systems: list[str], expected: str
) -> None:
    assert frames.automatic(centre, width, systems) == expected


def test_systems_have_names_for_people() -> None:
    assert "Portugal TM06" in frames.name_of("EPSG:3763")
    assert frames.name_of(frames.automatic((15.0, -50.0), 3000, [])) == (
        "Equal area around 50° S, 15° E"
    )


@pytest.mark.parametrize("crs", ["EPSG:3763", "EPSG:3857", "EPSG:4326"])
def test_a_map_is_fitted_to_an_area_with_some_room(crs: str) -> None:
    area = (-9.5, 38.6, -9.0, 38.9)
    centre, scale = frames.fit(area, crs, 200, 150)
    assert scale == frames.nice_scale(scale)
    frame = Frame(crs, centre, scale, 200, 150)
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    corners = np.column_stack(to_map.transform([-9.5, -9.0, -9.0, -9.5], [38.6, 38.6, 38.9, 38.9]))
    places = frame.to_page(corners)
    assert places.min() > 0 and places[:, 0].max() < 200 and places[:, 1].max() < 150
    smaller = Frame(crs, centre, scale / 1.6, 200, 150).to_page(corners)
    assert smaller.min() < 0 or smaller[:, 0].max() > 200 or smaller[:, 1].max() > 150


def page_angle_of_north(frame: Frame) -> float:
    """Measured directly: a short way north from the centre, on the page."""
    lon, lat = frame.centre
    north = GEOD.fwd(lon, lat, 0, 500)[:2]
    to_map = Transformer.from_crs("EPSG:4326", frame.crs, always_xy=True)
    ends = frame.to_page(np.column_stack(to_map.transform([lon, north[0]], [lat, north[1]])))
    (x0, y0), (x1, y1) = ends
    return math.degrees(math.atan2(x1 - x0, y0 - y1))


@pytest.mark.parametrize(
    ("crs", "centre", "turned"),
    [("EPSG:32629", (-9.0, 41.0), False), ("EPSG:3035", (25.0, 60.2), True),
     ("EPSG:3857", (25.0, 60.2), False), ("EPSG:32629", (-6.0, 60.0), True)],
)  # fmt: skip
def test_north_follows_the_projection(crs: str, centre: tuple[float, float], turned: bool) -> None:
    frame = Frame(crs, centre, 100_000, 100, 80)
    north = frame.north()
    assert north is not None
    assert north == pytest.approx(page_angle_of_north(frame), abs=0.2)
    assert (abs(north) > 2) is turned


def test_large_maps_say_that_their_scale_varies() -> None:
    assert Frame("EPSG:8857", (0, 0), 100_000_000, 300, 150).varies()
    assert not Frame("EPSG:3763", (-8.4, 41.5), 25_000, 200, 150).varies()
