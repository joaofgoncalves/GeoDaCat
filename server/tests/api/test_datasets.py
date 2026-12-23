import io
import subprocess
from pathlib import Path
from typing import Any

import fixtures
import numpy as np
import pytest
from api_helpers import Scanned, wait_for, wait_until_idle
from fastapi.testclient import TestClient
from PIL import Image

from geodacat.crawl import service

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
    assert scanned.source["aside"] == 1  # the .png has no position either and is left out
    assert scanned.search()["hidden"] == 1
    page = scanned.search(pictures=True)
    assert "Residuals_plot" in names(page)
    assert (page["total"], page["hidden"]) == (9, 0)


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


@pytest.mark.parametrize(
    ("name", "options", "mode", "dpi"),
    [
        ("Parcels", {"size": 900, "format": "png", "dpi": 300, "transparent": True}, "RGBA", 300),
        ("Parcels", {"size": 900, "format": "png", "dpi": 96}, "RGB", 96),
        ("Orthophoto_2023", {"size": 2000, "format": "jpeg", "dpi": 150}, "RGB", 150),
        ("DTM_25m_2021", {"size": 333, "format": "tiff", "dpi": 600}, "RGB", 600),
        ("Roads", {"size": 3000, "format": "webp"}, "RGB", None),
    ],
)
def test_exported_images_are_as_ordered(
    scanned: Scanned, name: str, options: dict[str, Any], mode: str, dpi: int | None
) -> None:
    uid = scanned.item(name)["uid"]
    answer = scanned.client.get(f"/api/datasets/{uid}/image", params=options)
    assert answer.status_code == 200, answer.text
    assert name in answer.headers["content-disposition"]
    picture = Image.open(io.BytesIO(answer.content))
    assert picture.format == options["format"].upper()
    assert max(picture.size) == options["size"]
    assert picture.mode == mode
    if dpi:
        assert round(float(picture.info["dpi"][0])) == dpi


def image(scanned: Scanned, name: str, **options: Any) -> Image.Image:
    uid = scanned.item(name)["uid"]
    answer = scanned.client.get(f"/api/datasets/{uid}/image", params={"size": 1000, **options})
    assert answer.status_code == 200, answer.text
    return Image.open(io.BytesIO(answer.content)).convert("RGB")


ALL = {"scale_bar": True, "north_arrow": True, "coordinate_system": True}


@pytest.mark.parametrize("name", ["DTM_25m_2021", "Roads", "Weather_stations"])
def test_the_draft_shows_what_the_export_will_be(scanned: Scanned, name: str) -> None:
    options = {"title": "Câmara, 2021", **ALL}
    plain, full = image(scanned, name), image(scanned, name, **options)
    draft = image(scanned, name, draft=True, **options)
    assert max(full.size) == max(draft.size) == 1000
    assert full.size != plain.size
    assert abs(full.width - draft.width) <= 6
    assert abs(full.height - draft.height) <= 6
    # The same scale bar in the same place: compare the strip below the map.
    strips = [np.asarray(p.crop((0, p.height - 85, 420, p.height)), float) for p in (full, draft)]
    height = min(len(strip) for strip in strips)
    assert np.abs(strips[0][-height:] - strips[1][-height:]).mean() < 12


def test_a_picture_without_a_position_gets_only_its_title(scanned: Scanned) -> None:
    found = scanned.search(text="plot", pictures=True)["items"]
    name = next(item["name"] for item in found if item["position"] == "picture")
    uid = next(item["uid"] for item in found if item["name"] == name)

    def size(**options: Any) -> tuple[int, int]:
        answer = scanned.client.get(
            f"/api/datasets/{uid}/image", params={"size": 1000, "title": "Plot", **options}
        )
        assert answer.status_code == 200, answer.text
        return Image.open(io.BytesIO(answer.content)).size

    assert size() == size(scale_bar=True, north_arrow=True)


