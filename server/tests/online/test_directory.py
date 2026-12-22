"""The directory of services: complete, without doubles, and offered without asking anybody."""

from typing import Any

import demo_services
import pytest
from fastapi.testclient import TestClient

from geodacat.online import directory, fetch
from geodacat.online.address import cleaned


def test_the_files_are_complete_and_nothing_stands_there_twice() -> None:
    assert directory.faults() == []


def test_faults_are_found(monkeypatch: pytest.MonkeyPatch) -> None:
    good = directory.Listed(
        theme="sea", name="Tides", ways={"wms": "https://example.org/a"}, area="World",
        terms="CC0", use="free", checked="2026-12-22",
    )  # fmt: skip
    bad = directory.Listed(theme="moon", name="", ways={"wms": "ftp://example.org"})  # type: ignore[arg-type]
    shelf = directory.Shelf("sea", "World", "Sea", "", "", services=[good, good, bad])
    monkeypatch.setattr(directory, "shelves", lambda: (shelf,))
    found = "\n".join(directory.faults())
    for words in (
        "differ",
        "twice",
        "address of",
        "unknown theme",
        "lacks",
        "not on the web",
        "date",
    ):
        assert words in found


def test_dgt_and_copernicus_are_there() -> None:
    names = {shelf.name: 0 for shelf in directory.shelves()}
    for shelf in directory.shelves():
        names[shelf.name] += len(shelf.services)
    assert names["DGT"] > 70 and names["Copernicus"] > 350
    sections = {shelf.section for shelf in directory.shelves() if shelf.name == "Copernicus"}
    assert sections == {
        "Land", "Marine", "Atmosphere and climate", "Emergency", "Satellite scenes",
    }  # fmt: skip


def listed(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/online/directory").json()
    return found


def test_the_window_gets_it_without_asking_a_service(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_: Any, **__: Any) -> None:
        raise AssertionError("Nobody has chosen a service yet.")

    monkeypatch.setattr(fetch.Client, "get", never)
    found = listed(client)
    assert found[0]["name"] == "DGT" and found[0]["region"] == "Portugal"
    one = found[0]["services"][0]
    assert one["ways"][0]["kind"] == "wms" and one["ways"][0]["known"] is None
    assert one["use"] == "free" and one["terms"] == "CC BY 4.0"


def test_pictures_come_before_shapes() -> None:
    for shelf in directory.shelves():
        for one in shelf.services:
            kinds = list(one.ways)
            shapes = [kind in ("wfs", "features", "stac") for kind in kinds]
            assert shapes == sorted(shapes), one.name


def test_a_service_that_is_in_the_catalogue_says_so(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with demo_services.running() as web:
        address = f"{web.url}/wms?token=public"
        one = directory.Listed(theme="maps", name="Invented", ways={"wms": address})
        shelf = directory.Shelf("own", "World", "Own", "", "", services=[one])
        monkeypatch.setattr(directory, "shelves", lambda: (shelf,))
        assert listed(client)[0]["services"][0]["ways"][0]["known"] is None
        found = client.post("/api/online/find", json={"address": address, "kind": "wms"}).json()
        assert [one["kind"] for one in found] == ["wms"]
        new = {"kind": "wms", "address": cleaned(address)[0], "pasted": address, "shelf": "Own"}
        added = client.post("/api/online/services", json=new).json()
        assert listed(client)[0]["services"][0]["ways"][0]["known"] == added["id"]
