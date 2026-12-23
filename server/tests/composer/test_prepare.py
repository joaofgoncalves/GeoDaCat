"""Layers made ready for a map: in the right place in every system, and safely."""

import sys
import time
from collections.abc import Iterator, Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

import fixtures
import numpy as np
import pytest
import shapely
from api_helpers import BASE, HOST, wait_until_idle
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from osgeo import gdal, ogr, osr
from pyproj import Transformer

from geodacat.api.app import create_app
from geodacat.composer import draw, paint, prepare
from geodacat.composer.frames import Frame
from geodacat.composer.model import (
    Category,
    Classification,
    RasterLayer,
    RasterStyle,
    Swatch,
    VectorStyle,
)
from geodacat.composer.prepare import Order
from geodacat.composer.service import Layers
from geodacat.config import Settings
from geodacat.preview.view import View

Array = NDArray[Any]
TROUBLED = (sys.executable, str(Path(__file__).parents[1] / "crawl/troubled_reader.py"))
CORNER = (-90000.0, -95000.0)  # EPSG:3763, near Lisbon
DPI = 254  # a pixel is a tenth of a millimetre


def block_raster() -> Any:
    """200 by 200 pixels of 10 m, empty but for a square of 20 pixels in the middle."""
    ds = gdal.GetDriverByName("MEM").Create("", 200, 200, 1, gdal.GDT_Byte)
    system = osr.SpatialReference()
    system.ImportFromEPSG(3763)
    ds.SetSpatialRef(system)
    ds.SetGeoTransform((CORNER[0], 10, 0, CORNER[1], 0, -10))
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(0)
    values = np.zeros((200, 200), np.uint8)
    values[90:110, 90:110] = 200
    band.WriteArray(values)
    return ds


def memory_layer(shapes: Sequence[str | None], epsg: int = 4326) -> tuple[Any, Any]:
    ds = ogr.GetDriverByName("Memory").CreateDataSource("")
    system = osr.SpatialReference()
    system.ImportFromEPSG(epsg)
    system.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)  # longitude first
    layer = ds.CreateLayer("shapes", system, ogr.wkbUnknown)
    layer.CreateField(ogr.FieldDefn("name", ogr.OFTString))
    for text in shapes:
        feature = ogr.Feature(layer.GetLayerDefn())
        if text:
            feature.SetGeometry(ogr.CreateGeometryFromWkt(text))
        feature.SetField("name", "x")
        layer.CreateFeature(feature)
    return ds, layer


MIDDLE = Transformer.from_crs("EPSG:3763", "EPSG:4326", always_xy=True).transform(
    CORNER[0] + 1000, CORNER[1] - 1000
)


@pytest.mark.parametrize("crs", ["EPSG:32629", "EPSG:3857", "EPSG:3035", "EPSG:4326"])
def test_raster_and_shapes_meet_in_every_system(crs: str, tmp_path: Path) -> None:
    order = Order(Frame(crs, MIDDLE, 10_000, 60, 50), DPI)
    view = View(block_raster(), "block", "EPSG:3763")
    assert prepare.raster(view, order, str(tmp_path / "r.npy")) == {
        "status": "read",
        "empty": False,
    }
    pixels = np.load(tmp_path / "r.npy")
    assert pixels.shape == (500, 600, 4)
    rows, columns = np.nonzero(pixels[..., 3])
    seen = np.array([columns.mean() + 0.5, rows.mean() + 0.5]) / 10

    _ds, layer = memory_layer([f"POINT ({MIDDLE[0]} {MIDDLE[1]})"])
    prepare.vector(layer, None, order, str(tmp_path / "v.npz"))
    shapes = paint.Shapes.load(tmp_path / "v.npz")
    assert np.abs(shapes.points.xy[0] - seen).max() < 0.1
    assert np.abs(seen - (30, 25)).max() < 0.1  # in the middle, where the map was centred
    assert len(rows) / 10_000 == pytest.approx(4, rel=0.05)  # 200 m are 20 mm: 4 cm²


def test_large_rasters_are_made_in_strips_that_fit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = View(block_raster(), "block", "EPSG:3763")
    order = Order(Frame("EPSG:32629", MIDDLE, 10_000, 30, 30), DPI)
    prepare.raster(view, order, str(tmp_path / "whole.npy"))
    monkeypatch.setattr(prepare, "ROWS", 7)
    prepare.raster(view, order, str(tmp_path / "strips.npy"))
    assert np.array_equal(np.load(tmp_path / "whole.npy"), np.load(tmp_path / "strips.npy"))


