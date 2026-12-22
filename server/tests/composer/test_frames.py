"""The coordinate system, scale and north of a map."""

import math

import numpy as np
import pytest
from pyproj import Transformer

from geodacat.composer import frames
from geodacat.composer.frames import Frame
from geodacat.geometry import GEOD, around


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


@pytest.mark.parametrize(
    ("boxes", "expected"),
    [
        ([(177, -19, 180, -16), (-180, -18, -178, -15)], (177, -19, -178, -15)),  # Fiji
        ([(-9, 37, -6, 42), (130, 30, 140, 40)], (-9, 30, 140, 42)),
        ([(-180, 50, -65, 70), (172, 51, 180, 53)], (172, 50, -65, 70)),  # with the Aleutians
        ([(-180, -90, 180, 90)], (-180, -90, 180, 90)),
        ([(-10, 0, 170, 5), (0, 0, 1, 1)], (-10, 0, 170, 5)),
    ],
)
def test_areas_are_as_narrow_as_the_earth_allows(
    boxes: list[frames.Bounds], expected: frames.Bounds
) -> None:
    assert around(np.array(boxes)) == expected


@pytest.mark.parametrize("crs", [None, "EPSG:4326"])
def test_a_map_across_the_antimeridian(crs: str | None) -> None:
    area = (177.0, -19.0, -178.0, -16.0)
    centre, width = frames.middle_of(area)
    assert centre == (179.5, -17.5) and 500 < width < 560
    crs = crs or frames.automatic(centre, width, [])
    found, scale = frames.fit(area, crs, 200, 150)
    assert abs(found[0] - 179.5) < 0.2 and scale <= 5_000_000


@pytest.mark.parametrize("lat", [0.0, 45.0, 60.0])
def test_a_scale_bar_is_true_where_a_projection_stretches(lat: float) -> None:
    frame = Frame(frames.WORLD, (0.0, lat), 50_000_000, 200, 150)
    west, _, _, _ = frame.bounds
    y = frame.middle[1]
    ends = Transformer.from_crs(frame.crs, "EPSG:4326", always_xy=True).transform(
        [frame.middle[0], frame.middle[0] + 10 * frame.unit[0]], [y, y]
    )
    real = GEOD.inv(ends[0][0], ends[1][0], ends[0][1], ends[1][1])[2]
    assert 10 * frame.across == pytest.approx(real, rel=0.01)
    assert west < 0


@pytest.mark.parametrize(
    ("crs", "centre", "scale"),
    [("EPSG:32629", (-8.4, 41.5), 25_000), ("EPSG:3857", (10.0, 60.0), 5e6),
     ("EPSG:8857", (20.0, 10.0), 2e8), ("EPSG:4326", (20.0, 50.0), 1e7)],
)  # fmt: skip
def test_places_around_say_where_the_map_goes(
    crs: str, centre: tuple[float, float], scale: float
) -> None:
    frame = Frame(crs, centre, scale, 180, 120)
    places = np.array([one or (math.nan,) * 4 for one in frame.places()], dtype=np.float64).reshape(
        frames.NET, frames.NET, 4
    )
    middle = frames.NET // 2
    assert places[middle, middle] == pytest.approx((*centre, 1, 1))
    # One step to the right is a twelfth of two widths of the map.
    lon, lat, wider, higher = places[middle - 1, middle + 1]
    there = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
    assert frame.to_page(np.array([there]))[0] == pytest.approx((90 + 30, 60 - 20), abs=0.01)
    moved = Frame(crs, (lon, lat), scale, 180, 120)
    assert (wider, higher) == pytest.approx(
        (moved.unit[0] / frame.unit[0], moved.unit[1] / frame.unit[1]), rel=1e-4
    )


def test_places_end_where_the_earth_does() -> None:
    places = Frame("EPSG:4326", (0, 80), 5e7, 180, 120).places()
    assert places[0] is None and places[-1] is not None
