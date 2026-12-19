from collections.abc import Callable
from pathlib import Path
from typing import Any

import fixtures
import pytest
from osgeo import gdal, ogr

from geodacat.extract.reader import open_table, set_up_gdal
from geodacat.extract.table import NoTable, Order, Table

FORMATS = {
    "a.gpkg": ("GPKG", "GeoPackage"), "a.shp": ("ESRI Shapefile", "Shapefile"),
    "a.geojson": ("GeoJSON", "GeoJSON"), "a.fgb": ("FlatGeobuf", "FlatGeobuf"),
    "a.gdb": ("OpenFileGDB", "File geodatabase"), "a.csv": ("CSV", "CSV"),
    "a.parquet": ("Parquet", "GeoParquet"),
}  # fmt: skip
PEOPLE = [
    ("Évora", 5, 2.5),
    ("braga", 12, None),
    ("Aveiro", 5, 1.25),
    (None, 7, 9.0),
    ("Faro", 1, 0.5),
]


@pytest.fixture(scope="module", autouse=True)
def gdal_as_in_a_reader() -> None:
    set_up_gdal()


@pytest.fixture(params=FORMATS)
def table(request: pytest.FixtureRequest, tmp_path: Path) -> Callable[[], Table]:
    driver, name = FORMATS[request.param]
    path = tmp_path / request.param
    options = ["GEOMETRY=AS_XY"] if driver == "CSV" else []
    ds = gdal.GetDriverByName(driver).Create(str(path), 0, 0, 0, gdal.GDT_Unknown)
    layer = ds.CreateLayer("a", fixtures.srs(4326), ogr.wkbPoint, options)
    for field, kind in (("town", ogr.OFTString), ("n", ogr.OFTInteger), ("x2", ogr.OFTReal)):
        layer.CreateField(ogr.FieldDefn(field, kind))
    for i, values in enumerate(PEOPLE):
        feature = ogr.Feature(layer.GetLayerDefn())
        for k, value in enumerate(values):
            if value is not None:
                feature.SetField(k, value)
        feature.SetGeometry(ogr.CreateGeometryFromWkt(f"POINT ({-9 + i} 38.5)"))
        layer.CreateFeature(feature)
    layer = feature = None
    ds = None
    layer_name = "a" if name in ("GeoPackage", "File geodatabase") else ""
    return lambda: open_table(path, name, layer_name)


def towns(page: dict[str, Any]) -> list[Any]:
    at = [c["name"] for c in page["columns"]].index("town")
    return [row["cells"][at] or None for row in page["rows"]]


def test_pages_sorting_and_text_in_every_format(table: Callable[[], Table]) -> None:
    opened = table()
    names = [c["name"] for c in opened.columns()]
    n, town = names.index("n"), names.index("town")
    natural = towns(opened.page(Order(), 0, 10))
    assert sorted(natural, key=str) == ["Aveiro", "Faro", None, "braga", "Évora"]
    page = opened.page(Order(), 2, 2)
    assert (towns(page), page["total"], page["has_shapes"]) == (natural[2:4], 5, True)
    assert opened.page(Order(), 50, 2)["rows"] == []
    by_number = opened.page(Order(n, descending=True), 0, 2)
    assert (towns(by_number), by_number["total"]) == (["braga", None], 5)
    assert towns(opened.page(Order(n, descending=True), 2, 1))[0] in ("Évora", "Aveiro")
    by_town = towns(opened.page(Order(town), 0, 10))
    assert [t for t in by_town if t] == ["Aveiro", "braga", "Évora", "Faro"]
    found = opened.page(Order(text="evora"), 0, 10)  # without the accent
    assert (towns(found), found["total"]) == (["Évora"], 1)
    assert towns(opened.page(Order(text="1.25"), 0, 10)) == ["Aveiro"]
    with pytest.raises(NoTable):
        opened.page(Order(99), 0, 10)


def test_summary_and_shape_in_every_format(table: Callable[[], Table]) -> None:
    opened = table()
    names = [c["name"] for c in opened.columns()]
    numbers = opened.summary(names.index("n"))
    assert (numbers["low"], numbers["high"], numbers["mean"]) == (1, 12, 6)
    assert numbers["top"][0] == {"value": 5, "count": 2}
    texts = opened.summary(names.index("town"))
    assert (texts["rows"], texts["empty"], texts["distinct"]) == (5, 1, 4)
    row = opened.page(Order(text="Aveiro"), 0, 1)["rows"][0]
    shape = opened.shape(row["fid"], "EPSG:4326")
    assert shape is not None
    assert "-7" in shape
    with pytest.raises(NoTable):
        opened.shape(999)


def test_unusual_values(tmp_path: Path) -> None:
    ds = gdal.GetDriverByName("GPKG").Create(str(tmp_path / "a.gpkg"), 0, 0, 0, gdal.GDT_Unknown)
    layer = ds.CreateLayer("notes", None, ogr.wkbNone)
    for name, kind in (("big", ogr.OFTInteger64), ("day", ogr.OFTDate), ("raw", ogr.OFTBinary),
                       ("long", ogr.OFTString)):  # fmt: skip
        layer.CreateField(ogr.FieldDefn(name, kind))
    yes = ogr.FieldDefn("yes", ogr.OFTInteger)
    yes.SetSubType(ogr.OFSTBoolean)
    layer.CreateField(yes)
    feature = ogr.Feature(layer.GetLayerDefn())
    for name, value in (("big", 2**60), ("day", "2024/05/01"), ("raw", b"abc"),
                        ("long", "x" * 5000), ("yes", 1)):  # fmt: skip
        feature.SetField(name, value)
    layer.CreateFeature(feature)
    layer = feature = None
    ds = None
    page = open_table(tmp_path / "a.gpkg", "GeoPackage", "notes").page(Order(), 0, 5)
    big, day, raw, long, flag = page["rows"][0]["cells"]
    assert (big, day, raw, flag) == (str(2**60), "2024/05/01", "(3 bytes)", True)
    assert len(long) == 1001
    assert page["has_shapes"] is False
