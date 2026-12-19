import io
import subprocess
from pathlib import Path
from typing import Any

import pytest
from api_helpers import Scanned
from PIL import Image

from geodacat.catalog.queries import fold

NAMES = [
    "DTM_25m_2021", "Land_cover_2018", "Orthophoto_2023", "Parcels", "Roads",
    "Satellite_scene_20230714", "Trees", "Weather_stations",
]  # fmt: skip


def names(page: dict[str, Any]) -> list[str]:
    return [item["name"] for item in page["items"]]


def test_the_source_reports_what_was_found(scanned: Scanned) -> None:
    source = scanned.source
    assert source["name"] == "Câmara"
    assert (source["datasets"], source["unreadable"]) == (8, 1)
    assert (source["to_read"], source["to_draw"]) == (0, 0)
    assert source["last_scan"]["outcome"] == "complete"


def test_listing_sorting_and_paging(scanned: Scanned) -> None:
    page = scanned.get("datasets")
    assert names(page) == NAMES
    assert page["total"] == 8
    assert page["kinds"] == {"raster": 4, "vector": 4}
    assert names(scanned.get("datasets", descending=True, limit=2)) == NAMES[:-3:-1]
    assert names(scanned.get("datasets", offset=6)) == NAMES[6:]
    for sort in ("kind", "format", "crs", "size", "modified", "folder"):
        assert len(names(scanned.get("datasets", sort=sort))) == 8


def test_filters(scanned: Scanned) -> None:
    page = scanned.get("datasets", kind="vector", limit=2)
    assert (page["total"], len(page["items"])) == (4, 2)
    assert page["kinds"] == {"raster": 4, "vector": 4}  # the choice stays visible
    assert names(scanned.get("datasets", text="LAND cov")) == ["Land_cover_2018"]
    assert names(scanned.get("datasets", text="camara sensors")) == ["Weather_stations"]
    assert names(scanned.get("datasets", text="nothing like this")) == []
    folders = {f["name"]: f for f in scanned.get(f"sources/{scanned.source['id']}/folders")}
    assert {name: f["datasets"] for name, f in folders.items()} == {
        "Elevation": 1, "Imagery": 2, "Land cover": 1, "Sensors": 1, "Town hall": 3,
    }  # fmt: skip
    assert names(scanned.get("datasets", folder=folders["Imagery"]["id"])) == [
        "Orthophoto_2023", "Satellite_scene_20230714",
    ]  # fmt: skip
    assert names(scanned.get("datasets", folder=999)) == []


def test_text_ignores_accents_and_case() -> None:
    assert fold("Região ÉVORA") == fold("regiao evora")


def test_details(scanned: Scanned) -> None:
    details = scanned.get(f"datasets/{scanned.item('DTM_25m_2021')['uid']}")
    assert details["crs_code"] == "EPSG:3763"
    assert Path(details["full_path"]) == scanned.folder / "Elevation/DTM_25m_2021.tif"
    assert details["members"] == ["DTM_25m_2021.tif", "DTM_25m_2021.xml"]
    (document,) = details["documents"]
    assert document["standard"] == "ISO 19115"
    assert document["content"]["title"] == ["Digital terrain model, 25 m"]
    assert document["content"]["keywords"] == ["elevation", "terrain"]
    original = scanned.client.get(f"/api/documents/{document['id']}")
    assert original.headers["content-type"].startswith("text/plain")
    assert "<gmd:abstract>" in original.text
    west, south, east, north = details["bounds"]
    assert -9.4 < west < east < -8.9
    assert 38.6 < south < north < 39

    parcels = scanned.get(f"datasets/{scanned.item('Parcels')['uid']}")
    assert [s["name"] for s in parcels["siblings"]] == ["Trees"]
    assert [f["name"] for f in parcels["facts"]["fields"]] == ["name", "class"]


def test_previews_are_pictures(scanned: Scanned) -> None:
    for item in scanned.get("datasets")["items"]:
        assert item["preview"] == "ready", item["name"]
        answer = scanned.client.get(f"/api/datasets/{item['uid']}/preview")
        assert answer.headers["content-type"] == "image/webp"
        picture = Image.open(io.BytesIO(answer.content))
        assert max(picture.size) == 512
        colours = picture.convert("RGB").getcolors(512 * 512)
        assert colours is not None
        assert len(colours) > 5, item["name"]


def test_footprints(scanned: Scanned) -> None:
    answer = scanned.get("footprints")
    assert answer["total"] == len(answer["features"]) == 8
    west, south, east, north = answer["bounds"]
    assert -9.5 < west < east < -8.9
    assert 38.5 < south < north < 39
    assert answer["features"][0]["geometry"]["type"] == "Polygon"
    assert scanned.get("footprints", view="10,40,11,41")["total"] == 0
    assert scanned.get("footprints", view=f"{west},{south},{east},{north}")["total"] == 8
    assert scanned.get("footprints", kind="vector", limit=1)["total"] == 4
    assert scanned.client.get("/api/footprints", params={"view": "1,2"}).status_code == 400


def test_problems_have_a_reason(scanned: Scanned) -> None:
    (problem,) = scanned.get("problems")["files"]
    assert problem["path"] == "Sensors/Broken_download.tif"
    assert problem["problem"]


def test_opening_the_location(scanned: Scanned, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(subprocess, "Popen", opened.append)
    item = scanned.item("Roads")
    answer = scanned.client.post(f"/api/assets/{item['asset_uid']}/reveal")
    assert answer.status_code == 204
    assert opened == [f'explorer.exe /select,"{scanned.folder / "Town hall" / "Roads.shp"}"']


def test_unknown_and_malformed_ids(scanned: Scanned) -> None:
    unknown = "01900000-0000-7000-8000-000000000000"
    for address in (f"datasets/{unknown}", f"datasets/{unknown}/preview", "documents/999"):
        assert scanned.client.get(f"/api/{address}").status_code == 404
    assert scanned.client.get("/api/datasets/..%2F..%2Fsecret/preview").status_code in (404, 422)
    assert scanned.client.post(f"/api/assets/{unknown}/reveal").status_code == 404
