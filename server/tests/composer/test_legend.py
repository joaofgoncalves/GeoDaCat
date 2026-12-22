from uuid import uuid4

import numpy as np
import pytest

from geodacat.composer import draw, legend, pages, rasters
from geodacat.composer import model as m
from geodacat.composer.legend import said


def test_classes_follow_the_style_and_keep_overrides_by_value() -> None:
    key = m.Legend(id="key")
    classes = [
        m.Category(value=name, name=name, colour=colour)
        for name, colour in (("Trees", "#188a44"), ("Sand", "#ba9c52"))
    ]
    by = m.Classification(field="use", classes=classes)
    layer = m.VectorLayer(id="l", dataset=uuid4(), geometry="area", style=m.VectorStyle(by=by))
    rows = legend.entries([layer], key)
    assert [r.colour for r in rows] == [None, "#188a44", "#ba9c52"]
    key.entries = [m.LegendEntry(key=rows[2].key, name="Dunes"), m.LegendEntry(key=rows[1].key)]
    classes[1].colour = "#aabbcc"
    classes[0].visible = False
    assert [(r.name, r.colour) for r in legend.entries([layer], key)] == [
        ("l", None),
        ("Dunes", "#aabbcc"),
    ]
    classes[0].visible = True
    assert [r.name for r in legend.entries([layer], key)] == ["l", "Dunes", "Trees"]
    key.entries[1].visible = False
    assert not legend.entries([layer], key)[2].visible
    key.columns = 2
    doc = m.MapDocument(layers=[layer], elements=[key])
    drawn = pages.layout(doc, []).drawn["key"]
    assert "<svg" in drawn.svg()
    layer.in_legend = False
    assert not pages.layout(doc, []).drawn
    layer.in_legend = True
    layer.visible = False
    assert not legend.entries([layer], key)


@pytest.mark.parametrize("vertical", [True, False])
@pytest.mark.parametrize("reverse", [True, False])
def test_ramp_pixels_match_the_map(vertical: bool, reverse: bool) -> None:
    style = m.RasterStyle(mode="steps", ranges=[(-4, 6)], middle=0, reverse=reverse, ramp="vik")
    layer = m.RasterLayer(id="a", name="Difference", dataset=uuid4(), style=style)
    key = m.Legend(id="key", vertical=vertical)
    picture = pages.layout(m.MapDocument(layers=[layer], elements=[key]), []).drawn["key"]
    assert "<image" in picture.svg()
    page = np.vstack(list(draw.strips(picture.paint, picture.width, picture.height, 254)))
    assert (picture.height > picture.width) == vertical
    for v in (-3, 0, 5):
        distance = (v + 4) / 10
        length = 8 * draw.POINT * 13
        x, y = (
            (5, 9 + 4 * draw.POINT + (1 - distance) * length)
            if vertical
            else (3 + distance * length, 11)
        )
        expected = rasters.colour(style, np.array([[v]]))[0, 0]
        assert np.array_equal(page[round(10 * y), round(10 * x), :3], expected)


def test_raster_classes_are_live() -> None:
    key = m.Legend(id="key")
    first = m.Swatch(value=10, name="Tree cover", colour="#006400")
    style = m.RasterStyle(mode="classes", classes=[first])
    layer = m.RasterLayer(id="l", dataset=uuid4(), style=style)
    assert legend.entries([layer], key)[1].name == "Tree cover"
    first.name = "Trees"
    assert legend.entries([layer], key)[1].name == "Trees"
    first.visible = False
    assert not legend.entries([layer], key)


@pytest.mark.parametrize(
    ("value", "span", "text"),
    [(32.1052, 396.95, "32"), (429.057, 396.95, "429"), (1234.6, 5000, "1\u2009235"),
     (0.1234, 0.9, "0.12"), (-0.0001, 0.9, "0"), (2.5, 5, "2.5"), (3, 5, "3"), (7, 0, "7")],
)  # fmt: skip
def test_numbers_are_as_exact_as_their_range(value: float, span: float, text: str) -> None:
    assert legend.said(value, span) == text


def test_numbers_of_steps_are_written_out() -> None:
    assert said(3_703_704.2, 1e5) == "3\u2009703\u2009704"
    assert [said(v, 0.05) for v in (0.5, 0.62)] == ["0.5", "0.62"]