def test_quality_changes_the_size_of_the_file(scanned: Scanned) -> None:
    address = f"/api/datasets/{scanned.item('Orthophoto_2023')['uid']}/image"
    low, high = (
        len(scanned.client.get(address, params={"format": "jpeg", "quality": q}).content)
        for q in (30, 95)
    )
    assert low * 2 < high
    assert scanned.client.get(address, params={"size": 50_000}).status_code == 422
    assert scanned.client.get(address, params={"format": "exe"}).status_code == 422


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


def test_the_attribute_table(scanned: Scanned) -> None:
    address = f"datasets/{scanned.item('Parcels')['uid']}"
    page = scanned.get(f"{address}/rows", limit=3)
    assert [c["name"] for c in page["columns"]] == ["name", "class"]
    assert (len(page["rows"]), page["total"], page["has_shapes"]) == (3, 503, True)
    found = scanned.get(f"{address}/rows", text="parcel 23-", sort=0, descending=True)
    assert found["rows"][0]["cells"][0] == "Parcel 23-9"
    summary = scanned.get(f"{address}/columns/1")
    assert (summary["low"], summary["high"], summary["distinct"]) == (0, 3, 4)
    shape = scanned.get(f"{address}/rows/{found['rows'][0]['fid']}/shape")["shape"]
    assert shape["type"] == "Polygon"
    assert -9.3 < shape["coordinates"][0][0][0] < -8.9
    assert scanned.client.get(f"/api/{address}/rows/99999/shape").status_code == 409
    raster = scanned.client.get(f"/api/datasets/{scanned.item('DTM_25m_2021')['uid']}/rows")
    assert raster.status_code == 409
    assert "has no attribute table" in raster.json()["detail"]


def test_a_table_does_not_keep_its_file_open(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "LET_GO", 0.2)
    path = tmp_path / "Dados" / "a.gpkg"
    fixtures.write_vector(path, "GPKG", {"a": fixtures.SHAPE})
    added = client.post("/api/sources", json={"path": str(path.parent)}).json()
    wait_until_idle(client, added["id"])
    uid = client.post("/api/search", json={}).json()["items"][0]["uid"]
    assert client.get(f"/api/datasets/{uid}/rows").json()["total"] == 1

    def can_rename() -> bool:
        try:
            path.rename(path.with_name("b.gpkg"))
        except PermissionError:
            return False
        return True

    wait_for(can_rename, 10)


def test_problems_have_a_reason(scanned: Scanned) -> None:
    (problem,) = scanned.get("problems")["files"]
    assert problem["path"] == "Sensors/Broken_download.tif"
    assert problem["problem"]


@fixtures.on_windows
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


def test_layers_of_one_file_take_its_space_once(scanned: Scanned) -> None:
    found = scanned.client.post("/api/search/overview", json={}).json()
    assert (found["datasets"], found["files"]) == (8, 7)  # Parcels and Trees share a GeoPackage
    town = next(scanned.folder.rglob("Town.gpkg")).stat().st_size
    formats = {g["value"]: (g["count"], g["size"]) for g in found["groups"]["format"]}
    assert formats["GeoPackage"] == (2, town)
    assert found["spare"] == 0


def test_years_and_days_in_one_order(scanned: Scanned) -> None:
    items = scanned.search("acquired")["items"]
    dated = [(i["acquired"] or str(i["year"])) for i in items if i["year"]]
    assert dated == ["2018", "2021", "2023", "2023-07-14"]
    assert [i["year"] for i in items[4:]] == [None] * 4  # without any date last
    latest = scanned.search("acquired", descending=True)["items"]
    assert latest[0]["acquired"] == "2023-07-14"


def test_days_with_data(scanned: Scanned) -> None:
    client = scanned.client
    items = scanned.search()["items"]
    day = next(i["dated"] for i in items if i["dated"] and len(i["dated"]) == 10)
    asked = {"query": {}, "month": day[:7]}
    assert day in client.post("/api/search/days", json=asked).json()
    changed = {"query": {"choices": {"date_of": "file"}}, "month": items[0]["modified_at"][:7]}
    assert client.post("/api/search/days", json=changed).json()
    assert client.post("/api/search/days", json={"month": "2005-13"}).status_code == 422