def test_a_raster_beside_the_map_leaves_nothing(tmp_path: Path) -> None:
    view = View(block_raster(), "block", "EPSG:3763")
    far = Order(Frame("EPSG:3763", (-8.0, 40.0), 10_000, 30, 30), DPI)
    assert prepare.raster(view, far, str(tmp_path / "r.npy")) == {"status": "read", "empty": True}
    assert not (tmp_path / "r.npy").exists()


def test_every_kind_of_shape_arrives(tmp_path: Path) -> None:
    x, y = MIDDLE
    d = 0.002
    _ds, layer = memory_layer([
        f"POLYGON (({x-d} {y-d}, {x+d} {y-d}, {x+d} {y+d}, {x-d} {y+d}, {x-d} {y-d}),"
        f" ({x-d/2} {y-d/2}, {x+d/2} {y-d/2}, {x+d/2} {y+d/2}, {x-d/2} {y-d/2}))",
        f"LINESTRING ({x-d} {y}, {x+d} {y})",
        f"MULTIPOINT ({x} {y}, {x+d} {y+d})",
        f"GEOMETRYCOLLECTION (POINT ({x} {y}), LINESTRING ({x} {y}, {x} {y+d}))",
        f"CIRCULARSTRING ({x-d} {y}, {x} {y+d}, {x+d} {y})",
        f"POINT Z ({x} {y} 100)",
        None,
        f"POINT ({x+5} {y})",  # far outside
    ])  # fmt: skip
    order = Order(Frame("EPSG:3763", MIDDLE, 10_000, 60, 50), DPI)
    answer = prepare.vector(layer, None, order, str(tmp_path / "v.npz"))
    assert answer == {"status": "read", "count": 6, "partial": False}
    shapes = paint.Shapes.load(tmp_path / "v.npz")
    assert shapes.areas.fids.tolist() == [0]
    assert [len(rings) for rings in shapes.areas.each()] == [2]  # with its hole
    assert shapes.lines.fids.tolist() == [1, 3, 4]
    assert len(next(iter(shapes.lines.each()))[0]) == 2
    assert len(list(shapes.lines.each())[2][0]) > 10  # the curve became many short lines
    assert shapes.points.fids.tolist() == [2, 3, 5]
    assert [len(points) for points in shapes.points.each()] == [2, 1, 1]
    assert np.abs(shapes.points.xy[0] - (30, 25)).max() < 0.05


def test_a_draft_that_holds_everything_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ds, layer = memory_layer(squares(30))
    monkeypatch.setattr(prepare, "DRAFT_SHAPES", 30)
    monkeypatch.setattr(prepare, "BATCH", 7)
    frame = Frame("EPSG:3763", MIDDLE, 100_000, 200, 200)
    assert (
        prepare.vector(layer, None, Order(frame, 96), str(tmp_path / "a.npz"))["partial"] is False
    )
    monkeypatch.setattr(prepare, "DRAFT_SHAPES", 29)
    answer = prepare.vector(layer, None, Order(frame, 96), str(tmp_path / "b.npz"))
    assert (answer["count"], answer["partial"]) == (29, True)


def test_a_layer_without_a_place_says_so(tmp_path: Path) -> None:
    ds = ogr.GetDriverByName("Memory").CreateDataSource("")
    layer = ds.CreateLayer("nowhere", None, ogr.wkbPoint)
    order = Order(Frame("EPSG:3763", MIDDLE, 10_000, 60, 50), DPI)
    with pytest.raises(prepare.NotDrawable, match="does not know where"):
        prepare.vector(layer, None, order, str(tmp_path / "v.npz"))
    prepare.vector(layer, "EPSG:3763", order, str(tmp_path / "v.npz"))  # the catalogue knows


