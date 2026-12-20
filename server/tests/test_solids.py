"""Point clouds and 3D models: what is read, how they are drawn, and where they are."""

import io
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import fixtures
import numpy as np
import pytest
import solids
from api_helpers import BASE, HOST, Scanned, wait_until_idle
from fastapi.testclient import TestClient
from PIL import Image

from geodacat.api.app import create_app
from geodacat.config import Settings
from geodacat.extract import meshes
from geodacat.extract.model import Dataset, NotSpatial
from geodacat.extract.reader import draw_preview, read_asset, set_up_gdal
from geodacat.preview.image import NoPreview, Output


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    set_up_gdal()
    root = tmp_path_factory.mktemp("Três D")
    solids.build(root)
    return root


def read(path: Path, name: str) -> Dataset:
    (found,) = read_asset(path, name)
    return found


def picture(path: Path, name: str, dataset: Dataset, size: int = 256) -> tuple[Any, Any]:
    made = draw_preview(path, name, "", dataset.kind, Output(size, "png"), False, dataset.crs_code)
    image = np.asarray(Image.open(io.BytesIO(made.data)).convert("RGBA"))
    assert max(image.shape[:2]) == size
    return image, made


@pytest.mark.parametrize("name", ["town.las", "old.las", "town.laz"])
def test_clouds_of_every_kind_say_the_same(folder: Path, name: str) -> None:
    path = folder / "survey" / name
    found = read(path, "LAS point cloud")
    assert (found.kind, found.placement, found.crs_code) == ("pointcloud", "placed", "EPSG:3763")
    assert found.feature_count == solids.COUNT
    west, south, east, north = found.shape().bounds  # type: ignore[union-attr]
    assert -9.14 < west < east < -9.12
    assert 38.75 < south < north < 38.77
    facts = found.facts
    assert facts["compression"] == ("LAZ" if name.endswith("z") else None)
    assert facts["classes"][0]["name"] == "ground"
    assert {c["name"] for c in facts["classes"]} >= {"building", "high vegetation"}
    assert facts["density"] == pytest.approx(solids.COUNT / (400 * 280), rel=0.25)
    assert facts["has_colours"]
    assert 0 < facts["heights"][0] < facts["heights"][1] < 150  # without the noise at -900
    image, made = picture(path, "LAS point cloud", found)
    assert len(made.corners) == 4  # flat and wide, so it can lie on the map
    assert made.outline.area == pytest.approx(400 * 280, rel=0.15)
    assert (image[..., 3] > 0).mean() > 0.8  # no sieve
    assert np.ptp(image[..., 0][image[..., 3] > 0].astype(int)) > 60


def test_a_cloud_without_a_place_and_one_of_a_borehole(folder: Path) -> None:
    found = read(folder / "survey/nowhere.laz", "LAS point cloud")
    assert (found.placement, found.position) == ("no-crs", "missing")
    with pytest.raises(NotSpatial):
        read_asset(folder / "survey/well.las", "LAS point cloud")


@pytest.mark.parametrize(
    ("file", "name"),
    [("house.obj", "Wavefront OBJ"), ("house.ply", "PLY"), ("house.stl", "STL"),
     ("house.glb", "glTF")],
)  # fmt: skip
def test_models_stand_upright(folder: Path, file: str, name: str) -> None:
    path = folder / "models" / file
    found = read(path, name)
    assert (found.kind, found.position) == ("mesh", "missing")
    assert found.facts["size"] == pytest.approx([11.3, 11.2, 9], abs=0.1)
    image, made = picture(path, name, found)
    assert made.corners == ()  # seen from the side
    shown = image[..., 3] > 0
    top, bottom = (np.ptp(np.nonzero(shown[row])[0]) if shown[row].any() else 0
                   for row in (int(len(shown) * 0.12), int(len(shown) * 0.6)))  # fmt: skip
    assert top < bottom  # the roof is above


def test_other_things_with_the_same_ending_are_left_out(folder: Path) -> None:
    for file, name in (("subtitles.stl", "STL"), ("compiled.obj", "Wavefront OBJ")):
        with pytest.raises(NotSpatial):
            read_asset(folder / "models" / file, name)


