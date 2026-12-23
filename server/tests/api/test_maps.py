"""Maps of the composer through the API: saving, undo, backups, and data that moves."""

import base64
import io
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import fixtures
import numpy as np
import pytest
from api_helpers import BASE, GUEST, HOST, wait_until_idle
from fastapi.testclient import TestClient
from PIL import Image
from pyproj import Transformer

from geodacat.api.app import create_app
from geodacat.config import Settings


class Table:
    """A table with maps on it, and a catalogue of two rasters."""

    def __init__(self, client: TestClient, folder: Path, source: int) -> None:
        self.client, self.folder, self.source = client, folder, source

    def send(self, method: str, address: str, status: int = 200, body: Any = None) -> Any:
        answer = self.client.request(method, f"/api/{address}", json=body)
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    def make(self, name: str = "Floods", **document: Any) -> Any:
        return self.send("POST", "maps", 201, {"name": name, "document": document})

    def names(self) -> list[str]:
        return [entry["name"] for entry in self.send("GET", "maps")]

    def save(self, uid: str, revision: int, status: int = 200, **document: Any) -> Any:
        body = {"revision": revision, "document": document}
        return self.send("PUT", f"maps/{uid}", status, body)

    def undo(self, change: Any, status: int = 204) -> Any:
        return self.send("POST", f"changes/{change['undo']}/undo", status)

    def datasets(self) -> dict[str, str]:
        items = self.send("POST", "search", body={})["items"]
        return {item["name"]: item["uid"] for item in items}

    def scan(self) -> None:
        self.send("POST", f"sources/{self.source}/scan", 202)
        wait_until_idle(self.client, self.source)


@pytest.fixture
def table(tmp_path: Path) -> Iterator[Table]:
    data = tmp_path / "Dados"
    fixtures.write_raster(data / "old/a.tif")
    fixtures.write_raster(data / "b.tif", size=(30, 20))
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(data)}).json()["id"]
        wait_until_idle(client, source)
        yield Table(client, data, source)


def raster(uid: str, name: str = "r") -> dict[str, str]:
    return {"id": name, "kind": "raster", "dataset": uid}


def test_a_map_is_made_saved_and_opened_again(table: Table) -> None:
    uid = table.datasets()["a"]
    made = table.make("  Floods   2024 ", page={"width": 210, "height": 148})
    assert made["name"] == "Floods 2024"
    assert table.send("GET", f"maps/{made['uid']}")["revision"] == 1

    saved = table.save(made["uid"], 1, layers=[raster(uid)], page={"width": 85, "height": 60})
    assert saved["revision"] == 2
    opened = table.send("GET", f"maps/{made['uid']}")
    assert opened["revision"] == 2
    assert opened["document"]["layers"][0]["dataset"] == uid
    assert opened["datasets"] == [{"uid": uid, "name": "a", "kind": "raster", "state": "ready"}]
    (entry,) = table.send("GET", "maps")
    assert (entry["name"], entry["layers"]) == ("Floods 2024", 1)
    assert (entry["width"], entry["height"]) == (85, 60)


def test_two_windows_cannot_overwrite_each_other(table: Table) -> None:
    uid = table.make()["uid"]
    table.save(uid, 1, page={"margin": 5})
    answer = table.save(uid, 1, status=409, page={"margin": 20})
    assert "another window" in answer["detail"]
    assert table.send("GET", f"maps/{uid}")["document"]["page"]["margin"] == 5


def test_deleting_can_be_undone_with_the_last_content(table: Table) -> None:
    uid = table.make()["uid"]
    table.save(uid, 1, page={"margin": 5})
    removed = table.send("DELETE", f"maps/{uid}")
    assert table.names() == []
    table.send("GET", f"maps/{uid}", 404)
    table.make("Another")  # must not take the place of the one that is gone
    table.undo(removed)
    assert sorted(table.names()) == ["Another", "Floods"]
    opened = table.send("GET", f"maps/{uid}")
    assert (opened["revision"], opened["document"]["page"]["margin"]) == (2, 5)
    table.save(uid, 2)


