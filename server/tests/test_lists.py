import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from api_helpers import Scanned
from osgeo import ogr

from geodacat.export.files import harmless
from geodacat.export.stac import address


def save(scanned: Scanned, format: str, **what: Any) -> bytes:
    body = {"format": format, "what": what or {"query": {}}}
    answer = scanned.client.post("/api/lists", json=body)
    assert answer.status_code == 200, answer.text
    assert "attachment" in answer.headers["content-disposition"]
    return answer.content


def test_a_table_for_excel(scanned: Scanned) -> None:
    content = save(scanned, "csv")
    assert content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline="")))
    assert len(rows) == 8
    terrain = next(row for row in rows if row["name"] == "DTM_25m_2021")
    assert Path(terrain["path"]).is_file()
    assert (terrain["kind"], terrain["year"], terrain["theme"]) == ("raster", "2021", "Elevation")
    assert float(terrain["pixel_size_m"]) == pytest.approx(25, rel=0.02)
    assert -10 < float(terrain["west"]) < float(terrain["east"]) < -8


def test_names_that_a_spreadsheet_would_run() -> None:
    assert harmless("=1+1") == "'=1+1"
    assert (harmless("DTM"), harmless(-3), harmless(None)) == ("DTM", -3, None)


def test_a_geopackage_that_gdal_reads(scanned: Scanned, tmp_path: Path) -> None:
    file = tmp_path / "list.gpkg"
    file.write_bytes(save(scanned, "gpkg"))
    ds = ogr.Open(str(file))
    layer = ds.GetLayerByName("datasets")
    assert (layer.GetFeatureCount(), layer.GetSpatialRef().GetAuthorityCode(None)) == (8, "4326")
    assert ogr.GeometryTypeToName(layer.GetGeomType()) == "Multi Polygon"
    west, east, south, north = layer.GetExtent()
    assert -10 < west < east < -8 and 38 < south < north < 40
    layer.SetAttributeFilter("name = 'Parcels'")
    parcels = layer.GetNextFeature()
    assert parcels.GetGeometryRef().GetArea() > 0
    assert parcels["features"] > 0
    ds = layer = parcels = None


def test_footprints_as_geojson(scanned: Scanned) -> None:
    uid = scanned.item("Roads")["uid"]
    found = json.loads(save(scanned, "geojson", uids=[uid]))
    (road,) = found["features"]
    assert (road["id"], road["properties"]["name"]) == (uid, "Roads")
    assert road["geometry"]["type"] == "Polygon"


def test_a_stac_catalogue(scanned: Scanned) -> None:
    pack = zipfile.ZipFile(io.BytesIO(save(scanned, "stac")))
    top = json.loads(pack.read("catalog.json"))
    (child,) = [link for link in top["links"] if link["rel"] == "child"]
    collection = json.loads(pack.read(child["href"]))
    assert collection["title"] == "Câmara"
    west, south, east, north = collection["extent"]["spatial"]["bbox"][0]
    assert west < east and south < north
    items = [
        json.loads(pack.read(f"source-1/{link['href']}"))
        for link in collection["links"]
        if link["rel"] == "item"
    ]
    assert len(items) == 8
    terrain = next(i for i in items if i["properties"]["title"] == "DTM_25m_2021")
    assert terrain["properties"]["datetime"] is None
    assert terrain["properties"]["start_datetime"] == "2021-01-01T00:00:00Z"
    assert terrain["properties"]["proj:code"].startswith("EPSG:")
    assert terrain["assets"]["data"]["href"].startswith("file:///")
    assert terrain["assets"]["data"]["bands"][0]["data_type"] == "float32"
    assert terrain["collection"] == collection["id"]


def test_addresses_of_files() -> None:
    assert address(r"D:\Maps\a b#1.tif") == "file:///D:/Maps/a%20b%231.tif"
    assert address(r"\\NAS\GIS\á.tif") == "file://NAS/GIS/%C3%A1.tif"


def test_nothing_to_save(scanned: Scanned) -> None:
    gone = "01900000-0000-7000-8000-000000000000"
    answer = scanned.client.post("/api/lists", json={"format": "csv", "what": {"uids": [gone]}})
    assert answer.status_code == 404