def squares(count: int) -> list[str]:
    x, y = MIDDLE
    side, columns = 0.0003, int(count**0.5) + 1
    start = columns * side * 1.5 / 2
    found = []
    for i in range(count):
        left = x - start + (i % columns) * side * 1.5
        bottom = y - start + (i // columns) * side * 1.5
        found.append(f"POLYGON (({left} {bottom}, {left + side} {bottom}, {left + side} "
                     f"{bottom + side}, {left} {bottom + side}, {left} {bottom}))")  # fmt: skip
    return found


def many_squares(path: Path, count: int) -> None:
    """In one transaction, which makes it twenty times faster than one by one."""
    ds = gdal.GetDriverByName("GPKG").Create(str(path), 0, 0, 0, gdal.GDT_Unknown)
    system = osr.SpatialReference()
    system.ImportFromEPSG(4326)
    layer = ds.CreateLayer("many", system, ogr.wkbPolygon)
    ds.StartTransaction()
    for text in squares(count):
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetGeometry(ogr.CreateGeometryFromWkt(text))
        layer.CreateFeature(feature)
    ds.CommitTransaction()
    ds = layer = feature = None


@pytest.mark.slow
def test_a_draft_of_many_areas_is_quick_and_says_what_it_left_out(tmp_path: Path) -> None:
    started = time.monotonic()
    many_squares(tmp_path / "many.gpkg", 100_500)
    pace = time.monotonic() - started  # of this computer, with all else that it does
    ds = gdal.OpenEx(str(tmp_path / "many.gpkg"), gdal.OF_VECTOR)
    frame = Frame("EPSG:3763", MIDDLE, 100_000, 200, 200)
    started = time.monotonic()
    draft = prepare.vector(ds.GetLayer(0), None, Order(frame, 96), str(tmp_path / "d.npz"))
    shapes = paint.Shapes.load(tmp_path / "d.npz")
    picture = draw.png(lambda sheet: paint.vector(sheet, shapes, VectorStyle()), 200, 200, 96)
    seconds = time.monotonic() - started
    assert picture and draft["partial"] and draft["count"] <= prepare.DRAFT_SHAPES
    assert len(shapes) == draft["count"]
    assert seconds < max(6, 4 * pace)  # about as long as writing them; seconds: measure_maps.py
    whole = prepare.vector(ds.GetLayer(0), None, Order(frame, 96, draft=False),
                           str(tmp_path / "w.npz"))  # fmt: skip
    assert (whole["count"], whole["partial"]) == (100_500, False)


# ---------- through reader processes ----------


@pytest.fixture
def scanned(tmp_path: Path) -> Iterator[tuple[TestClient, Path, dict[str, str]]]:
    data = tmp_path / "Dados"
    fixtures.write_raster(data / "relevo.tif")
    shapes = {"parcelas": ["POLYGON ((-87000 -100000, -86500 -100000, -86500 -100300, -87000 "
                           "-100000))"]}  # fmt: skip
    for name in ("parcelas", "crash_parcelas", "hang_parcelas"):
        fixtures.write_vector(data / f"{name}.gpkg", "GPKG", {name: shapes["parcelas"]})
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(data)}).json()["id"]
        wait_until_idle(client, source)
        items = client.post("/api/search", json={}).json()["items"]
        yield client, data, {item["name"]: item["uid"] for item in items}


def services(client: TestClient) -> Any:
    return client.app.state.services  # type: ignore[attr-defined]


def lisbon(dpi: float = 96, draft: bool = True) -> Order:
    lon, lat = Transformer.from_crs("EPSG:3763", "EPSG:4326", always_xy=True).transform(
        *fixtures.LISBON
    )
    return Order(Frame("EPSG:3857", (lon, lat), 25_000, 80, 60), dpi, draft=draft)


def test_a_bad_file_loses_only_its_own_layer(scanned: tuple[TestClient, Path, Any]) -> None:
    client, _, uids = scanned
    # Long enough to start a reader while all other tests run, short against hanging.
    layers = Layers(services(client).catalogue, command=TROUBLED, limit=20)
    try:
        crashed = layers.prepare(uids["crash_parcelas"], lisbon())
        hung = layers.prepare(uids["hang_parcelas"], lisbon())
        good = layers.prepare(uids["parcelas"], lisbon())
        assert good.problem is None and good.kind == "vector" and good.file
        assert len(paint.Shapes.load(good.file).areas) == 1
    finally:
        layers.stop()
    assert crashed.problem and "crashed" in crashed.problem
    assert hung.problem and "longer than 20" in hung.problem
    assert good.file and not good.file.exists()  # removed when the pool ends