def test_undoing_a_new_name_keeps_the_content(table: Table) -> None:
    uid = table.make()["uid"]
    renamed = table.send("PATCH", f"maps/{uid}", body={"name": "Rivers"})
    table.save(uid, 1, page={"margin": 5})
    table.undo(renamed)
    opened = table.send("GET", f"maps/{uid}")
    assert (opened["name"], opened["document"]["page"]["margin"]) == ("Floods", 5)
    same = table.send("PATCH", f"maps/{uid}", body={"name": " Floods "})
    assert same == {"changed": 0, "undo": None}
    table.send("PATCH", f"maps/{uid}", 400, {"name": "  "})


def places(table: Table) -> dict[str, str | None]:
    """Which project each map is in, by names."""
    names = {p["id"]: p["name"] for p in table.send("GET", "projects")}
    return {m["name"]: names.get(m["project"]) for m in table.send("GET", "maps")}


def test_maps_lie_in_projects_and_outlive_them(table: Table) -> None:
    study = table.send("POST", "projects", 201, {"name": "Flood study"})
    report = table.send("POST", "projects", 201, {"name": "Report", "parent_id": study["id"]})
    one, two = table.make("Depth"), table.make("Extent")
    both = {"maps": [one["uid"], two["uid"]]}
    moved = table.send("POST", "maps/move", body={**both, "project": report["id"]})
    assert moved["changed"] == 2
    assert places(table) == {"Depth": "Report", "Extent": "Report"}
    assert {p["name"]: p["maps"] for p in table.send("GET", "projects")} == {
        "Flood study": 2, "Report": 2,
    }  # fmt: skip
    again = table.send("POST", "maps/move", body={**both, "project": report["id"]})
    assert again == {"changed": 0, "undo": None}

    # A copy lies beside its original, and a new map goes where it is made.
    copy = table.send("POST", f"maps/{one['uid']}/copy", 201)
    made = table.send("POST", "maps/from-datasets", 201, {"project": study["id"]})
    assert places(table)[copy["name"]] == "Report"
    assert table.send("GET", f"maps/{made['uid']}")["project"] == study["id"]

    # Neither the project nor its undoing may take the work in the maps along.
    table.save(one["uid"], 1, page={"margin": 5})
    before = places(table)
    removed = table.send("DELETE", f"projects/{study['id']}")
    assert set(places(table).values()) == {None}
    table.undo(removed)
    assert places(table) == before
    assert "uses this project" in table.undo(study, 409)["detail"]

    out = table.send("POST", "maps/move", body={"maps": [one["uid"]], "project": None})
    assert places(table)["Depth"] is None
    table.undo(out)
    assert places(table) == before
    table.undo(moved)  # the copy stands for itself and stays where it is
    assert (places(table)["Depth"], places(table)[copy["name"]]) == (None, "Report")

    table.send("POST", "maps/move", 404, {**both, "project": 999})
    table.send("POST", "maps/from-datasets", 404, {"project": 999})
    table.send("POST", "maps/move", 404, {"maps": [str(uuid4())], "project": None})


def test_several_maps_are_deleted_in_one_step(table: Table) -> None:
    study = table.send("POST", "projects", 201, {"name": "Study"})
    made = [table.make(name) for name in ("A", "B", "C")]
    body = {"maps": [one["uid"] for one in made], "project": study["id"]}
    table.send("POST", "maps/move", body=body)
    removed = table.send("POST", "maps/remove", body={"maps": body["maps"][:2]})
    assert removed["changed"] == 2
    assert table.names() == ["C"]
    table.undo(removed)
    assert places(table) == {"A": "Study", "B": "Study", "C": "Study"}