def test_a_city_and_what_stands_in_it(folder: Path) -> None:
    path = folder / "town.city.json"
    found = read(path, "CityJSON")
    assert (found.name, found.crs_code, found.placement) == ("town", "EPSG:3763", "placed")
    assert found.facts["kinds"] == [{"name": "Building", "count": 2}]
    assert found.facts["heights"] == [40, 56]
    image, _ = picture(path, "CityJSON", found)
    red = (image[..., 0].astype(int) - image[..., 2] > 50) & (image[..., 3] > 0)
    assert red.mean() > 0.05  # roofs


def test_a_model_is_placed_by_the_files_beside_it(folder: Path) -> None:
    found = read(folder / "photogrammetry/Block.obj", "Wavefront OBJ")
    assert (found.placement, found.crs_code) == ("placed", "EPSG:3763")
    assert found.facts["offset"] == [-87000, -100000, 30]
    crs, origin = meshes.context_capture(
        "<ModelMetadata><SRS>ENU:38.7,-9.1</SRS><SRSOrigin>0,0,0</SRSOrigin></ModelMetadata>"
    )
    assert crs is not None
    assert origin == (0, 0, 0)


def test_tiles_are_one_dataset_and_stay_off_the_internet(folder: Path) -> None:
    path = folder / "tiles"
    found = read(path, "3D Tiles")
    assert (found.kind, found.placement) == ("mesh", "placed")
    west, south, east, north = found.shape().bounds  # type: ignore[union-attr]
    assert west < -9.14 < east
    assert south < 38.76 < north
    assert found.facts["tiles"] == 4
    assert found.facts["contents"] == ["b3dm", "glb"]
    scene = meshes.load_tiles(path)
    assert scene.parts == 2
    low, high = scene.bounds  # type: ignore[misc]
    assert high[2] - low[2] == pytest.approx(9, abs=0.2)  # upright in Lisbon
    picture(path, "3D Tiles", found)


def test_scans_of_a_building(folder: Path) -> None:
    found = read(folder / "church.e57", "E57")
    assert (found.feature_count, found.facts["extent"]) == (123456, [1.5, 0, 45, 12])
    assert found.facts["scans"] == [{"name": "Nave", "points": 123456}]
    with pytest.raises(NoPreview):
        draw_preview(folder / "church.e57", "E57", "", "pointcloud", Output(), False)


@pytest.mark.parametrize("content", [b"", b"LASF" + bytes(100), b"LASF" + b"\xff" * 400])
def test_damaged_clouds_are_reported(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "x.las").write_bytes(content)
    with pytest.raises((RuntimeError, ValueError, OverflowError)):
        read_asset(tmp_path / "x.las", "LAS point cloud")


# ---------- in the catalogue, with places given by hand ----------


@pytest.fixture(scope="module")
def desk(folder: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scanned]:
    ours = tmp_path_factory.mktemp("ours")
    settings = Settings(data_dir=ours, web_dir=ours)
    settings.create_folders()
    fixtures.write_raster(folder / "plan.tif", epsg=None)
    before = fixtures.snapshot(folder)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(folder)}).json()["id"]
        yield Scanned(client, folder, wait_until_idle(client, source))
    assert fixtures.snapshot(folder) == before


def place(desk: Scanned, uid: str, **how: Any) -> Any:
    answer = desk.client.post("/api/datasets/place", json={"what": {"uids": [uid]}, **how})
    assert answer.status_code == 200, answer.text
    return answer.json()


def details(desk: Scanned, uid: str) -> Any:
    wait_until_idle(desk.client, desk.source["id"])
    return desk.get(f"datasets/{uid}")


def test_everything_is_found_drawn_and_counted(desk: Scanned) -> None:
    found = desk.search(facets=True, limit=100, pictures=True)
    kinds = {v["value"]: v["count"] for v in found["facets"]["kind"]}
    assert kinds == {"pointcloud": 5, "mesh": 7, "raster": 1}
    states = {i["name"]: i["preview"] for i in found["items"]}
    assert {name for name, state in states.items() if state != "ready"} == {"church"}
    names = [i["name"] for i in found["items"]]
    assert "tiles" in names  # one dataset, not one for each tile
    assert "a" not in names