def test_files_stay_as_they_are_and_answers_are_kept(scanned: tuple[TestClient, Path, Any]) -> None:
    client, data, uids = scanned
    layers = services(client).layers
    before = fixtures.snapshot(data)
    raster = layers.prepare(uids["relevo"], lisbon())
    vector = layers.prepare(uids["parcelas"], lisbon())
    assert fixtures.snapshot(data) == before
    assert raster.kind == "raster" and raster.file and raster.problem is None
    assert np.load(raster.file).shape == (227, 302, 4)
    assert np.load(raster.file)[..., 3].any()
    assert layers.prepare(uids["relevo"], lisbon()) is raster  # read once
    assert layers.prepare(uids["relevo"], lisbon(dpi=150)) is not raster
    assert layers.prepare(uids["parcelas"], lisbon(), still_wanted=lambda: False) is vector

    style = RasterStyle(ranges=[(0, 200)])
    layer = RasterLayer(id="test", dataset=uids["relevo"], style=style)
    raw = layers.prepare(uids["relevo"], lisbon(), layer=layer)
    assert raw.file and np.load(raw.file).dtype == np.float32
    style.ramp = "magma"
    style.reverse = True
    assert layers.prepare(uids["relevo"], lisbon(), layer=layer, still_wanted=lambda: False) is raw

    layers.close_idle()  # as after 20 seconds; Windows keeps open files from being replaced
    fixtures.write_raster(data / "relevo.tif", size=(40, 10))
    client.post(f"/api/sources/{client.get('/api/sources').json()[0]['id']}/scan")
    wait_until_idle(client, client.get("/api/sources").json()[0]["id"])
    again = layers.prepare(uids["relevo"], lisbon())
    assert again is not raster  # the file has changed
    gone = layers.prepare(uids["relevo"], lisbon(), still_wanted=lambda: False)
    assert gone is again


def test_footprints_come_from_the_catalogue(scanned: tuple[TestClient, Path, Any]) -> None:
    client, _, uids = scanned
    layers = services(client).layers
    found = layers.footprints([uids["relevo"], uids["parcelas"]], lisbon())
    assert found.file
    shapes = paint.Shapes.load(found.file)
    assert len(shapes.areas) == 2
    assert 0 < shapes.areas.xy[:, 0].min() < 80 and 0 < shapes.areas.xy[:, 1].min() < 60


def test_what_cannot_be_drawn_is_named(scanned: tuple[TestClient, Path, Any]) -> None:
    client, _, _ = scanned
    layers = services(client).layers
    answer = layers.prepare("0193e7a0-0000-7000-8000-000000000001", lisbon())
    assert answer.kind == "none" and answer.problem and "cannot be reached" in answer.problem


def test_styling_pixels() -> None:
    from geodacat.composer.rasters import rgba

    a = np.array([[[0.0, 1.0, 2.0, 3.0]], [[1, 1, 1, 0]]])
    style = RasterStyle(mode="steps", steps=2, ramp="grey", ranges=[(0, 2)])
    assert rgba(style, a, 1)[0, :, 0].tolist() == [0, 255, 255, 0]
    style.mode = "stretched"
    style.middle = 1
    style.reverse = True
    assert rgba(style, a, 1)[0, :, 0].tolist() == [255, 127, 0, 255]
    style.mode = "relief"
    assert rgba(style, a, 1)[0, :, 3].tolist() == [255, 255, 255, 0]
    style.mode = "classes"
    style.classes = [Swatch(value=1, name="Rock", colour="#ff0000", visible=False)]
    assert rgba(style, a, 1)[0, :, 3].tolist() == [255, 0, 255, 0]
    rgb = RasterStyle(mode="rgb", bands=[1, 2, 3], ranges=[(0, 2)] * 3)
    assert rgba(rgb, a[[0, 1, 0, 1]], 1)[0, 2].tolist() == [255, 127, 255, 255]
    index = RasterStyle(mode="index", bands=[1, 2], ranges=[(-1, 1)], ramp="grey")
    assert rgba(index, a[[0, 1, 1]], 1)[0, :, 0].tolist()[:2] == [0, 127]


def test_relief_agrees_across_strips() -> None:
    from geodacat.composer.rasters import rgba

    style = RasterStyle(mode="relief", ranges=[(0, 100)], ramp="land")
    heights = np.arange(100, dtype=np.float32).reshape(10, 10) ** 2 / 100
    a = np.stack([heights, np.ones_like(heights)])
    whole = rgba(style, a, 100)
    split = np.vstack([rgba(style, a[:, :6], 100)[:-1], rgba(style, a[:, 4:], 100)[1:]])
    assert np.array_equal(whole, split)