def test_a_new_map_can_be_undone_only_while_it_is_empty(table: Table) -> None:
    table.undo(table.make())
    assert table.names() == []
    made = table.make()
    table.save(made["uid"], 1, page={"margin": 5})
    assert "worked on" in table.undo(made, 409)["detail"]
    assert table.names() == ["Floods"]


def test_saving_does_not_fill_the_list_of_changes(table: Table) -> None:
    uid = table.make()["uid"]
    for revision in range(1, 6):
        table.save(uid, revision)
    assert [step["what"] for step in table.send("GET", "changes")] == ["map-made"]


def test_copies_are_numbered_and_stand_for_themselves(table: Table) -> None:
    first = table.make(page={"margin": 5})["uid"]
    second = table.send("POST", f"maps/{first}/copy", 201)
    third = table.send("POST", f"maps/{second['uid']}/copy", 201)
    assert (second["name"], third["name"]) == ("Floods (2)", "Floods (3)")
    table.save(second["uid"], 1, page={"margin": 20})
    assert table.send("GET", f"maps/{first}")["document"]["page"]["margin"] == 5
    assert sorted(table.names()) == ["Floods", "Floods (2)", "Floods (3)"]


def test_data_that_moves_stays_in_its_maps(table: Table) -> None:
    uid = table.datasets()["a"]
    made = table.make(layers=[raster(uid)])["uid"]

    def state() -> str:
        (used,) = table.send("GET", f"maps/{made}")["datasets"]
        return str(used["state"])

    (table.folder / "new").mkdir()
    shutil.move(table.folder / "old/a.tif", table.folder / "new/a.tif")
    table.scan()
    assert state() == "ready"
    (table.folder / "new/a.tif").unlink()
    table.scan()
    assert state() == "missing"
    table.send("DELETE", f"sources/{table.source}", 204)
    assert state() == "gone"
    document = table.send("GET", f"maps/{made}")["document"]
    assert document["layers"][0]["dataset"] == uid


def test_maps_are_in_backups(table: Table) -> None:
    made = table.make(layers=[raster(table.datasets()["b"])])["uid"]
    before = table.send("GET", f"maps/{made}")
    (copy,) = table.send("POST", "backups", 201)["backups"]
    table.save(made, 1, page={"margin": 5})
    table.send("DELETE", f"maps/{made}")
    table.send("POST", f"backups/{copy['name']}/restore", 204)
    assert table.send("GET", f"maps/{made}") == before


def test_nonsense_gets_an_answer(table: Table) -> None:
    table.send("GET", f"maps/{uuid4()}", 404)
    table.send("GET", "maps/../x", 404)
    table.send("POST", "maps", 422, {"name": "x", "document": {"pages": 3}})
    table.send("POST", "maps", 422, {"name": ""})
    table.save(str(uuid4()), 1, 404)


def test_others_may_look_but_not_change_when_the_switch_is_on(table: Table) -> None:
    uid = table.make()["uid"]
    guest = TestClient(table.client.app, base_url=BASE, client=GUEST)
    change = {"revision": 1, "document": {}}
    assert guest.put(f"/api/maps/{uid}", json=change).status_code == 200
    table.send("PATCH", "network", body={"changes_from_host_only": True})
    assert guest.get("/api/maps").json()[0]["uid"] == uid
    assert guest.get(f"/api/maps/{uid}").status_code == 200
    assert guest.put(f"/api/maps/{uid}", json=change).status_code == 403
    assert guest.delete(f"/api/maps/{uid}").status_code == 403


# ---------- drawing for the screen ----------

LISBON_CENTRE = Transformer.from_crs("EPSG:3763", "EPSG:4326", always_xy=True).transform(
    fixtures.LISBON[0] + 500, fixtures.LISBON[1] - 250
)


