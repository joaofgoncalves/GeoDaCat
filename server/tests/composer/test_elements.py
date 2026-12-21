"""Title, scale bar, scale and north arrow, and their places on the page."""

import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from osgeo import ogr, osr
from pyproj import Transformer

from geodacat.composer import draw, elements, pages, prepare
from geodacat.composer.frames import Frame
from geodacat.composer.model import Box, MapDocument, PageSetup, VectorLayer
from geodacat.composer.prepare import Order
from geodacat.composer.service import Prepared
from geodacat.geometry import GEOD

Array = NDArray[Any]
DPI = 254  # a pixel is a tenth of a millimetre


def document(**parts: Any) -> MapDocument:
    return MapDocument.model_validate(parts)


def frame_part(crs: str | None, centre: tuple[float, float], scale: float) -> dict[str, Any]:
    return {"id": "main", "box": {"anchor": "top-left", "width": 160, "height": 60},
            "centre": list(centre), "scale": scale, "crs": crs, "border": None}  # fmt: skip


def ten_km_east(centre: tuple[float, float], path: Path) -> None:
    """A layer with one way of 10 km, measured on the globe."""
    ds = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(str(path))
    system = osr.SpatialReference()
    system.ImportFromEPSG(4326)
    system.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    layer = ds.CreateLayer("way", system, ogr.wkbLineString)
    (x0, y0), (x1, y1) = [GEOD.fwd(*centre, turn, 5000)[:2] for turn in (270, 90)]
    feature = ogr.Feature(layer.GetLayerDefn())
    feature.SetGeometry(ogr.CreateGeometryFromWkt(f"LINESTRING ({x0} {y0}, {x1} {y1})"))
    layer.CreateFeature(feature)
    ds = layer = feature = None


@pytest.mark.parametrize(
    ("crs", "centre"),
    [("EPSG:32629", (-8.4, 41.5)), ("EPSG:3857", (-8.4, 41.5)), ("EPSG:3035", (25.0, 60.2)),
     (None, (25.0, 60.2))],
)  # fmt: skip
def test_ten_kilometres_on_the_map_are_ten_on_the_scale_bar(
    crs: str | None, centre: tuple[float, float], tmp_path: Path
) -> None:
    ten_km_east(centre, tmp_path / "way.shp")
    page = document(
        page={"width": 200, "height": 120, "margin": 10},
        layers=[{"id": "way", "kind": "vector", "dataset": "0193e7a0-0000-7000-8000-000000000001",
                 "style": {"line": {"colour": "#ff0000", "width": 0.3}}}],
        frames=[frame_part(crs, centre, 100_000)],
        elements=[{"id": "bar", "kind": "scale_bar", "frame": "main",
                   "box": {"anchor": "bottom-left", "width": 110}}],
    )  # fmt: skip
    found = pages.layout(page, [])
    frame = found.frames["main"]
    layer = page.layers[0]
    assert isinstance(layer, VectorLayer)
    ds = ogr.Open(str(tmp_path / "way.shp"))
    prepare.vector(ds.GetLayer(0), None, Order(frame, DPI), str(tmp_path / "way.npz"))
    ready = {"main": [(layer, Prepared("vector", tmp_path / "way.npz"))]}
    pixels = np.vstack(list(draw.strips(
        lambda sheet: pages.draw_page(sheet, page, found, ready), 200, 120, DPI)))  # fmt: skip

    red = (pixels[..., 0] > 200) & (pixels[..., 1] < 80)
    rows, columns = np.nonzero(red)
    way = (np.hypot(np.ptp(columns), np.ptp(rows)) + 1) / 10
    bar = found.placed["bar"]
    row = int((bar.y + elements.BAR / 2) * 10)
    dark = np.flatnonzero(pixels[row, :, 0] < 100)
    drawn = (dark.max() - dark.min() + 1) / 10 - elements.THIN
    assert drawn == pytest.approx(100, abs=0.2)
    assert way == pytest.approx(drawn, abs=0.6)  # Lambert stretches east by up to 0.5 %


def test_the_scale_is_written_in_groups() -> None:
    page = document(frames=[frame_part("EPSG:3763", (-8.4, 41.5), 25_000)],
                    elements=[{"id": "s", "kind": "scale", "frame": "main"}])  # fmt: skip
    found = pages.layout(page, [])
    assert "s" in found.drawn
    assert elements.grouped(25_000) == "25\u2009000"


def test_a_title_wraps_inside_its_box_and_an_empty_one_is_left_out() -> None:
    long = "Areas of flooding along the river in the winter of the year two thousand"
    page = document(elements=[
        {"id": "t", "kind": "title", "text": long, "size": 14, "box": {"width": 60}},
        {"id": "empty", "kind": "text", "text": "  "},
        {"id": "hidden", "kind": "text", "text": "x", "visible": False},
    ])  # fmt: skip
    found = pages.layout(page, [])
    assert set(found.drawn) == {"t"}
    title = found.drawn["t"]
    assert title.width == 60
    assert title.height == pytest.approx(3 * 14 * draw.POINT * elements.LINE, rel=0.4)


