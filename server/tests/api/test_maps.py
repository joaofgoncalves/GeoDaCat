"""Maps of the composer through the API: saving, undo, backups, and data that moves."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import fixtures
import pytest
from api_helpers import BASE, GUEST, HOST, wait_until_idle
from fastapi.testclient import TestClient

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