def test_classification_is_for_the_whole_column(scanned: tuple[TestClient, Path, Any]) -> None:
    from geodacat.composer.model import Classification, Labels, VectorLayer

    client, _, uids = scanned
    uid = uids["parcelas"]
    answer = client.get(f"/api/maps/classify/{uid}?field=nome&method=categories")
    assert answer.status_code == 200, answer.text
    by = Classification.model_validate(answer.json())
    layer = VectorLayer(
        id="parcels", dataset=uid, style=VectorStyle(by=by, labels=Labels(field="nome"))
    )
    layers = services(client).layers
    made = layers.prepare(uid, lisbon(), layer=layer)
    assert made.file, made.problem
    shapes = paint.Shapes.load(made.file)
    assert shapes.areas.labels == shapes.areas.values
    assert shapes.areas.values == [by.classes[0].value] == ["Região de Évora"]
    by.classes[0].colour = "#112233"
    assert layers.prepare(uid, lisbon(), layer=layer, still_wanted=lambda: False) is made
    draw.png(lambda sheet: paint.vector(sheet, shapes, layer.style), 80, 60, 96)


def test_categories_stay_with_their_values() -> None:
    from geodacat.composer.classify import classify
    from geodacat.extract.table import Table

    ds, layer = memory_layer(["POINT (0 0)"] * 18)
    for i, feature in enumerate(list(layer)):
        feature.SetField("name", str(i % 14))
        layer.SetFeature(feature)
    by = classify(Table(ds, layer), "name", "categories", 5)
    assert len(by.classes) == 12
    assert by.other and paint.class_of(by, "13") == by.other
    first = by.classes[0]
    saved = first.colour
    by.classes[1].visible = False
    by.classes.reverse()
    assert paint.class_of(by, "0") == first and first.colour == saved


def test_breaks() -> None:
    from geodacat.composer.breaks import breaks

    assert breaks([1, 1, 2, 3, 200, 201], "natural", 2) == [3, 201]
    assert breaks([1, 1, 1, 2, 3, 4], "quantiles", 2) == [1, 4]
    assert breaks([0, 5, 20], "equal", 2) == [10, 20]
    assert breaks([1, 5, 12, 19], "round", 4) == [5, 10, 15, 19]
    assert len(breaks(list(range(6000)), "natural", 15)) == 9


def test_symbols_and_patterns() -> None:
    def page(sheet: draw.Sheet) -> None:
        for i, name in enumerate(
            ("circle", "square", "diamond", "triangle", "star", "hexagon", "plus", "cross")
        ):
            sheet.marks(np.array([[5 + 10 * i, 5]]), name, 6, "#ff0000", draw.Line())
        for i, pattern in enumerate(("dots", "diagonal", "crosshatch")):
            ring = np.array([[0, 10], [20, 10], [20, 25], [0, 25]]) + np.array([25 * i, 0])
            sheet.areas([[ring]], None, draw.Line(), pattern)

    assert draw.png(page, 80, 30, 96)
    assert draw.pdf(page, 80, 30, "Test")


def test_class_look_uses_official_values_and_preserves_a_file_table() -> None:
    from geodacat.composer.suggest import first

    ds = block_raster()
    band = ds.GetRasterBand(1)
    band.WriteArray(np.where(np.indices((200, 200))[0] < 100, 10, 80).astype(np.uint8))
    view = View(ds, "WorldCover", "EPSG:3763")
    style = first(view, "WorldCover")
    assert style and style.mode == "classes"
    assert [s.name for s in style.classes] == ["Tree cover", "Permanent water bodies"]
    assert first(view, "", 1) == style
    table = gdal.ColorTable()
    table.SetColorEntry(10, (1, 2, 3, 255))
    table.SetColorEntry(80, (4, 5, 6, 0))
    band.SetColorTable(table)
    custom = first(view, "", 1)
    assert custom and custom.classes[0].colour == "#010203" and not custom.classes[1].visible