def test_an_element_looks_the_same_alone_and_on_the_page() -> None:
    page = document(
        page={"width": 120, "height": 80, "margin": 5},
        frames=[frame_part("EPSG:3035", (25.0, 60.2), 100_000) | {"box": {
            "anchor": "top-left", "width": 60, "height": 40}}],
        elements=[
            {"id": "t", "kind": "title", "text": "Flood ãç Αθήνα", "size": 12, "bold": True},
            {"id": "n", "kind": "north_arrow", "frame": "main", "box": {"anchor": "right"}},
            {"id": "b", "kind": "scale_bar", "frame": "main", "box": {"anchor": "bottom-right"}},
        ],
    )  # fmt: skip
    found = pages.layout(page, [])
    whole = np.vstack(list(draw.strips(
        lambda sheet: pages.draw_page(sheet, page, found, {}), 120, 80, DPI)))  # fmt: skip
    for key, picture in found.drawn.items():
        where = found.placed[key]

        def alone(
            sheet: draw.Sheet, picture: elements.Drawn = picture, where: pages.Placed = where
        ) -> None:
            sheet.pen.translate(where.x, where.y)
            picture.paint(sheet)

        single = np.vstack(list(draw.strips(alone, 120, 80, DPI)))
        x, y = int(where.x * 10), int(where.y * 10)
        part = (slice(y, y + int(where.height * 10)), slice(x, x + int(where.width * 10)))
        assert np.abs(single[part].astype(int) - whole[part].astype(int)).max() <= 1, key
        svg = picture.svg()
        stated = re.search(r'<svg [^>]*width="([\d.]+)"', svg)
        assert stated and float(stated[1]) == pytest.approx(picture.width / draw.POINT, abs=0.01)


def test_the_north_arrow_turns_with_the_map() -> None:
    page = document(frames=[frame_part("EPSG:3035", (25.0, 60.2), 100_000)],
                    elements=[{"id": "n", "kind": "north_arrow", "frame": "main"}])  # fmt: skip
    straight = document(frames=[frame_part("EPSG:32629", (-9.0, 41.0), 100_000)],
                        elements=[{"id": "n", "kind": "north_arrow", "frame": "main"}])  # fmt: skip

    def tip(doc: MapDocument) -> float:
        """The column of the highest dark pixel, against the middle of the arrow."""
        found = pages.layout(doc, [])
        picture = found.drawn["n"]
        pixels = np.vstack(list(draw.strips(picture.paint, picture.width, picture.height, DPI)))
        needle = pixels[int(picture.height * 2.5) :, :, 0] < 100  # below the letter
        rows, columns = np.nonzero(needle)
        return float(columns[rows == rows.min()].mean() / 10 - picture.width / 2)

    assert abs(tip(straight)) < 0.2
    assert tip(page) < -0.5  # north lies to the left there, by about 13°


ANCHORS: list[tuple[str, tuple[float, float]]] = [
    ("top-left", (13, 14)), ("top", (98, 14)), ("top-right", (177, 14)),
    ("left", (13, 74)), ("middle", (98, 74)), ("right", (177, 74)),
    ("bottom-left", (13, 126)), ("bottom", (98, 126)), ("bottom-right", (177, 126)),
]  # fmt: skip


@pytest.mark.parametrize(("anchor", "corner"), ANCHORS)
def test_offsets_lead_towards_the_middle_and_from_it_right_and_down(
    anchor: str, corner: tuple[float, float]
) -> None:
    page = PageSetup(width=200, height=160, margin=10)
    box = Box.model_validate({"anchor": anchor, "dx": 3, "dy": 4})
    placed = pages.place(box, 10, 20, page)
    assert (placed.x, placed.y) == pytest.approx(corner)


def test_an_element_keeps_its_corner_when_the_page_grows() -> None:
    box = Box.model_validate({"anchor": "bottom-right", "dx": 5, "dy": 5})
    a4 = pages.place(box, 30, 20, PageSetup(width=297, height=210))
    a3 = pages.place(box, 30, 20, PageSetup(width=420, height=297))
    assert (297 - a4.x, 210 - a4.y) == (420 - a3.x, 297 - a3.y)


def test_maps_choose_their_system_from_the_layers() -> None:
    page = document(frames=[frame_part(None, (-8.4, 41.5), 25_000)])
    assert pages.layout(page, ["EPSG:3763"]).frames["main"].crs == "EPSG:3763"
    assert pages.layout(page, []).frames["main"].crs == "EPSG:32629"
    lon, lat = Transformer.from_crs("EPSG:32629", "EPSG:4326", always_xy=True).transform(
        *pages.layout(page, []).frames["main"].middle
    )
    assert (lon, lat) == pytest.approx((-8.4, 41.5))


def test_a_frame_of_known_size(tmp_path: Path) -> None:
    frame = Frame("EPSG:3763", (-8.4, 41.5), 25_000, 50, 30)
    assert frame.width == 50


def test_private_fonts_are_embedded_and_placeholders_update() -> None:
    from datetime import date

    from geodacat.composer import model, store

    info = store.Details("Valley", "Survey")
    item = model.TextElement(id="caption", text="{name} {date} {scale} {crs} {sources}")
    frame = Frame("EPSG:4326", (0, 0), 25000, 40, 40)
    caption = elements.expanded(item, {"main": frame}, info)
    assert caption == f"Valley {date.today().isoformat()} 1 : 25\u2009000 WGS 84 Survey"

    def page(sheet: draw.Sheet) -> None:
        for i, font in enumerate(["IBM Plex Serif", "IBM Plex Mono", "IBM Plex Sans Condensed"]):
            sheet.text(2, 10 + i * 10, caption, draw.Lettering(font=font))

    made = draw.pdf(page, 140, 60)
    for name in (b"IBMPlexSerif", b"IBMPlexMono", b"IBMPlexSansCond"):
        assert name in made