def page_of(*uids: str, **parts: Any) -> dict[str, Any]:
    return {
        "page": {"width": 200, "height": 150, "margin": 10},
        "layers": [raster(uid, f"r{i}") for i, uid in enumerate(uids)],
        "frames": [{"id": "main", "box": {"anchor": "top-left", "dy": 12, "width": 180,
                                          "height": 100},
                    "centre": list(LISBON_CENTRE), "scale": 10_000}],
        "elements": [
            {"id": "title", "kind": "title", "text": "Relevo", "size": 14},
            {"id": "bar", "kind": "scale_bar", "frame": "main", "box": {"anchor": "bottom-left"}},
            {"id": "north", "kind": "north_arrow", "frame": "main",
             "box": {"anchor": "bottom-right"}},
        ],
        **parts,
    }  # fmt: skip


def test_template(table: Table) -> None:
    doc = table.send("POST", "maps/template", body={"document": page_of(), "preset": "two"})
    assert len(doc["frames"]) == 2 and doc["frames"][0]["box"]["width"] == 88


def test_grid_is_a_server_overlay(table: Table) -> None:
    doc = page_of()
    doc["frames"][0]["grid"] = {"units": "degrees", "style": "ticks"}
    layout = table.send("POST", "maps/draw/page", body={"document": doc})
    grid = layout["grids"]["main"]
    assert grid["width"] == 188 and grid["x"] == 6 and "<svg" in grid["svg"]


def test_a_page_is_laid_out_with_drawings_of_its_parts(table: Table) -> None:
    layout = table.send("POST", "maps/draw/page", body={"document": page_of()})
    (frame,) = layout["frames"]
    assert (frame["x"], frame["y"], frame["width"], frame["height"]) == (10, 22, 180, 100)
    parts = {part["id"]: part for part in layout["elements"]}
    assert set(parts) == {"title", "bar", "north"}
    assert (parts["title"]["x"], parts["title"]["y"]) == (10, 10)
    assert parts["north"]["x"] + parts["north"]["width"] == pytest.approx(190)
    assert all(part["svg"].startswith("<?xml") for part in parts.values())


def test_a_map_is_drawn_for_the_screen(table: Table) -> None:
    uids = table.datasets()
    document = page_of(uids["a"], str(uuid4()))
    body = {"document": document, "frame": "main", "pixels": 360}
    answer = table.send("POST", "maps/draw/frame", body=body)
    picture = Image.open(io.BytesIO(base64.b64decode(answer["image"])))
    assert picture.size == (360, 200)
    assert np.asarray(picture.convert("RGBA"))[..., 3].any()  # the raster is there
    assert answer["crs"] == "EPSG:3763"  # the system of the data
    assert "Portugal" in answer["crs_name"]
    assert answer["scale"] == 10_000 and abs(answer["north"]) < 2
    assert answer["problems"] == [{"layer": "r1", "problem": "The data cannot be reached at the "
                                   "moment.", "passing": True}]  # fmt: skip

    later = table.send("POST", "maps/draw/frame", body={**body, "channel": "w1", "number": 2})
    earlier = table.send("POST", "maps/draw/frame", body={**body, "channel": "w1", "number": 1})
    assert later["image"] and earlier["image"] is None
    table.send("POST", "maps/draw/frame", 404, {**body, "frame": "other"})
    # A narrow and high map would be drawn with billions of pixels.
    document["frames"][0]["box"]["width"] = 0.01
    refused = table.send("POST", "maps/draw/frame", 400, {**body, "document": document})
    assert "too many pixels" in refused["detail"]


def test_a_map_is_fitted_to_its_layers(table: Table) -> None:
    uids = table.datasets()
    fitted = table.send("POST", "maps/fit", body={"document": page_of(uids["b"]), "frame": "main"})
    assert fitted["crs"] == "EPSG:3763"
    assert fitted["scale"] in (7_500, 10_000, 12_500, 15_000)
    lon, lat = Transformer.from_crs("EPSG:3763", "EPSG:4326", always_xy=True).transform(
        fixtures.LISBON[0] + 750, fixtures.LISBON[1] - 500
    )
    assert fitted["centre"] == pytest.approx([lon, lat], abs=1e-4)
    nothing = {"document": page_of(str(uuid4())), "frame": "main"}
    assert "known place" in table.send("POST", "maps/fit", 400, nothing)["detail"]


