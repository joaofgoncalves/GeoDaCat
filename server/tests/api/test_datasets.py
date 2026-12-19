import io
import subprocess
from pathlib import Path
from typing import Any

import pytest
from api_helpers import Scanned
from PIL import Image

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
    page = scanned.search(facets=True)
    assert names(page) == NAMES
    assert page["total"] == 8
    kinds = {entry["value"]: entry["count"] for entry in page["facets"]["kind"]}
    assert kinds == {"raster": 4, "vector": 4}
    assert names(scanned.search(descending=True, limit=2)) == NAMES[:-3:-1]
    assert names(scanned.search(offset=6)) == NAMES[6:]
    for sort in ("best", "kind", "format", "crs", "size", "modified", "folder", "year"):
        assert len(names(scanned.search(sort))) == 8


def test_plots_are_hidden_but_not_lost(scanned: Scanned) -> None:
    assert scanned.source["pictures"] == 1  # the .png has no position either and is left out
    assert scanned.search()["hidden_pictures"] == 1
    page = scanned.search(pictures=True)
    assert "Residuals_plot" in names(page)
    assert (page["total"], page["hidden_pictures"]) == (9, 0)


def test_words_places_and_filters_together(scanned: Scanned) -> None:
    assert names(scanned.search(text="LAND cov")) == ["Land_cover_2018"]
    assert names(scanned.search(text="camara sensors")) == ["Weather_stations"]
    assert names(scanned.search(text="municipal")) == ["Roads"]  # only in its metadata file
    assert names(scanned.search(text="elevation", sort="best"))[0] == "DTM_25m_2021"
    folders = {f["name"]: f for f in scanned.get(f"sources/{scanned.source['id']}/folders")}
    assert {name: f["datasets"] for name, f in folders.items()} == {
        "Analysis": 0, "Elevation": 1, "Imagery": 2, "Land cover": 1, "Sensors": 1, "Town hall": 3,
    }  # fmt: skip
    assert names(scanned.search(folder=folders["Imagery"]["id"])) == [
        "Orthophoto_2023", "Satellite_scene_20230714",
    ]  # fmt: skip
    lisbon = {"type": "circle", "lon": -9.14, "lat": 38.75, "radius": 3000}
    assert len(names(scanned.search(area=lisbon))) >= 6
    far = {"type": "circle", "lon": 10, "lat": 50, "radius": 3000}
    assert names(scanned.search(area=far)) == []
    chosen = {"theme": ["Imagery"], "year_from": 2023, "year_to": 2023}
    assert names(scanned.search(choices=chosen)) == ["Orthophoto_2023", "Satellite_scene_20230714"]
    assert names(scanned.search(area=lisbon, choices={"kind": ["vector"]}, text="trees")) == [
        "Trees"
    ]


def test_questions_that_make_no_sense_are_refused(scanned: Scanned) -> None:
    for query in (
        {"area": {"type": "circle", "lon": 0, "lat": 95, "radius": 1}},
        {"area": {"type": "polygon", "points": [[0, 0], [1, 1]]}},
        {"area": {"type": "dataset", "uid": "01900000-0000-7000-8000-000000000000"}},
        {"area": {"type": "polygon", "points": [[0, 0], [1, 1], [2, 2]]}},
        {"colour": "red"},
    ):
        answer = scanned.client.post("/api/search", json={"query": query})
        assert answer.status_code in (400, 422), query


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
    for item in scanned.search()["items"]:
        assert item["preview"] == "ready", item["name"]
        answer = scanned.client.get(f"/api/datasets/{item['uid']}/preview")
        assert answer.headers["content-type"] == "image/webp"
        picture = Image.open(io.BytesIO(answer.content))
        assert max(picture.size) == 512
        colours = picture.convert("RGB").getcolors(512 * 512)
        assert colours is not None
        assert len(colours) > 5, item["name"]


def test_large_previews_are_drawn_on_request(scanned: Scanned) -> None:
    uid = scanned.item("Roads")["uid"]
    answer = scanned.client.get(f"/api/datasets/{uid}/preview", params={"large": True})
    assert answer.status_code == 200
    assert max(Image.open(io.BytesIO(answer.content)).size) == 1600


def test_the_map(scanned: Scanned) -> None:
    bounds = scanned.map(None)["bounds"]
    west, south, east, north = bounds
    assert -9.5 < west < east < -8.9
    assert 38.5 < south < north < 39
    answer = scanned.map(bounds)
    assert answer["in_view"] == len(answer["shapes"]) == 8
    assert answer["shapes"][0]["geometry"]["type"] == "MultiPolygon"
    from_space = scanned.map([-180, -80, 180, 80])
    assert from_space["shapes"] == []
    assert sum(cell["count"] for cell in from_space["cells"]) == 8
    assert scanned.map([10, 40, 11, 41])["in_view"] == 0


def test_footprints_follow_the_data(scanned: Scanned) -> None:
    trees = scanned.get(f"datasets/{scanned.item('Trees')['uid']}")
    assert trees["outlined"]
    assert len(trees["corners"]) == 4
    # Far from the cluster of trees, but inside their extent.
    west, _, _, north = trees["bounds"]
    corner = {"type": "circle", "lon": west + 0.002, "lat": north - 0.002, "radius": 100}
    assert "Trees" not in names(scanned.search(area=corner))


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
