"""Handing data on: copies that are cut and converted, QGIS layers, STAC, and areas from files."""

import io
import json
import os
import xml.etree.ElementTree as ElementTree
import zipfile
from pathlib import Path
from typing import Any

import demo_scenes
import pytest
from api_helpers import BASE, GUEST, HOST, Scanned, wait_for, wait_until_idle
from fastapi.testclient import TestClient
from osgeo import gdal, ogr, osr

from geodacat.api.app import create_app
from geodacat.config import Settings
from geodacat.crawl.protection import remove_old_folders, temporary_folder
from geodacat.export import orders

LISBON = {"type": "box", "west": -9.16, "south": 38.74, "east": -9.12, "north": 38.77}


def order(scanned: Scanned, names: list[str], **wanted: Any) -> dict[str, Any]:
    uids = [scanned.item(name)["uid"] for name in names]
    answer = scanned.client.post("/api/orders", json={"what": {"uids": uids}, **wanted})
    assert answer.status_code == 202, answer.text
    address = f"orders/{answer.json()['uid']}"

    def done() -> dict[str, Any] | None:
        state: dict[str, Any] = scanned.get(address)
        return state if state["state"] != "running" else None

    found: dict[str, Any] = wait_for(done)
    return found


def fetch(scanned: Scanned, state: dict[str, Any], folder: Path) -> Path:
    assert state["state"] == "ready", state
    answer = scanned.client.get(f"/api/orders/{state['uid']}/file")
    file = folder / str(state["file"])
    file.write_bytes(answer.content)
    assert file.stat().st_size == state["size"]
    return file


def test_a_part_of_a_raster_keeps_its_pixels(scanned: Scanned, tmp_path: Path) -> None:
    state = order(scanned, ["DTM_25m_2021"], clip=LISBON)
    assert state["file"] == "DTM_25m_2021.tif"
    part = gdal.Open(str(fetch(scanned, state, tmp_path)))
    whole = gdal.Open(str(next(scanned.folder.rglob("DTM_25m_2021.tif"))))
    assert part.RasterXSize < whole.RasterXSize / 2
    assert part.GetMetadata("IMAGE_STRUCTURE")["LAYOUT"] == "COG"
    x, across, _, y, _, down = part.GetGeoTransform()
    x0, _, _, y0, _, _ = whole.GetGeoTransform()
    column, row = (x - x0) / across, (y - y0) / down
    assert column == round(column) and row == round(row)
    size = part.RasterXSize, part.RasterYSize
    same = whole.ReadAsArray(int(column), int(row), *size) == part.ReadAsArray()
    assert same.all()


