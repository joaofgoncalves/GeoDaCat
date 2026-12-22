"""Satellite products: names, grouping, reading, and how they can be searched."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import demo_scenes
import fixtures
import pytest
from api_helpers import BASE, HOST, Scanned, wait_until_idle
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.catalog.database import Catalogue
from geodacat.config import Settings
from geodacat.crawl import scan
from geodacat.crawl.grouping import group
from geodacat.crawl.listing import Rules, walk
from geodacat.scenes import date_in, from_name

S2 = "S2B_MSIL2A_20230714T112119_N0509_R037_T29SMC_20230714T180000"


@pytest.mark.parametrize(
    ("name", "acquired", "mission", "level", "tile"),
    [
        (f"{S2}.SAFE", "2023-07-14T11:21:19Z", "Sentinel-2", "L2A", "29SMC"),
        (f"clip_{S2}_ndvi.tif", "2023-07-14T11:21:19Z", "Sentinel-2", "L2A", "29SMC"),
        ("T29SMC_20230714T112119_B04_10m", "2023-07-14T11:21:19Z", "Sentinel-2", None, "29SMC"),
        ("S1A_IW_GRDH_1SDV_20230715T183011_20230715T183036_049435_05F1C3_7A2B",
         "2023-07-15T18:30:11Z", "Sentinel-1", "L1 GRD", None),
        ("LC08_L2SP_204033_20230714_20230724_02_T1_SR_B4", "2023-07-14", "Landsat", "L2SP",
         "204/033"),
        ("LT52040332010195MPS00", "2010-07-14", "Landsat", "L1", "204/033"),
        ("MOD13Q1.A2023193.h17v05.061", "2023-07-12", "Terra", "MOD13Q1", "h17v05"),
        ("HLS.S30.T29SMC.2023195T112119.v2.0.B04", "2023-07-14T11:21:19Z", "Sentinel-2",
         "HLS S30", "29SMC"),
        ("20230714_105233_12_2489_3B_AnalyticMS_SR", "2023-07-14T10:52:33Z", "PlanetScope", "3B",
         None),
        ("IMG_PHR1A_PMS_202307141122334_ORT", "2023-07-14T11:22:33Z", "Pléiades", None, None),
    ],
)  # fmt: skip
def test_names_of_products(
    name: str, acquired: str, mission: str, level: str | None, tile: str | None
) -> None:
    scene = from_name(name)
    assert scene is not None
    assert (scene.acquired, scene.mission) == (acquired, mission)
    assert (scene.level, scene.tile) == (level, tile)


def test_other_names_say_nothing_about_a_satellite() -> None:
    for name in ("DTM_2019", "S2_notes", "LC08", "Parcels_20230714", "T1_20230714", "MODEL.A12"):
        assert from_name(name) is None
    assert date_in("ortho_2019-05-31") == "2019-05-31"
    assert date_in("from_20190101_to_20191231") is None  # a period
    assert date_in("id_20191399") is None
    assert date_in("ortho_2019_05_10m") is None


@pytest.fixture(scope="module")
def products(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("Satélite")
    demo_scenes.build(folder)
    return folder


def test_every_product_is_one_entry(products: Path) -> None:
    found = [a for folder in walk(str(products), Rules(), []) for a in group(folder, Rules())]
    assert {a.format for a in found} == {"Satellite scene"}
    assert len(found) == 5
    landsat = next(a for a in found if a.folder == "Landsat")
    assert landsat.path.endswith("_SR_B2.TIF")
    assert len(landsat.members) == 8
    whole = next(a for a in found if a.name.startswith("S2A"))
    real = sum(f.stat().st_size for f in (products / whole.path).rglob("*") if f.is_file())
    assert whole.size == real


def test_a_single_band_stays_a_raster(products: Path, tmp_path: Path) -> None:
    band = next((products / "Landsat").glob("*_SR_B4.TIF"))
    shutil.copy(band, tmp_path)
    (asset,) = group(next(walk(str(tmp_path), Rules(), [])), Rules())
    assert (asset.format, asset.name) == ("GeoTIFF", band.name)


@pytest.fixture(scope="module")
def sky(products: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scanned]:
    ours = tmp_path_factory.mktemp("ours")
    settings = Settings(data_dir=ours, web_dir=ours)
    settings.create_folders()
    before = fixtures.snapshot(products)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(products)}).json()
        yield Scanned(client, products, wait_until_idle(client, source["id"]))
    assert fixtures.snapshot(products) == before


def found(sky: Scanned, **choices: Any) -> list[str]:
    return [i["name"][:3] for i in sky.search("acquired", choices=choices)["items"]]


def test_what_a_scene_says_about_itself(sky: Scanned) -> None:
    cloudy = sky.get(f"datasets/{sky.item(S2)['uid']}")
    assert (cloudy["acquired"], cloudy["cloud"]) == ("2023-07-14T11:21:19Z", 34.5)
    assert (cloudy["acquired_from"], cloudy["year"]) == ("metadata", 2023)
    assert cloudy["preview"] == "ready"
    scene = cloudy["scene"]
    assert (scene["satellite"], scene["orbit"], scene["direction"]) == (
        "Sentinel-2B", 37, "descending",
    )  # fmt: skip
    assert scene["sun_elevation"] == 68.5
    bands = {b["description"]: (b["meaning"], b["wavelength"]) for b in cloudy["facts"]["bands"]}
    assert bands["B04"] == ("red", 0.665)
    assert bands["B11"][0] == "swir16"
    assert (cloudy["width"], cloudy["crs_code"]) == (800, "EPSG:32629")
    radar = next(i for i in sky.search()["items"] if i["mission"] == "Sentinel-1")
    assert (radar["placement"], radar["band_count"], radar["preview"]) == ("placed", 2, "ready")
    landsat = next(i for i in sky.search()["items"] if i["mission"] == "Landsat")
    assert (landsat["tile"], landsat["cloud"], landsat["band_count"]) == ("204/033", 2.75, 6)


def test_finding_scenes(sky: Scanned) -> None:
    assert found(sky) == ["LC0", "S2A", "S2B", "S1A", "S2A"]
    assert found(sky, cloud=["up to 1%", "1 to 10%"]) == ["LC0", "S2A", "S2A"]
    assert found(sky, mission=["Sentinel-1"]) == ["S1A"]
    assert found(sky, tile=["29SMC"], level=["L2A"]) == ["S2A", "S2B", "S2A"]
    assert found(sky, day_from="2023-07-14", day_to="2023-07-15") == ["S2B", "S1A"]
    assert found(sky, day_to="2022-12-31") == ["LC0"]
    by_cloud = sky.search("cloud", descending=True)["items"]
    assert [i["cloud"] for i in by_cloud] == [34.5, 2.75, 1.2, 0.3, None]
    page = sky.search(facets=True)
    months = {e["value"]: e["count"] for e in page["facets"]["month"]}
    assert months == {"2022-08": 1, "2023-06": 1, "2023-07": 2, "2023-08": 1}
    assert sky.search(text="sentinel-2b")["total"] == 1
    assert sky.search(text="T29SMC")["total"] == 3


def test_a_scene_in_a_stac_catalogue(sky: Scanned) -> None:
    from geodacat.export import stac
    from geodacat.export.records import listed

    services = sky.client.app.state.services  # type: ignore[attr-defined]
    with services.catalogue.read() as db:
        ids = [row[0] for row in db.execute("SELECT id FROM dataset WHERE name = ?", (S2,))]
        item = stac.item(next(listed(db, ids)))
    about = item["properties"]
    assert (about["datetime"], about["platform"]) == ("2023-07-14T11:21:19Z", "sentinel-2b")
    assert (about["eo:cloud_cover"], about["sat:orbit_state"]) == (34.5, "descending")
    band = item["assets"]["B04"]
    assert band["href"].startswith("/vsizip/") and band["href"].endswith("_B04_10m.jp2")
    red = next(b for b in item["assets"]["data"]["bands"] if b["name"] == "B04")
    assert band["bands"] == [red]
    assert (red["eo:common_name"], red["eo:center_wavelength"]) == ("red", 0.665)


def test_files_listed_one_by_one_become_one_scene(products: Path, tmp_path: Path) -> None:
    """As in a catalogue made before version 0.10."""
    folder, ours = tmp_path / "data", tmp_path / "ours"
    shutil.copytree(products / "Landsat", folder)
    ours.mkdir()
    catalogue = Catalogue(ours)
    source = scan.add_source(catalogue, folder)
    names = sorted(f.name for f in folder.glob("*.TIF"))
    with catalogue.write() as db:
        home = scan.Folders(db, source, "data").id_of("")
        for i, name in enumerate(names, 1):
            db.execute(
                """INSERT INTO asset (id, uid, source_id, folder_id, path, name, format, members,
                     size, modified_at, signature, state)
                   VALUES (?, ?, ?, ?, ?, ?, 'GeoTIFF', '[]', 1, '', ?, 'current')""",
                (i, str(i), source, home, name, name, str(i)),
            )
            db.execute(
                """INSERT INTO dataset (id, uid, asset_id, layer, name, kind, format, placement,
                     facts) VALUES (?, ?, ?, '', ?, 'raster', 'GeoTIFF', 'placed', '{}')""",
                (i, f"d{i}", i, name),
            )
        assert scan.sources_with_scenes(db) == [source]
        marked = names.index(next(n for n in names if n.endswith("_SR_B5.TIF"))) + 1
        db.execute("INSERT INTO tag VALUES (1, 'mine', 'mine')")
        db.execute("INSERT INTO dataset_tag VALUES (?, 1)", (marked,))
        db.execute("INSERT INTO layer_style VALUES (?, '{}')", (marked % len(names) + 1,))
        db.execute("INSERT INTO map (id, uid, name, created_at) VALUES (1, 'm', 'Map', '')")
        shown = f'{{"layers": [{{"dataset": "d{(marked + 1) % len(names) + 1}"}}]}}'
        db.execute("INSERT INTO map_content (map_id, document, changed_at) VALUES (1, ?, '')",
                   (shown,))  # fmt: skip
    scan.list_source(catalogue, source)
    with catalogue.read() as db:
        rows = db.execute("SELECT format, state, name FROM asset ORDER BY format").fetchall()
        # Somebody had tagged one, kept a style for the next, and drawn a third on a map.
        assert [tuple(row)[:2] for row in rows] == [
            *[("GeoTIFF", "missing")] * 3, ("Satellite scene", "waiting"),
        ]  # fmt: skip
        assert any(row["name"].endswith("_SR_B5.TIF") for row in rows)
        assert scan.sources_with_scenes(db) == []
    catalogue.close()


def test_two_dates_are_no_copies_of_each_other(sky: Scanned) -> None:
    assert all(not entry["count"] for entry in sky.search(facets=True)["facets"]["hint"])


def test_an_overview_of_the_results(sky: Scanned) -> None:
    def ask(**query: Any) -> dict[str, Any]:
        answer = sky.client.post("/api/search/overview", json={"query": query})
        assert answer.status_code == 200, answer.text
        found: dict[str, Any] = answer.json()
        return found

    everything = ask()
    assert (everything["datasets"], everything["files"]) == (5, 5)
    real = sum(f.stat().st_size for f in sky.folder.rglob("*") if f.is_file())
    assert everything["size"] == real
    missions = {g["value"]: g["count"] for g in everything["groups"]["mission"]}
    assert missions == {"Sentinel-2": 3, "Landsat": 1, "Sentinel-1": 1}
    assert [s["count"] for s in everything["sources"]] == [5]
    assert everything["years"] == [{"value": "2022", "count": 1}, {"value": "2023", "count": 4}]
    some = ask(choices={"mission": ["Landsat"]})
    assert (some["datasets"], some["groups"]["mission"][0]["size"]) == (1, some["size"])
    assert ask(text="nothing like this")["datasets"] == 0


def test_a_large_radar_image_shows_its_quicklook(
    products: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from geodacat.extract import scenes
    from geodacat.extract.reader import draw_preview, set_up_gdal
    from geodacat.preview.image import Output

    set_up_gdal()
    product = next((products / "Sentinel-1").iterdir())
    assert scenes.radar_picture(product) is None  # small enough to be drawn
    monkeypatch.setattr(scenes, "LARGE_RADAR", 100)
    made = draw_preview(product, "Satellite scene", "", "raster", Output(), False, "EPSG:4326")
    assert not made.partial
    # Clockwise from the first pixel of the first line, as the control points say.
    expected = [(-9.62, 38.95), (-8.95, 39.06), (-8.84, 38.60), (-9.50, 38.49)]
    for corner, place in zip(made.corners, expected, strict=True):
        assert corner == pytest.approx(place, abs=0.02)


def test_radar_images_lie_askew(sky: Scanned) -> None:
    radar = next(i for i in sky.search()["items"] if i["mission"] == "Sentinel-1")
    (shape,) = sky.map([-12, 36, -6, 41], text=radar["name"])["shapes"]
    ring = shape["geometry"]["coordinates"][0][0]
    west, _, east, _ = sky.get(f"datasets/{radar['uid']}")["bounds"]
    # The corner in the north-west of the box around it is empty.
    assert min(lon for lon, lat in ring if lat > 39.0) > west + (east - west) / 2