def test_others_may_draw_when_changes_are_limited(table: Table) -> None:
    table.send("PATCH", "network", body={"changes_from_host_only": True})
    guest = TestClient(table.client.app, base_url=BASE, client=GUEST)
    assert guest.post("/api/maps/draw/page", json={"document": page_of()}).status_code == 200
    fit = {"document": page_of(table.datasets()["a"]), "frame": "main"}
    assert guest.post("/api/maps/fit", json=fit).status_code == 200


def test_a_map_is_made_from_datasets_and_fitted_to_them(table: Table) -> None:
    uids = table.datasets()
    made = table.send("POST", "maps/from-datasets", 201, {"what": {"uids": [uids["a"]]}})
    assert made["name"] == "a"
    document = table.send("GET", f"maps/{made['uid']}")["document"]
    (layer,) = document["layers"]
    assert layer["style"] is not None
    assert (layer["kind"], layer["dataset"]) == ("raster", uids["a"])
    (frame,) = document["frames"]
    assert 3_000 <= frame["scale"] <= 7_500 and frame["crs"] is None  # 1 km on 217 mm
    lon, lat = Transformer.from_crs("EPSG:3763", "EPSG:4326", always_xy=True).transform(
        fixtures.LISBON[0] + 500, fixtures.LISBON[1] - 250
    )
    assert frame["centre"] == pytest.approx([lon, lat], abs=1e-4)
    kinds = [element["kind"] for element in document["elements"]]
    assert set(kinds) == {"title", "scale_bar", "scale", "north_arrow", "legend"}
    assert document["elements"][0]["text"] == "a"

    both = table.send("POST", "maps/from-datasets", 201, {"what": {"uids": list(uids.values())}})
    assert both["name"] == "New map"
    empty = table.send("POST", "maps/from-datasets", 201, {})
    assert table.send("GET", f"maps/{empty['uid']}")["document"]["layers"] == []
    assert table.send("GET", "changes")[0]["what"] == "map-made"


def test_datasets_are_added_on_top_once(table: Table) -> None:
    uids = table.datasets()
    made = table.send("POST", "maps/from-datasets", 201, {"what": {"uids": [uids["a"]]}})
    saved = table.send("POST", f"maps/{made['uid']}/layers", body={
        "what": {"uids": [uids["b"], uids["a"]]}})  # fmt: skip
    assert saved["revision"] == 2
    layers = table.send("GET", f"maps/{made['uid']}")["document"]["layers"]
    assert [layer["dataset"] for layer in layers] == [uids["b"], uids["a"]]
    assert len({layer["id"] for layer in layers}) == 2
    old = {"what": {"uids": [uids["b"]]}, "revision": 1}
    table.send("POST", f"maps/{made['uid']}/layers", 409, old)


def test_palette_catalogue(table: Table) -> None:
    for name in ("Paired", "vik"):
        result = table.client.get(f"/api/maps/colours/{name}")
        assert Image.open(io.BytesIO(result.content)).size == (360, 40)
    rows = table.send("GET", "maps/colours")
    assert len(rows) >= 35
    assert sum(r["family"] == "categorical" for r in rows) == 5
    assert {"land", "health", "values", "viridis"} <= {r["name"] for r in rows}


