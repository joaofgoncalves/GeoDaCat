import io
import time
from pathlib import Path
from threading import Lock

import numpy as np
import pytest
from osgeo import ogr, osr
from PIL import Image

from geodacat.catalog.database import Catalogue
from geodacat.composer import draw, frames, model, pages, paint, prepare
from geodacat.composer.basemaps import fetch, relief
from geodacat.composer.service import Layers

FRAME = frames.Frame("EPSG:3857", (-8, 41), 25000, 90, 65)


def test_limits_cache_and_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def mock(url: str, limit: int) -> tuple[bytes, int]:
        calls.append(url)
        assert limit <= 4_000_000
        return b"demo", 0

    monkeypatch.setattr(fetch, "request", mock)
    assert not fetch.Download(tmp_path).tiles(fetch.STREETS, FRAME, 300)
    assert not calls
    run = fetch.Download(tmp_path, True)
    result = run.tiles(fetch.STREETS, FRAME, 300)
    assert result and run.remaining == 3000 - len(calls)
    assert run.bytes == 50_000_000 - 4 * len(result)
    assert fetch.Download(tmp_path).tiles(fetch.STREETS, FRAME, 300) == result
    assert len(calls) == len(result) and fetch.AGENT.startswith("GeoDaCat/")
    assert len(fetch.coverage(FRAME, fetch.STREETS, 2, 600)) <= 2
    run.remaining = 0
    assert not run.tiles(fetch.STREETS, FRAME, 300)
    run = fetch.Download(tmp_path, True)
    run.bytes = 0
    assert not run.tiles(fetch.SATELLITE, FRAME, 300)
    assert not fetch.Download(tmp_path, True, lambda: False).tiles(fetch.SATELLITE, FRAME, 300)


def test_unreachable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(url: str, limit: int) -> tuple[bytes, int]:
        raise OSError()

    monkeypatch.setattr(fetch, "request", offline)
    run = fetch.Download(tmp_path, True)
    assert not run.tiles(fetch.RELIEF, FRAME, 96)
    assert run.failed


def test_local_outline() -> None:
    part = model.MapFrame.model_validate(
        dict(
            id="map",
            box=dict(width=90, height=65),
            centre=FRAME.centre,
            scale=25000,
            basemap="outline",
        )
    )

    def paint(sheet: draw.Sheet) -> None:
        pages.draw_frame(sheet, FRAME, part, [])

    assert next(iter(draw.strips(paint, 90, 65, 96, background=None)))[15, 15, 3] == 255


def streets_tile(tmp_path: Path) -> bytes:
    directory = tmp_path / "mvt"
    ref = osr.SpatialReference()
    ref.ImportFromEPSG(3857)
    ds = ogr.GetDriverByName("MVT").CreateDataSource(
        str(directory), options=["MINZOOM=0", "MAXZOOM=0"]
    )
    for layer, key, shape in [
        (
            "water",
            "lake",
            "POLYGON ((-8000000 6000000,-2000000 6000000,-2000000 1500000,-8000000 6000000))",
        ),
        (
            "park",
            "park",
            "POLYGON ((2000000 2500000,5500000 6000000,6000000 1500000,2000000 2500000))",
        ),
        ("transportation", "primary", "LINESTRING (-12000000 -2000000,0 0,11000000 1300000)"),
        ("boundary", "admin", "LINESTRING (0 -8500000,2000000 7200000)"),
        ("place", "city", "POINT (-1000000 -1700000)"),
    ]:
        geom = ogr.CreateGeometryFromWkt(shape)
        made = ds.CreateLayer(layer, ref, geom.GetGeometryType())
        for field in ("class", "name"):
            made.CreateField(ogr.FieldDefn(field, ogr.OFTString))
        item = ogr.Feature(made.GetLayerDefn())
        item.SetField("class", key)
        item.SetField("name", "Vila Nova")
        item.SetGeometry(geom)
        made.CreateFeature(item)
    ds = None
    return (directory / "0/0/0.pbf").read_bytes()


def test_streets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tile = streets_tile(tmp_path)
    monkeypatch.setattr(fetch, "request", lambda url, limit: (tile, 0))
    monkeypatch.setattr(fetch, "coverage", lambda *args: [(0, 0, 0)])
    layers = Layers(Catalogue(tmp_path))
    try:
        frame = frames.Frame("EPSG:3857", (0, 0), 200000000, 100, 80)
        order = prepare.Order(frame, 96)
        base = layers.basemap("streets", order, fetch.Download(tmp_path, True))
        assert base.file, base.problem
        shapes = paint.Shapes.load(base.file)
        assert shapes.points.labels == ["Vila Nova"]
        assert len(shapes.lines) == 2 and len(shapes.areas) == 2
        part = model.MapFrame.model_validate(
            dict(id="map", box=dict(width=100, height=80), centre=frame.centre, scale=frame.scale)
        )

        def picture() -> bytes:
            def page(sheet: draw.Sheet) -> None:
                pages.draw_frame(sheet, frame, part, [], base=base)

            return draw.png(page, 100, 80, 96)

        images = set()
        for style in ("streets", "grey", "dark"):
            assert layers.basemap(style, order, fetch.Download(tmp_path)) == base
            part.basemap = style
            images.add(picture())
        assert len(images) == 3
        part.place_names = False
        assert picture() not in images
    finally:
        layers.stop()
        layers.catalogue.close()