def test_a_polygon_another_system_and_pixel_size(scanned: Scanned, tmp_path: Path) -> None:
    triangle = {"type": "polygon", "points": [[-9.16, 38.74], [-9.1, 38.74], [-9.13, 38.78]]}
    state = order(
        scanned, ["Land_cover_2018"], clip=triangle, wishes={"crs": "EPSG:32629", "pixel": 50}
    )
    ds = gdal.Open(str(fetch(scanned, state, tmp_path)))
    assert ds.GetSpatialRef().GetAuthorityCode(None) == "32629"
    assert ds.GetGeoTransform()[1] == 50
    # Classes stay classes, and the corners outside of the triangle are empty.
    assert set(ds.GetRasterBand(1).ReadAsArray().ravel().tolist()) <= set(range(6))
    mask = ds.GetRasterBand(1).GetMaskBand().ReadAsArray()
    assert mask[0, 0] == 0 and mask[-5, mask.shape[1] // 2] > 0


def test_layers_go_into_one_geopackage(scanned: Scanned, tmp_path: Path) -> None:
    state = order(scanned, ["Parcels", "Trees", "Roads"], clip=LISBON)
    assert state["file"] == "layers.gpkg"
    ds = ogr.Open(str(fetch(scanned, state, tmp_path)))
    names = {ds.GetLayer(i).GetName() for i in range(ds.GetLayerCount())}
    assert names == {"Parcels", "Trees", "Roads"}
    parcels = ds.GetLayerByName("Parcels")
    assert 0 < parcels.GetFeatureCount() < 503
    assert parcels.GetSpatialRef().GetAuthorityCode(None) == "3763"


def test_other_formats_and_what_lies_outside(scanned: Scanned, tmp_path: Path) -> None:
    state = order(scanned, ["Roads"], wishes={"vector": "geojson"})
    roads = json.loads(fetch(scanned, state, tmp_path).read_text(encoding="utf-8"))
    west = min(c[0] for f in roads["features"] for c in f["geometry"]["coordinates"])
    assert -10 < west < -8  # degrees, as the standard wants
    state = order(scanned, ["Roads", "Trees"], wishes={"vector": "shp"})
    pack = zipfile.ZipFile(fetch(scanned, state, tmp_path))
    assert {"Roads.shp", "Roads.dbf", "Roads.prj", "Trees.shp"} <= set(pack.namelist())
    far = {"type": "box", "west": 20, "south": 20, "east": 21, "north": 21}
    nothing = order(scanned, ["Roads", "DTM_25m_2021"], clip=far)
    assert (nothing["state"], set(nothing["skipped"])) == ("failed", {"Roads", "DTM_25m_2021"})
    assert nothing["problem"] == "None of the chosen data lies in the area."


@pytest.mark.parametrize("to", ["gpkg", "geojson", "shp", "fgb", "csv"])
def test_every_format_can_be_cut(scanned: Scanned, tmp_path: Path, to: str) -> None:
    state = order(scanned, ["Trees"], wishes={"vector": to}, clip=LISBON)
    file = fetch(scanned, state, tmp_path)
    address = f"/vsizip/{file.as_posix()}/Trees.shp" if to == "shp" else str(file)
    ds = gdal.OpenEx(address, gdal.OF_VECTOR)
    trees = ds.GetLayer(0)
    assert 0 < trees.GetFeatureCount() < 900
    assert "name" in {trees.GetLayerDefn().GetFieldDefn(i).GetName().lower()
                      for i in range(trees.GetLayerDefn().GetFieldCount())}  # fmt: skip


def test_the_files_as_they_are(scanned: Scanned, tmp_path: Path) -> None:
    wishes = {"vector": "original", "raster": "original"}
    state = order(scanned, ["Parcels", "Trees", "Roads"], wishes=wishes)
    pack = zipfile.ZipFile(fetch(scanned, state, tmp_path))
    assert pack.namelist().count("Town.gpkg") == 1  # two layers of one file
    original = next(scanned.folder.rglob("Town.gpkg"))
    assert pack.read("Town.gpkg") == original.read_bytes()
    assert "Roads.qmd" in pack.namelist()


def test_wrong_orders(scanned: Scanned) -> None:
    uid = scanned.item("Roads")["uid"]
    body = {"what": {"uids": [uid]}, "wishes": {"crs": "EPSG:999999"}}
    assert scanned.client.post("/api/orders", json=body).status_code == 422
    body["wishes"] = {"crs": "<script>"}
    assert scanned.client.post("/api/orders", json=body).status_code == 422
    gone = "01900000-0000-7000-8000-000000000000"
    assert scanned.client.get(f"/api/orders/{gone}").status_code == 404
    other = TestClient(scanned.client.app, base_url=BASE, client=GUEST)
    assert other.post("/api/orders", json={"what": {"uids": [uid]}}).status_code == 403


def test_a_cancelled_order_leaves_nothing(scanned: Scanned) -> None:
    state = order(scanned, ["Roads"])
    services = scanned.client.app.state.services  # type: ignore[attr-defined]
    folder = services.orders.home / state["uid"]
    assert folder.is_dir()
    assert scanned.client.delete(f"/api/orders/{state['uid']}").status_code == 204
    assert not folder.exists()
    assert scanned.client.get(f"/api/orders/{state['uid']}").status_code == 404


def test_layers_for_qgis(scanned: Scanned) -> None:
    body = {"format": "qlr", "what": {"query": {}}}
    text = scanned.client.post("/api/lists", json=body).text
    root = ElementTree.fromstring(text)
    layers = {e.findtext("layername"): e for e in root.iter("maplayer")}
    assert len(layers) == 8
    assert layers["Parcels"].findtext("datasource", "").endswith("Town.gpkg|layername=Parcels")
    assert layers["DTM_25m_2021"].get("type") == "raster"
    assert layers["DTM_25m_2021"].findtext("srs/spatialrefsys/authid") == "EPSG:3763"
    ids = {e.get("id") for e in root.iter("layer-tree-layer")}
    assert ids == {e.findtext("id") for e in root.iter("maplayer")}


def test_other_programs_ask_over_stac(scanned: Scanned) -> None:
    client = scanned.client
    landing = client.get("/stac").json()
    assert "https://api.stacspec.org/v1.0.0/item-search" in landing["conformsTo"]
    (child,) = [x["href"] for x in landing["links"] if x["rel"] == "child"]
    collection = client.get(child.removeprefix(BASE)).json()
    assert collection["title"] == "Câmara"
    assert collection["extent"]["temporal"]["interval"][0][0].startswith("2018")
    first = client.get("/stac/search", params={"limit": 3}).json()
    assert (first["numberMatched"], first["numberReturned"]) == (8, 3)
    (following,) = [x["href"] for x in first["links"] if x["rel"] == "next"]
    second = client.get(following.removeprefix(BASE)).json()
    ids = {i["id"] for page in (first, second) for i in page["features"]}
    assert len(ids) == 6
    one = first["features"][0]
    address = next(x["href"] for x in one["links"] if x["rel"] == "self")
    assert client.get(address.removeprefix(BASE)).json()["id"] == one["id"]
    body = {"bbox": [-9.3, 38.6, -9.0, 38.9], "datetime": "2023-07-01/2023-07-31"}
    found = client.post("/stac/search", json=body).json()["features"]
    names = {i["properties"]["title"] for i in found}
    assert names == {"Orthophoto_2023", "Satellite_scene_20230714"}  # a year reaches into July
    point = {"type": "Point", "coordinates": [20, 20]}
    assert client.post("/stac/search", json={"intersects": point}).json()["numberMatched"] == 0
    for wrong in ("bbox=1,2", "datetime=yesterday", "limit=0"):
        assert client.get(f"/stac/search?{wrong}").status_code in (400, 422)
    assert client.get("/stac/collections/nothing").status_code == 404
    assert client.get("/stac/nothing/else").status_code == 404


def upload(scanned: Scanned, name: str, content: bytes) -> Any:
    return scanned.client.post("/api/areas", params={"name": name}, content=content)


def test_a_search_area_from_a_file(scanned: Scanned, tmp_path: Path) -> None:
    square = {"type": "Polygon", "coordinates": [[[-9.2, 38.7], [-9.1, 38.7], [-9.1, 38.8],
                                                  [-9.2, 38.8], [-9.2, 38.7]]]}  # fmt: skip
    found = upload(scanned, "study area.geojson", json.dumps(square).encode()).json()
    assert found["exact"] and found["shapes"] == 1
    assert scanned.search(area={"type": "polygon", "points": found["points"]})["total"] > 0

    # A zipped shapefile with two places, in the national grid.
    system = osr.SpatialReference()
    system.ImportFromEPSG(3763)
    ds = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(str(tmp_path / "area.shp"))
    layer = ds.CreateLayer("area", system, ogr.wkbPolygon)
    for x in (-90000, -80000):
        feature = ogr.Feature(layer.GetLayerDefn())
        ring = f"{x} -100000, {x + 1000} -100000, {x + 1000} -99000, {x} -100000"
        feature.SetGeometry(ogr.CreateGeometryFromWkt(f"POLYGON (({ring}))"))
        layer.CreateFeature(feature)
    ds = layer = feature = None
    pack = io.BytesIO()
    with zipfile.ZipFile(pack, "w") as made:
        for file in tmp_path.glob("area.*"):
            made.write(file, file.name)
    found = upload(scanned, "area.zip", pack.getvalue()).json()
    assert (found["exact"], found["shapes"]) == (False, 2)
    assert all(-9.4 < lon < -8.9 and 38.6 < lat < 38.9 for lon, lat in found["points"])


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("a.vrt", b"<VRTDataset/>"),
        ("a.json", b'<OGRVRTDataSource><OGRVRTLayer name="x"/></OGRVRTDataSource>'),
        ("a.geojson", b'{"type": "FeatureCollection", "features": []}'),
        ("a.geojson", b'{"type": "Point", "coordinates": [90000, 4000000]}'),
        ("a.kml", b"nonsense"),
    ],
)
def test_files_that_are_no_area(scanned: Scanned, name: str, content: bytes) -> None:
    answer = upload(scanned, name, content)
    assert answer.status_code == 422
    assert "Traceback" not in answer.text