def test_logo_upload_copy_delete_and_undo(table: Table) -> None:
    uid = table.make()["uid"]
    url = f"/api/maps/{uid}/pictures"
    assert table.client.post(url, content=b"<svg><script/></svg>").status_code == 400
    assert table.client.post(url, content=b"x" * 5000001).status_code == 413
    for fmt in ["PNG", "JPEG"]:
        data = io.BytesIO()
        Image.new("RGB", (30, 15), "red").save(data, format=fmt)
        response = table.client.post(url, content=data.getvalue())
        assert response.status_code == 201, response.text
    key = response.json()["picture"]
    table.save(uid, 1, elements=[{"kind": "logo", "id": "brand", "picture": key}])
    copy = table.send("POST", f"maps/{uid}/copy", 201)
    removed = table.send("DELETE", f"maps/{uid}")
    table.undo(removed)
    ids = []
    for one in [uid, copy["uid"]]:
        doc = table.send("GET", f"maps/{one}")["document"]
        ids.append(doc["elements"][0]["picture"])
        logo = table.send("POST", "maps/draw/page", body={"document": doc})["elements"][0]
        assert (logo["width"], logo["height"]) == (24, 12)
        assert "image/png" in logo["svg"]
    assert ids[0] != ids[1]


def test_personal_layout_and_style_undo(table: Table) -> None:
    uid = table.datasets()["a"]
    body = {"what": {"uids": [uid]}}

    def make() -> Any:
        made = table.send("POST", "maps/from-datasets", 201, body)
        return table.send("GET", "maps/" + made["uid"])["document"]

    doc = make()
    layer = doc["layers"][0]
    layer["opacity"] = 0.37
    path = "maps/styles/" + uid
    saved = table.send("PUT", path, 200, layer)
    assert table.send("GET", path)
    assert make()["layers"][0]["opacity"] == 0.37
    deleted = table.send("DELETE", path)
    assert not table.send("GET", path)
    table.undo(deleted)
    assert table.send("GET", path)
    table.undo(saved)
    assert make()["layers"][0]["opacity"] == 1
    doc["page"]["height"] = 270
    doc["frames"][0]["centre"] = [5, 4]
    doc["frames"][0]["hidden_layers"] = [layer["id"]]
    kept = table.send("POST", "maps/layouts", 200, {"name": "Field", "document": doc})
    layouts = table.send("GET", "maps/layouts")
    assert len(layouts) == 1
    address = "maps/layouts/" + str(layouts[0]["id"])
    other = make()
    result = table.send("POST", address, 200, {"document": other})
    assert result["layers"] == other["layers"]
    assert result["page"]["height"] == 270 and not result["frames"][0]["hidden_layers"]
    assert result["frames"][0]["centre"] == other["frames"][0]["centre"]
    removed = table.send("DELETE", address)
    assert not table.send("GET", "maps/layouts")
    table.undo(removed)
    assert table.send("GET", "maps/layouts") == layouts
    table.undo(kept)
    assert not table.send("GET", "maps/layouts")


def test_invalid_style_upload(table: Table) -> None:
    for payload, status in [(b" " * 2000001, 413), (b"<!DOCTYPE qgis><qgis/>", 422)]:
        assert table.client.post("/api/maps/qml", content=payload).status_code == status


def test_the_maps_of_a_dataset_are_known_before_it_goes(table: Table) -> None:
    uids = table.datasets()
    first = table.make("First", layers=[raster(uids["a"])])["uid"]
    table.make("Second", layers=[{"id": "f", "kind": "footprints", "datasets": [uids["a"]]}])
    table.make("Third", layers=[raster(uids["b"])])

    def names(address: str) -> set[str]:
        return {entry["name"] for entry in table.send("GET", f"maps/{address}")}

    assert names(f"showing/{uids['a']}") == {"First", "Second"}
    assert names(f"losing?source={table.source}") == {"First", "Second", "Third"}
    assert names("losing?missing=true") == set() and names("losing") == set()
    (table.folder / "old/a.tif").unlink()
    table.scan()
    assert names("losing?missing=true") == {"First", "Second"}
    table.send("DELETE", f"maps/{first}")
    assert names(f"showing/{uids['a']}") == {"Second"}