def image_tile(url: str, limit: int) -> tuple[bytes, int]:
    y, x = np.mgrid[:256, :256]
    x = x * (2 * np.pi / 256)
    y = y * (2 * np.pi / 256)
    values = 1200 + 1100 * np.sin(x * 3 + np.cos(y * 2)) * np.cos(y * 3)
    if "terrarium" in url:
        height = (32768 + values).astype(int)
        pixels = np.dstack((height // 256, height % 256, 0 * x))
        kind = "PNG"
    else:
        pixels = np.dstack((90 + 28 * np.sin(x), 80 + values / 22, 68 + 26 * np.sin(y)))
        kind = "JPEG"
    if "mapterhorn" in url:
        pixels, kind = pixels.repeat(2, axis=0).repeat(2, axis=1), "WEBP"
    out = io.BytesIO()
    Image.fromarray(pixels.astype(np.uint8)).save(out, kind)
    return out.getvalue(), 0


def test_pictures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert relief.heights(np.array([128, 5, 128])) == 5.5
    monkeypatch.setattr(fetch, "request", image_tile)
    layers = Layers(Catalogue(tmp_path))
    try:
        order = prepare.Order(frames.Frame("EPSG:32629", (-8, 41), 100000, 85, 80), 96)
        run = fetch.Download(tmp_path, True)
        image = layers.basemap("satellite", order, run)
        shade = layers.basemap("relief", order, run)
        assert image.file and shade.file
        first, second = np.load(image.file), np.load(shade.file)
        assert first.shape == second.shape and first[:, :, 3].min() == 255
        assert np.any(first[:, :, 0] != first[:, :, 1])
        assert second[:, :, 0].min() < 200 and np.all(second[:, :, 0] == second[:, :, 1])
        assert layers.basemap("relief", order, fetch.Download(tmp_path)) == shade
        for name in fetch.PICTURES:  # whatever size and kind the tiles have
            assert layers.basemap(name, order, run).file
    finally:
        layers.stop()
        layers.catalogue.close()


def test_credits_follow_the_visible_backgrounds() -> None:
    from geodacat.composer import elements, templates

    doc = templates.arrange(model.MapDocument(), "two")
    assert not elements.credits(doc)
    doc.frames[0].basemap = "dark"
    doc.frames[1].basemap = "streets"
    doc.layers.append(model.ReliefLayer(id="terrain"))
    assert elements.credits(doc).count("OpenFreeMap") == 1
    assert "ArcticDEM" in elements.credits(doc, full=True)
    doc.layers[0].visible = False
    assert "Terrain Tiles" not in elements.credits(doc)
    assert "auto-credits" in pages.layout(doc, []).drawn
    doc.elements.append(model.Credits(id="mine", box=model.Box(dx=4)))
    shown = pages.layout(doc, [])
    assert shown.placed["mine"].x == doc.page.margin + 4
    assert "auto-credits" not in shown.drawn
    doc.frames[0].basemap = "satellite"
    assert "Mapterhorn" in elements.credits(doc)
    doc.frames[0].basemap = "satellite-2016"
    assert "EOxCloudless" in elements.credits(doc)
    doc.frames[1].basemap = "outline"
    assert "Natural Earth" in elements.credits(doc)


def test_tiles_come_four_at_a_time_and_a_full_cache_drops_the_oldest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    running, most, lock = 0, 0, Lock()

    def slow(url: str, limit: int) -> tuple[bytes, int]:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.02)
        with lock:
            running -= 1
        return url.encode().ljust(20_000), 0

    monkeypatch.setattr(fetch, "request", slow)
    monkeypatch.setattr(fetch, "CACHE", 2_000_000)
    run = fetch.Download(tmp_path, True)
    wide = frames.Frame("EPSG:3857", (-8, 41), 25000, 400, 300)
    first = run.tiles(fetch.STREETS, wide, 300)
    assert len(first) > 8 and most == 4
    for i in range(12):  # other places, until the cache is full
        place = frames.Frame("EPSG:3857", (-7 + i, 41 - i), 25000, 400, 300)
        assert fetch.Download(tmp_path, True).tiles(fetch.STREETS, place, 300)
    assert (tmp_path / "map-tiles.sqlite").stat().st_size <= 2_000_000
    offline = fetch.Download(tmp_path)
    assert offline.tiles(fetch.STREETS, place, 300)  # the last place is still there
    assert not offline.tiles(fetch.STREETS, wide, 300)  # the first had to go


def test_one_missing_tile_leaves_no_holes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def breaks(url: str, limit: int) -> tuple[bytes, int]:
        calls.append(url)
        if len(calls) == 3:
            raise OSError("gone")
        return b"tile", 0

    monkeypatch.setattr(fetch, "request", breaks)
    run = fetch.Download(tmp_path, True)
    assert run.tiles(fetch.STREETS, FRAME, 300) == {} and run.failed
    monkeypatch.setattr(fetch, "request", lambda url, limit: (b"tile", 0))
    before = len(calls)
    assert fetch.Download(tmp_path, True).tiles(fetch.STREETS, FRAME, 300)
    assert before < 8  # it stopped at once, and what had come is not asked for again


def test_the_window_gets_all_addresses_from_one_place() -> None:
    from geodacat.api.basemaps import list_basemaps

    found = list_basemaps()
    assert {one.id for one in found.tiles} == {*fetch.PICTURES, "relief"}
    for one in found.tiles:
        assert one.credit and one.link.startswith("https://")
        assert one.url.startswith("https://") and "{z}" in one.url