def test_parallel_panels_share_the_prepared_file_and_unknown_crs_is_explained(
    scanned: tuple[TestClient, Path, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace

    from geodacat.crawl import jobs

    client, _, uids = scanned
    layers = services(client).layers
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda uid: layers.prepare(uid, lisbon()), [uids["relevo"]] * 2)
    assert a.file and a is b
    find = jobs.find_drawing

    def unknown(*args: Any) -> jobs.DrawJob | None:
        job = find(*args)
        return replace(job, crs=None) if job else None

    monkeypatch.setattr(jobs, "find_drawing", unknown)
    for name in ("relevo", "parcelas"):
        assert "coordinate system" in layers.prepare(uids[name], lisbon()).problem


def share_of_page(crs: str, centre: tuple[float, float], scale: float, out: Path) -> float:
    """How much of a map is sea, in a world whose only land lies around Portugal."""
    order = Order(Frame(crs, centre, scale, 100, 80), 96)
    land = "-9.2 36.9, -6.5 36.9, -6.5 42, -9.2 42, -9.2 36.9"
    world = "-180 -89, 180 -89, 180 89, -180 89, -180 -89"
    _ds, layer = memory_layer([f"POLYGON (({world}), ({land}))"])
    assert prepare.vector(layer, None, order, str(out))["count"] == 1
    page = shapely.box(0, 0, 100, 80)
    with np.load(out) as data:
        starts = data["area_starts"]
        rings = [
            shapely.Polygon(data["area_xy"][a:b]) for a, b in pairwise(starts.tolist()) if b - a > 3
        ]
    sea = rings[0]
    for ring in rings[1:]:
        sea = sea.symmetric_difference(ring)
    return float(sea.intersection(page).area / page.area)


@pytest.mark.parametrize("crs", ["EPSG:3763", "EPSG:32629", "EPSG:3035", "EPSG:4326"])
def test_a_shape_around_the_world_on_a_map_of_a_region(crs: str, tmp_path: Path) -> None:
    centre = (-9.2, 39.0)
    plain = share_of_page("EPSG:3857", centre, 1_000_000, tmp_path / "plain.npz")
    assert 0.4 < plain < 0.6
    found = share_of_page(crs, centre, 1_000_000, tmp_path / "found.npz")
    assert found == pytest.approx(plain, abs=0.05)
    laea = "+proj=laea +lat_0=-25 +lon_0=134 +datum=WGS84 +units=m +no_defs"
    far = share_of_page(laea, (134.0, -25.0), 5_000_000, tmp_path / "far.npz")
    assert far == pytest.approx(1)


@pytest.mark.parametrize(
    "crs",
    ["EPSG:3460", "EPSG:32760", "EPSG:3832", "EPSG:4326",
     "+proj=laea +lat_0=-17 +lon_0=179 +datum=WGS84 +units=m +no_defs"],
)  # fmt: skip
@pytest.mark.parametrize("numbers", ["to 180", "to 360"])
def test_both_sides_of_the_antimeridian(crs: str, numbers: str, tmp_path: Path) -> None:
    lons = [177 + i / 8 for i in range(35)]
    if numbers == "to 180":
        lons = [(lon + 180) % 360 - 180 for lon in lons]
    across = "POLYGON ((178 -18, 181 -18, 181 -16, 178 -16, 178 -18))"
    if numbers == "to 180":
        across = (
            "MULTIPOLYGON (((178 -18, 180 -18, 180 -16, 178 -16, 178 -18)),"
            "((-180 -18, -179 -18, -179 -16, -180 -16, -180 -18)))"
        )
    _ds, layer = memory_layer([*(f"POINT ({lon} -17)" for lon in lons), across])
    order = Order(Frame(crs, (179.0, -17.0), 5_000_000, 180, 120), 96)
    assert prepare.vector(layer, None, order, str(tmp_path / "v.npz"))["count"] == 36
    shapes = paint.Shapes.load(tmp_path / "v.npz")
    assert len(shapes.points) == 35
    xs = np.sort(shapes.points.xy[:, 0])
    assert xs[0] > 0 and xs[-1] < 180
    assert np.ptp(np.diff(xs)) < 0.2  # evenly, as in the data
    assert np.ptp(shapes.areas.xy[:, 0]) == pytest.approx(3 / (34 / 8) * np.ptp(xs), rel=0.05)


def test_steps_of_a_yes_or_no_column() -> None:
    colours = [Category(value=v, colour=c) for v, c in (("0", "#111111"), ("1", "#222222"))]
    by = Classification(field="open", method="equal", classes=colours, edges=[0, 1])
    assert paint.class_of(by, "False") == colours[0]
    assert paint.class_of(by, "True") == colours[1]