def test_the_list_has_small_pictures_that_follow_the_map(table: Table) -> None:
    uid = table.datasets()["a"]
    made = table.send("POST", "maps/from-datasets", 201, {"what": {"uids": [uid]}})["uid"]

    def picture() -> bytes:
        answer = table.client.get(f"/api/maps/{made}/picture")
        assert (answer.status_code, answer.headers["content-type"]) == (200, "image/png")
        return answer.content

    first = picture()
    assert Image.open(io.BytesIO(first)).size == (360, 255)
    assert picture() == first
    document = table.send("GET", f"maps/{made}")["document"]
    document["elements"][0]["text"] = "Something else"
    table.save(made, 1, **document)
    assert picture() != first


def test_data_without_a_place_is_not_a_silent_blank_page(table: Table) -> None:
    fixtures.write_raster(table.folder / "nowhere.tif", epsg=None)
    table.scan()
    uid = table.datasets()["nowhere"]
    made = table.send("POST", "maps/from-datasets", 201, {"what": {"uids": [uid]}})
    opened = table.send("GET", f"maps/{made['uid']}")["document"]
    opened["layers"] = [{"id": "f", "kind": "footprints", "datasets": [uid]}]
    table.send("PUT", f"maps/{made['uid']}", body={"revision": 1, "document": opened})
    body = {"document": opened, "frame": opened["frames"][0]["id"], "pixels": 64}
    drawn = table.send("POST", "maps/draw/frame", body=body)
    assert "does not know where" in drawn["problems"][0]["problem"]
    found = table.send("POST", "maps/check", body={"map": made["uid"]})
    assert [one["reason"] for one in found if one["kind"] == "layer"] == ["coordinates"]


def test_a_picture_made_while_the_data_is_away_is_not_kept(table: Table) -> None:
    layers = [raster(table.datasets()["b"])]
    made = table.send("POST", "maps/from-datasets", 201, {"what": {"uids": [layers[0]["dataset"]]}})
    address = f"/api/maps/{made['uid']}/picture"
    away = table.folder.with_name("away")
    table.client.app.state.services.layers.close_idle()  # type: ignore[attr-defined]
    table.folder.rename(away)
    without = table.client.get(address)
    table.client.app.state.services.layers.close_idle()  # type: ignore[attr-defined]
    assert without.status_code == 200 and without.headers["cache-control"] == "no-store"
    away.rename(table.folder)
    table.scan()  # on a slow computer, the source may have been marked as not reachable meanwhile
    with_data = table.client.get(address)
    assert with_data.content != without.content
    assert "max-age" in with_data.headers["cache-control"]


def test_odd_texts_and_places_are_answered(table: Table) -> None:
    title = {"id": "t", "kind": "title", "text": "One\x00 two\x07"}
    made = table.make("Odd", elements=[title])
    opened = table.send("GET", f"maps/{made['uid']}")
    assert opened["document"]["elements"][0]["text"] == "One two"
    raw = b'{"document": {"elements": [{"id": "t", "kind": "title", "text": "a\\ud800b"}]}}'
    answer = table.client.post(
        "/api/maps/draw/page", content=raw, headers={"Content-Type": "application/json"}
    )
    assert answer.status_code in (200, 422)

    # A main map whose system cannot show its centre, and a small map that shows where it lies.
    frames = [
        {"id": "main", "box": {"width": 100, "height": 80}, "centre": [0, 90], "scale": 1e6,
         "crs": "EPSG:3857"},
        {"id": "where", "role": "locator", "parent": "main", "box": {"width": 30, "height": 30},
         "centre": [0, 0], "scale": 1e8},
    ]  # fmt: skip
    for frame in ("main", "where"):
        body = {"document": {"frames": frames}, "frame": frame, "pixels": 100, "channel": "c",
                "number": 1, "online": False}  # fmt: skip
        answer = table.client.post("/api/maps/draw/frame", json=body)
        assert answer.status_code in (200, 400), answer.text