def test_other_pool_closes_during_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "orders-current"
    old = tmp_path / "orders-old"
    for folder in (home, old):
        folder.mkdir()
        os.utime(folder, (1e9, 1e9))
    listed = [tmp_path / "orders-already-gone", home, old]
    monkeypatch.setattr(Path, "glob", lambda self, pattern: iter(listed))
    remove_old_folders(home, orders.FOLDER)
    assert home.exists() and not old.exists()


def test_orders_of_the_last_time_are_gone(scanned: Scanned) -> None:
    services = scanned.client.app.state.services  # type: ignore[attr-defined]
    old = temporary_folder() / f"{orders.FOLDER}old"
    old.mkdir(parents=True, exist_ok=True)
    os.utime(old, (1e9, 1e9))
    orders.Orders(services.catalogue)
    assert not old.exists()


def test_whole_scenes_and_two_orders_at_once(tmp_path: Path) -> None:
    folder, ours = tmp_path / "scenes", tmp_path / "ours"
    demo_scenes.sentinel2(folder, "A", "20230604T112121", 1.2, 1.0, burnt=False)
    demo_scenes.sentinel1(folder)
    settings = Settings(data_dir=ours, web_dir=ours)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(folder)}).json()
        sky = Scanned(client, folder, wait_until_idle(client, source["id"]))
        names = sorted(i["name"] for i in sky.search()["items"])
        optical = order(sky, names[1:], wishes={"crs": "EPSG:3763", "pixel": 20})
        ds = gdal.Open(str(fetch(sky, optical, tmp_path)))
        bands = [ds.GetRasterBand(i + 1) for i in range(ds.RasterCount)]
        assert [b.GetDescription() for b in bands][:4] == ["B02", "B03", "B04", "B08"]
        assert len(bands) == 7  # without the scene classes
        assert bands[0].GetOffset() == -0.1  # so that other programs get the reflectance right
        radar = order(sky, names[:1])
        assert gdal.Open(str(fetch(sky, radar, tmp_path))).RasterCount == 2
        # Stopping an order that waits must not end the one that is being written.
        uids = {"uids": [i["uid"] for i in sky.search()["items"]]}
        first, second = (client.post("/api/orders", json={"what": uids}).json() for _ in "ab")
        assert client.delete(f"/api/orders/{second['uid']}").status_code == 204

        def ready() -> bool:
            return bool(sky.get(f"orders/{first['uid']}")["state"] == "ready")

        assert wait_for(ready)
        assert sky.get(f"orders/{first['uid']}")["failed"] == []
