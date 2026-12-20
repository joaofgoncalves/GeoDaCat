"""Looking into rasters on the map, with invented satellite scenes."""

import io
import math
import time
from collections.abc import Iterator
from typing import Any

import demo_scenes
import fixtures
import numpy as np
import pytest
from api_helpers import BASE, HOST, Scanned, wait_until_idle
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from PIL import Image

from geodacat.api.app import create_app
from geodacat.config import Settings


@pytest.fixture(scope="module")
def sky(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scanned]:
    folder, ours = tmp_path_factory.mktemp("Satélite"), tmp_path_factory.mktemp("ours")
    demo_scenes.build(folder)
    settings = Settings(data_dir=ours, web_dir=ours)
    settings.create_folders()
    before = fixtures.snapshot(folder)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(folder)}).json()
        yield Scanned(client, folder, wait_until_idle(client, source["id"]))
    assert fixtures.snapshot(folder) == before


def uid_of(sky: Scanned, start: str) -> str:
    return next(str(i["uid"]) for i in sky.search()["items"] if i["name"].startswith(start))


def tile_at(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2**z
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2
    return int((lon + 180) / 360 * n), int(y * n)


def picture(sky: Scanned, uid: str, z: int, x: int, y: int, **style: Any) -> NDArray[np.uint8]:
    answer = sky.client.get(f"/api/datasets/{uid}/tiles/{z}/{x}/{y}", params=style)
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "image/webp"
    return np.asarray(Image.open(io.BytesIO(answer.content)).convert("RGBA"))


def test_ways_to_look_at_a_scene(sky: Scanned) -> None:
    view = sky.get(f"datasets/{uid_of(sky, 'S2A_MSIL2A_20230818')}/view")
    looks = {look["id"]: look for look in view["looks"]}
    assert list(looks) == ["natural", "infrared", "shortwave", "agriculture", "ndvi", "ndwi",
                           "ndmi", "nbr", "classes"]  # fmt: skip
    names = {band["number"]: band["name"] for band in view["bands"]}
    assert [names[n] for n in looks["natural"]["bands"]] == ["B04", "B03", "B02"]
    assert [names[n] for n in looks["ndvi"]["bands"]] == ["B08", "B04"]
    assert view["bands"][0]["unit"] == "reflectance"
    west, south, east, north = view["bounds"]
    assert west < east and south < north
    assert view["min_zoom"] < view["max_zoom"] <= 15
    # Landsat numbers its bands differently.
    landsat = sky.get(f"datasets/{uid_of(sky, 'LC08')}/view")
    names = {band["number"]: band["name"] for band in landsat["bands"]}
    assert [names[n] for n in landsat["looks"][0]["bands"]] == ["SR_B4", "SR_B3", "SR_B2"]


def test_the_vegetation_index_tells_forest_from_water_and_burnt_land(sky: Scanned) -> None:
    uid = uid_of(sky, "S2A_MSIL2A_20230818")
    found = sky.get(f"datasets/{uid}/statistics", bands="4,3", index=True)
    (index,) = found["channels"]
    # Forest reflects 0.31 in the infrared and 0.026 in red, water 0.012 and 0.030.
    assert index["high"] == pytest.approx(0.84, abs=0.04)
    assert index["low"] < 0
    assert len(index["counts"]) == 64
    assert found["covered"] == 1.0
    (red,) = sky.get(f"datasets/{uid}/statistics", bands="3")["channels"]
    assert 0 <= red["low"] < red["high"] < 0.5  # reflectance, not the stored thousands


def test_tiles_fit_together_and_end_at_the_edge(sky: Scanned) -> None:
    uid = uid_of(sky, "S2A_MSIL2A_20230604")
    view = sky.get(f"datasets/{uid}/view")
    west, south, east, north = view["bounds"]
    z = 13
    (x0, y0), (x1, y1) = tile_at(west, north, z), tile_at(east, south, z)
    style = {"bands": "3,2,1", "ranges": "0:0.25,0:0.25,0:0.25"}
    rows = [
        np.hstack([picture(sky, uid, z, x, y, **style) for x in range(x0, x1 + 1)])
        for y in range(y0, y1 + 1)
    ]
    whole = np.vstack(rows)
    seen = whole[..., 3] > 0
    columns, lines = np.nonzero(seen.any(axis=0))[0], np.nonzero(seen.any(axis=1))[0]
    # One block without gaps, about as large as the scene.
    assert len(columns) == columns[-1] - columns[0] + 1
    assert len(lines) == lines[-1] - lines[0] + 1
    inner = seen[lines[0] + 12 : lines[-1] - 12, columns[0] + 12 : columns[-1] - 12]
    assert inner.all()
    pixel = 2 * 20037508.34 / 2**z / 256 * math.cos(math.radians(38.8))
    assert len(columns) * pixel == pytest.approx(8000, rel=0.03)
    # Far away there is nothing to send.
    empty = sky.client.get(f"/api/datasets/{uid}/tiles/{z}/0/0", params=style)
    assert empty.status_code == 204


def test_single_values(sky: Scanned) -> None:
    uid = uid_of(sky, "S2A_MSIL2A_20230604")
    west, south, east, north = sky.get(f"datasets/{uid}/view")["bounds"]
    found = sky.get(f"datasets/{uid}/values", lon=(west + east) / 2, lat=(south + north) / 2)
    assert found["inside"]
    assert abs(found["column"] - 400) < 8 and abs(found["row"] - 400) < 8
    blue = found["bands"][0]
    assert blue["value"] == pytest.approx(blue["raw"] * 1e-4 - 0.1, abs=1e-5)
    assert len(found["bands"]) == 8
    assert not sky.get(f"datasets/{uid}/values", lon=20, lat=20)["inside"]


def test_classes_with_names_and_radar(sky: Scanned) -> None:
    uid = uid_of(sky, "S2B")
    found = sky.get(f"datasets/{uid}/statistics", bands="8", mode="classes")
    names = {entry["name"]: entry["share"] for entry in found["classes"]}
    assert {"Water", "Vegetation", "Cloud, high"} <= set(names)
    assert sum(names.values()) == pytest.approx(1)
    radar = uid_of(sky, "S1A")
    (look,) = sky.get(f"datasets/{radar}/view")["looks"]
    assert (look["mode"], look["ramp"]) == ("log", "grey")
    (channel,) = sky.get(f"datasets/{radar}/statistics", bands="1", mode="log")["channels"]
    assert channel["low"] < channel["high"] < 60  # decibels


def test_wrong_questions_are_refused(sky: Scanned, scanned: Scanned) -> None:
    uid = uid_of(sky, "S2A_MSIL2A_20230604")
    wrong: tuple[dict[str, Any], ...] = (
        {"bands": "1,2"}, {"bands": "x"}, {"bands": "0"}, {"bands": "1"},
        {"bands": "1", "ranges": "0"}, {"bands": "1,2,3", "index": True, "ranges": "0:1"},
    )  # fmt: skip
    for params in wrong:
        answer = sky.client.get(f"/api/datasets/{uid}/tiles/3/0/0", params=params)
        assert answer.status_code == 422, params
    assert sky.client.get(f"/api/datasets/{uid}/tiles/2/9/0?bands=1").status_code == 422
    roads = scanned.item("Roads")["uid"]
    assert scanned.client.get(f"/api/datasets/{roads}/view").status_code == 409


def test_other_rasters(scanned: Scanned) -> None:
    def looks(name: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = scanned.get(f"datasets/{scanned.item(name)['uid']}/view")[
            "looks"
        ]
        return found

    assert looks("DTM_25m_2021")[0]["mode"] == "relief"
    assert looks("Land_cover_2018")[0]["mode"] == "classes"
    assert looks("Orthophoto_2023")[0]["bands"] == [1, 2, 3]
    assert looks("Satellite_scene_20230714")[0] == {
        "id": "bands", "bands": [3, 2, 1], "index": False, "ramp": "values", "mode": "plain",
        "range": None,
    }  # fmt: skip
    uid = scanned.item("DTM_25m_2021")["uid"]
    x, y = tile_at(-9.13, 38.75, 11)
    relief = picture(scanned, uid, 11, x, y, bands="1", mode="relief", ramp="land", ranges="0:400")
    assert relief[..., 3].any()


def test_files_are_let_go(sky: Scanned) -> None:
    services = sky.client.app.state.services  # type: ignore[attr-defined]
    sky.get(f"datasets/{uid_of(sky, 'LC08')}/view")
    lookers = services.crawler.lookers
    assert any(worker.local.process for worker in lookers.workers)
    lookers.close_idle()
    assert not any(worker.local.process for worker in lookers.workers)
    started = time.monotonic()
    sky.get(f"datasets/{uid_of(sky, 'LC08')}/view")  # and opened again when needed
    assert time.monotonic() - started < 20


def test_a_dataset_that_is_gone(sky: Scanned) -> None:
    gone = "01900000-0000-7000-8000-000000000000"
    assert sky.client.get(f"/api/datasets/{gone}/view").status_code == 409
