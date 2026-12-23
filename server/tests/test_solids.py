"""Point clouds and 3D models: what is read, how they are drawn, and where they are."""

import io
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

import fixtures
import numpy as np
import pytest
import solids
from api_helpers import BASE, HOST, Scanned, wait_for, wait_until_idle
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
    from geodacat.extract import points

    solids.write_las(tmp_path / "x.laz", packed=True, count=200_000)
    header = points.read_header(tmp_path / "x.laz")
    some = points.read_points(tmp_path / "x.laz", header, 20_000)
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


# ---------- pictures of point clouds ----------


def tiles(count: int = 600_000, side: float = 300.0) -> Any:
    """A hill that is stored in blocks, as many programs sort their points, with a pond."""
    rng = np.random.default_rng(6)
    x, y = rng.random(count) * side, rng.random(count) * side
    z = 90 * np.exp(-((x - 100) ** 2 + (y - 180) ** 2) / 9000) + rng.random(count)
    dry = np.hypot(x - 220, y - 70) > 30
    x, y, z = x[dry], y[dry], z[dry]
    order = np.argsort((y // 15) * 1000 + x // 15, kind="stable")
    return np.column_stack([x, y, z])[order] + np.array([*solids.TOWN, 0])


def shown(path: Path, look: str = "", crs: str | None = "EPSG:3763") -> tuple[Any, Any]:
    from geodacat.preview import cloud

    with mock.patch.object(cloud, "SECONDS", 300):  # how fast this computer is must not matter
        made = cloud.draw(path, Output(look=look), crs)
    return np.asarray(Image.open(io.BytesIO(made.data)).convert("RGBA")), made


@pytest.mark.parametrize("how", ["plain", "packed", "copc"])
def test_a_cloud_in_blocks_is_shown_without_gaps(tmp_path: Path, how: str) -> None:
    """A few long runs of points used to show a few blocks and nothing between them."""
    path = tmp_path / ("x.copc.laz" if how == "copc" else "x.laz")
    solids.write_points(path, tiles(), how=how)
    image, made = shown(path)
    size = image.shape[0]
    inside = image[size // 12 : -size // 12, size // 12 : -size // 12, 3] > 0
    pond = np.pi * 30**2 / 300**2
    assert 1 - pond / (10 / 12) ** 2 == pytest.approx(inside.mean(), abs=0.02)
    assert not image[int(size * 0.75), int(size * 0.72), 3]  # the pond stays empty
    assert not made.partial and made.facts["looks"] == ["heights", "side"]
    assert made.facts["density"] == pytest.approx(600_000 / 300**2, rel=0.1)
    assert made.outline is None or made.outline.area == pytest.approx(300**2, rel=0.1)


@pytest.mark.parametrize("how", ["plain", "packed"])
def test_a_cloud_too_large_to_read_is_even_all_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    from geodacat.extract import points
    from geodacat.preview import cloud

    solids.write_points(tmp_path / "x.laz", tiles(2_000_000), how=how)
    monkeypatch.setattr(cloud, "FEWEST", 100_000)
    monkeypatch.setattr(cloud, "MOST", 100_000)
    monkeypatch.setattr(points, "SHORT", 100)
    image, made = shown(tmp_path / "x.laz")
    if how == "plain":  # can be read anywhere, a packed file only at the start of its 40 pieces
        assert (image[60:-60, 60:-60, 3] > 0).mean() > 0.85
    assert made.partial and made.facts["density"] == pytest.approx(22, rel=0.5)


def test_the_view_fits_what_the_points_form(tmp_path: Path) -> None:
    rng = np.random.default_rng(8)

    def box(count: int, *size: float) -> Any:
        places = rng.random((count, 3)) * size
        side = rng.integers(0, 6, count)
        places[np.arange(count), side // 2] = np.where(side % 2, np.array(size)[side // 2], 0)
        return places

    def looks(places: Any, crs: str | None = None) -> Any:
        solids.write_points(tmp_path / "v.laz", places, code=None)
        return shown(tmp_path / "v.laz", crs=crs)[1].facts

    room = looks(box(200_000, 8, 6, 2.8))
    assert room["opened"] and room["looks"][-1] == "above"
    ground = np.column_stack([rng.random((100_000, 2)) * [80, 60], rng.normal(0, 0.05, 100_000)])
    church = box(200_000, 9, 9, 35) + np.array([30, 20, 0])
    tower = looks(np.vstack([church, ground]))
    assert not tower["opened"] and tower["looks"][-1] == "above"  # shown from the side
    trees = rng.random((200_000, 3)) * [400, 400, 22]
    assert looks(trees)["looks"][-1] == "side"  # a wood, from above
    steep = rng.random((200_000, 2)) * 300
    assert looks(np.column_stack([steep, steep[:, 0] * 0.9]))["looks"][-1] == "side"


def test_looks_of_a_cloud(tmp_path: Path) -> None:
    places, classes, colours = solids.cloud(200_000)
    solids.write_points(tmp_path / "x.laz", places, classes, colours, 7)
    usual, made = shown(tmp_path / "x.laz")
    # The same intensity everywhere is none.
    assert made.facts["looks"] == ["colours", "heights", "classes", "side"]
    by_name = {c["name"]: c["colour"] for c in made.facts["classes"]}
    assert by_name["building"] == "#e25c3c"
    assert made.facts["ramp"]["from"] < made.facts["ramp"]["to"]
    from geodacat.preview import cloud

    others = cloud.draw(tmp_path / "x.laz", Output(look="*"), "EPSG:3763").looks
    assert list(others) == ["heights", "classes", "side"]
    pictures = [np.asarray(Image.open(io.BytesIO(d)).convert("RGBA")) for d in others.values()]
    assert pictures[0].shape == pictures[1].shape == usual.shape != pictures[2].shape
    assert (np.abs(pictures[0].astype(int) - pictures[1]).mean(axis=(0, 1))[:3] > 5).any()


def test_packed_without_pieces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Some old programs pack a whole file as one piece."""
    from geodacat.extract import points

    solids.write_las(tmp_path / "x.laz", packed=True, count=120_000)
    monkeypatch.setattr(points, "TOO_LONG", 10_000)
    header = points.read_header(tmp_path / "x.laz")
    found = points.read_points(tmp_path / "x.laz", header, 50_000)
    assert len(found.places) == pytest.approx(50_000, abs=10) and found.even
    assert np.ptp(found.places[:, 0]) > 395


def test_old_previews_of_clouds_are_made_again_once(desk: Scanned) -> None:
    from geodacat.crawl import jobs

    catalogue = desk.client.app.state.services.catalogue  # type: ignore[attr-defined]
    with catalogue.write() as db:
        assert jobs.renew_clouds(db) == 0  # done when it started
        db.execute("UPDATE setting SET value = '0' WHERE key = 'clouds'")
        clouds = db.execute(
            """SELECT count(DISTINCT asset_id) FROM dataset d JOIN asset a ON a.id = d.asset_id
               WHERE d.kind = 'pointcloud' AND a.state = 'current'"""
        ).fetchone()[0]
        db.execute("UPDATE preview SET made_at = '2020-01-01T00:00:00+00:00'")
        assert jobs.renew_clouds(db) == clouds > 0
        assert jobs.renew_clouds(db) == 0
    desk.client.app.state.services.crawler.wake()  # type: ignore[attr-defined]

    def town() -> Any:  # a model has the same name
        items = desk.search(text="town")["items"]
        return next(i for i in items if i["kind"] == "pointcloud" and i["name"] == "town")

    wait_for(lambda: not town()["preview_version"].startswith("2020"))
    address = f"/api/datasets/{town()['uid']}"
    facts = desk.client.get(address).json()["facts"]
    assert facts["looks"][0] == "colours"  # measured while drawing
    look = desk.client.get(f"{address}/preview?look=classes")
    assert look.status_code == 200 and look.headers["content-type"] == "image/webp"
