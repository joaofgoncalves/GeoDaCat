from uuid import uuid4

import pytest

from geodacat.composer import suggest, templates
from geodacat.composer.legends import CORINE, WORLDCOVER, official
from geodacat.preview.view import INDICES


@pytest.mark.parametrize(
    ("name", "ramp"),
    [
        ("DEM", "land"),
        ("slope", "Purples"),
        ("aspect", "romaO"),
        ("change", "vik"),
        ("residual", "vik"),
        ("temperature", "Temperature"),
        ("rainfall", "Blues"),
        ("water_depth", "Blues"),
        ("unknown", "viridis"),
    ],
)
def test_first_look(name: str, ramp: str) -> None:
    assert suggest.raster(name, -2, 7).ramp == ramp


def test_ranges_and_meanings() -> None:
    for index, _, ramp, limits in INDICES:
        assert suggest.raster(index, 0, 1) == suggest.Choice(ramp, limits=limits)
    assert suggest.raster("DEM slope", 1, 22).limits == (0, 22)
    assert suggest.raster("aspect", 90, 180).limits == (0, 360)
    assert suggest.raster("difference", 1, 8) == suggest.Choice("vik", limits=(-8, 8), middle=0)
    assert suggest.raster("scene", 0, 1, rgb=True).mode == "rgb"
    assert suggest.raster("x", 0, 1, elevation=True).mode == "relief"
    assert suggest.raster("DEM", 0, 1, table=True).mode == "classes"
    assert suggest.raster("x", 0, 1, few=True).mode == "classes"
    assert official([111, 312, 523]) == CORINE and len(CORINE) == 44
    assert official([10, 20, 95]) == WORLDCOVER and len(WORLDCOVER) == 11
    assert not official([10, 111])


def test_points_above_lines_and_light_areas() -> None:
    rows = [
        dict(kind="vector", geometry_type=name, name=name, uid=str(uuid4()))
        for name in ("Polygon", "Line String", "Point")
        for _ in range(10)
    ]
    layers = templates.layers_for(rows, set(), set())
    assert [layer.name for layer in layers[::10]] == ["Point", "Line String", "Polygon"]
    assert len({layer.style.line.colour for layer in layers}) == 30
    assert all(layer.style.area.fill != layer.style.area.outline.colour for layer in layers)