def test_a_coordinate_system_given_by_hand(desk: Scanned) -> None:
    uid = desk.item("nowhere")["uid"]
    hints = desk.get(f"datasets/{uid}/crs")
    assert (hints[0]["code"], hints[0]["near"]) == ("EPSG:3763", True)
    assert any(c["code"] == "EPSG:27493" for c in desk.get("crs", text="27493"))
    assert desk.get("crs", text="portugal tm06")[0]["code"] == "EPSG:3763"

    done = place(desk, uid, crs="EPSG:3763")
    assert done["changed"] == 1
    placed = details(desk, uid)
    twin = details(desk, next(i["uid"] for i in desk.search(text="town")["items"]
                              if i["path"].endswith(".laz")))  # fmt: skip
    assert (placed["position"], placed["own_place"], placed["crs_code"]) == (
        "located", True, "EPSG:3763",
    )  # fmt: skip
    assert placed["bounds"] == pytest.approx(twin["bounds"], abs=2e-4)
    assert len(placed["corners"]) == len(twin["corners"]) == 4
    near = {"type": "circle", "lon": -9.14, "lat": 38.755, "radius": 5000}
    assert "nowhere" in [i["name"] for i in desk.search(area=near, limit=100)["items"]]

    # A rescan reads the file again and leaves the user's word alone.
    path = desk.folder / "survey/nowhere.laz"
    old = path.read_bytes()
    stat = path.stat()
    solids.write_las(path, code=None, packed=True, count=50_000)
    desk.client.post(f"/api/sources/{desk.source['id']}/scan")
    again = details(desk, uid)
    assert (again["feature_count"], again["position"]) == (50_000, "located")
    path.write_bytes(old)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    desk.client.post(f"/api/sources/{desk.source['id']}/scan")
    details(desk, uid)

    assert desk.client.post(f"/api/changes/{done['undo']}/undo").status_code == 204
    back = details(desk, uid)
    assert (back["position"], back["own_place"], back["bounds"]) == ("missing", False, None)


def test_an_area_drawn_on_the_map(desk: Scanned) -> None:
    uid = desk.item("house")["uid"]
    ring = [[-9.2, 38.8], [-9.1, 38.8], [-9.1, 38.7], [-9.2, 38.7]]
    place(desk, uid, ring=ring)
    placed = details(desk, uid)
    assert placed["bounds"] == pytest.approx([-9.2, 38.7, -9.1, 38.8])
    assert (placed["drawn_place"], placed["corners"], placed["crs_code"]) == (True, ring, None)
    assert place(desk, uid)["changed"] == 1  # neither: back to what the file says
    assert details(desk, uid)["position"] == "missing"
    crossed = {"what": {"uids": [uid]}, "ring": [[0, 0], [1, 1], [1, 0], [0, 1]]}
    assert desk.client.post("/api/datasets/place", json=crossed).status_code == 400
    # Data that says where it is keeps that place.
    assert place(desk, desk.item("town")["uid"], crs="EPSG:4326")["changed"] == 0
    # A plan without any coordinates can only be placed by drawing.
    plan = desk.item("plan")["uid"]
    assert place(desk, plan, crs="EPSG:3763")["changed"] == 0
    assert place(desk, plan, ring=ring)["changed"] == 1


def test_a_large_cloud_is_shown_in_part(tmp_path: Path) -> None:
    from geodacat.extract import clouds

    solids.write_las(tmp_path / "x.laz", packed=True, count=200_000)
    header = clouds.read_header(tmp_path / "x.laz")
    some = clouds.read_points(tmp_path / "x.laz", header, 20_000)
    assert 15_000 <= len(some.places) <= 25_000
    assert np.ptp(some.places[:, 0]) > 390


def test_city_files_with_one_building_per_line(tmp_path: Path) -> None:
    whole = solids.city()
    first = {k: v for k, v in whole.items() if k not in ("vertices", "CityObjects")}
    first |= {"CityObjects": {}, "vertices": []}
    part = {"type": "CityJSONFeature", "id": "b0", "vertices": whole["vertices"],
            "CityObjects": whole["CityObjects"]}  # fmt: skip
    path = tmp_path / "x.city.jsonl"
    path.write_text(f"{json.dumps(first)}\n{json.dumps(part)}\n")
    assert read(path, "CityJSON").facts["objects"] == 2
