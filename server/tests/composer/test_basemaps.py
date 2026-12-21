from pathlib import Path

import pytest
from osgeo import ogr, osr

from geodacat.catalog.database import Catalogue
from geodacat.composer import draw, frames, model, pages, paint, prepare
from geodacat.composer.basemaps import fetch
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
