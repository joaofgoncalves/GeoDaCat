"""Erasing the whole catalogue: all of it, nothing else, and never half of it."""

import os
import sqlite3
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event, Thread
from typing import Any

import fixtures
import pytest
from api_helpers import BASE, GUEST, HOST, wait_for, wait_until_idle
from fastapi.testclient import TestClient

from geodacat import secrets
from geodacat.api import erasing as erasing_api
from geodacat.api.app import create_app
from geodacat.backup import erasing, service
from geodacat.backup.service import BEFORE_ERASING, BY_HAND, Backups, BackupSettings
from geodacat.catalog.database import Catalogue
from geodacat.config import Settings
from geodacat.crawl import scan
from geodacat.crawl.listing import Folder, walk
from geodacat.errors import Refused
from geodacat.organise import changes, projects

DATABASE = "postgresql://ana@db.example:5432/gis"


@pytest.fixture(autouse=True)
def forgotten(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Passwords that Windows was told to forget. The real ones are left alone."""
    addresses: list[str] = []
    monkeypatch.setattr(secrets, "forget", addresses.append)
    monkeypatch.setattr(secrets, "load", lambda address: None)
    return addresses


@pytest.fixture
def backups(tmp_path: Path) -> Iterator[Backups]:
    with Catalogue(tmp_path / "ours") as catalogue:
        with catalogue.write() as db, changes.recorded(db, "project-made"):
            projects.add(db, "Rivers")
        yield Backups(catalogue, tmp_path / "ours")


def names(backups: Backups) -> list[str]:
    with backups.catalogue.read() as db:
        return [project["name"] for project in projects.listed(db)]


def note(catalogue: Catalogue) -> object:
    with catalogue.read() as db:
        return db.execute("SELECT value FROM setting WHERE key = ?", (erasing.KEY,)).fetchone()


def erase(client: TestClient, backups: str) -> Any:
    return client.post("/api/catalogue/erase", json={"sure": True, "backups": backups})


def fill(client: TestClient, folder: Path) -> int:
    """Something of everything that people add."""
    source = int(client.post("/api/sources", json={"path": str(folder)}).json()["id"])
    wait_until_idle(client, source)
    items = client.post("/api/search", json={}).json()["items"]
    what = {"uids": [item["uid"] for item in items[:3]]}
    for address, body in (
        ("tags/change", {"what": what, "add": ["important"]}),
        ("datasets/edit", {"what": what, "edit": {"credit": "Me"}}),
        ("projects", {"name": "Rivers"}),
        ("searches", {"name": "Mine", "query": {"source": source}}),
        ("maps", {"name": "First map"}),
    ):
        answer = client.post(f"/api/{address}", json=body)
        assert answer.is_success, answer.text
    return source


def test_everything_goes_and_a_backup_brings_it_back(
    demo: Path, settings: Settings, forgotten: list[str]
) -> None:
    ours = settings.data_dir
    before = fixtures.snapshot(demo)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = fill(client, demo)
        catalogue: Catalogue = client.app.state.services.catalogue  # type: ignore[attr-defined]
        with catalogue.write() as db:
            db.execute(
                """INSERT INTO source (uid, path, name, created_at, paused)
                   VALUES ('d', ?, 'GIS', '', 1)""",
                (DATABASE,),
            )
        (ours / "services").mkdir(exist_ok=True)
        (ours / "services/one.json.gz").write_bytes(b"x")
        (ours / "map-tiles.sqlite").write_bytes(b"x")
        client.patch("/api/network", json={"changes_from_host_only": True})
        inside = client.get("/api/catalogue").json()
        found = client.post("/api/search", json={}).json()["total"]
        assert (inside["sources"], inside["datasets"]) == (2, found)
        assert [inside[k] for k in ("described", "tags", "projects", "searches", "maps")] == [
            3, 1, 1, 1, 1,
        ]  # fmt: skip
        assert (inside["backups"], inside["backup_folders"]) == (0, [])
        assert list(settings.thumbs.glob("*/*.webp"))

        assert erase(client, "make").json() == {"left": []}

        for place in ("sources", "projects", "tags", "searches", "maps", "changes"):
            assert client.get(f"/api/{place}").json() == [], place
        assert client.post("/api/search", json={}).json()["total"] == 0
        assert client.get("/stac/collections").json()["collections"] == []
        assert forgotten == [DATABASE]
        assert not list((ours / "services").iterdir()) and not (ours / "map-tiles.sqlite").exists()
        wait_for(lambda: not list(settings.thumbs.glob("*/*.webp")))
        words = "important", "First map", demo.name, DATABASE
        kept = b"".join(file.read_bytes() for file in ours.glob("catalogue.sqlite*"))
        assert not [word for word in words if word.encode() in kept]
        assert note(catalogue) is None
        # What belongs to the computer stays, and so do the files.
        assert client.get("/api/network").json()["changes_from_host_only"] is True
        assert fixtures.snapshot(demo) == before

        # The empty catalogue works at once.
        again = client.post("/api/sources", json={"path": str(demo)}).json()["id"]
        wait_until_idle(client, again)
        assert client.post("/api/search", json={}).json()["total"] == found

        (copy,) = client.get("/api/backups").json()["backups"]
        assert copy["reason"] == BEFORE_ERASING
        assert client.post(f"/api/backups/{copy['name']}/restore").status_code == 204
        wait_until_idle(client, source)
        inside.update(client.get("/api/catalogue").json() | {"backups": 0, "backup_folders": []})
        assert inside["described"] == 3 and inside["sources"] == 2
        assert [p["name"] for p in client.get("/api/projects").json()] == ["Rivers"]


def test_only_a_complete_request_from_this_computer_erases(client: TestClient) -> None:
    client.post("/api/projects", json={"name": "Rivers"})
    for body in ({}, {"sure": True}, {"backups": "keep"}, {"sure": False, "backups": "keep"},
                 {"sure": True, "backups": "whatever"}):  # fmt: skip
        assert client.post("/api/catalogue/erase", json=body).status_code == 422
    guest = TestClient(client.app, base_url=BASE, client=GUEST)
    assert erase(guest, "keep").status_code == 403
    assert guest.get("/api/catalogue").status_code == 403
    page = {"Origin": "http://elsewhere.example"}
    wanted = {"sure": True, "backups": "keep"}
    assert client.post("/api/catalogue/erase", json=wanted, headers=page).status_code == 403
    assert len(client.get("/api/projects").json()) == 1


def test_the_backups_can_go_too(backups: Backups, monkeypatch: pytest.MonkeyPatch) -> None:
    home, folder = backups.home, backups.own_folder
    made = backups.make(BY_HAND)
    (folder / "catalogue 2026-01-01 000000 by hand.part").write_bytes(b"half")
    (folder / "thesis.docx").write_bytes(b"not ours")
    for aside in ("damaged 2026-01-01 000000", "damaged 2026-01-02 000000"):
        (home / aside).mkdir()
        (home / aside / "catalogue.sqlite").write_bytes(b"old")
    (home / "damaged 2026-01-02 000000/notes.txt").write_bytes(b"not ours")
    held = folder / "catalogue 2026-01-02 000000 by hand.sqlite"
    held.write_bytes(b"in use")
    if os.name != "nt":  # which deletes a file that is open
        deleted = Path.unlink

        def unlink(file: Path, missing_ok: bool = False) -> None:
            if file == held:
                raise PermissionError(1, "Operation not permitted", str(file))
            deleted(file, missing_ok)

        monkeypatch.setattr(Path, "unlink", unlink)
    with held.open("rb"):  # Windows does not delete a file that is open
        left = backups.erase("delete", lambda: True, lambda: None)
    assert left == [str(held)]
    assert not made.exists()
    assert sorted(file.name for file in folder.iterdir()) == [held.name, "thesis.docx"]
    assert [file.name for file in home.glob("damaged */*")] == ["notes.txt"]
    assert names(backups) == []
    assert not backups.has_news()  # so that no copy of nothing pushes out another


def test_backups_on_a_drive_that_is_away_do_not_stay_unnoticed(
    backups: Backups, tmp_path: Path
) -> None:
    away = tmp_path / "USB"
    backups.change(BackupSettings(folder=str(away)))
    made = backups.make(BY_HAND)
    away.rename(tmp_path / "unplugged")
    with pytest.raises(Refused, match="cannot be reached"):
        backups.erase("delete", lambda: True, lambda: None)
    assert names(backups) == ["Rivers"]
    (tmp_path / "unplugged").rename(away)
    assert backups.erase("delete", lambda: True, lambda: None) == []
    assert not made.exists() and names(backups) == []
    assert backups.folder == away  # where backups go belongs to the computer


def test_backups_stay_when_they_shall(backups: Backups) -> None:
    made = backups.make(BY_HAND)
    assert backups.erase("keep", lambda: True, lambda: None) == []
    assert [copy.file for copy in backups.listed()] == [made]
    assert names(backups) == []


def test_without_the_wanted_backup_nothing_is_erased(
    backups: Backups, monkeypatch: pytest.MonkeyPatch, forgotten: list[str]
) -> None:
    def full(*_: object) -> None:
        raise OSError("no room")

    calls: list[str] = []
    monkeypatch.setattr(service, "backup", full)
    with pytest.raises(Refused, match="nothing was erased: no room"):
        backups.erase("make", lambda: True, lambda: calls.append("on"))
    assert (names(backups), calls, forgotten) == (["Rivers"], ["on"], [])


def test_a_fault_in_the_middle_leaves_the_catalogue_as_it_was(
    backups: Backups, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = backups.make(BY_HAND)

    def broken(db: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(erasing, "migrate", broken)
    with pytest.raises(Refused, match="could not be erased"):
        backups.erase("delete", lambda: True, lambda: None)
    assert names(backups) == ["Rivers"] and made.exists() and note(backups.catalogue) is None


def test_the_next_start_finishes_what_a_power_cut_left(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, forgotten: list[str]
) -> None:
    ours = settings.data_dir
    (ours / "services").mkdir()
    (ours / "services/one.json.gz").write_bytes(b"x")
    old = settings.thumbs / "ab/oldab.webp"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"x")
    with Catalogue(ours) as catalogue:
        with catalogue.write() as db:
            db.execute(
                "INSERT INTO source (uid, path, name, created_at) VALUES ('d', ?, 'GIS', '')",
                (DATABASE,),
            )
        kept = Backups(catalogue, ours)
        made = kept.make(BY_HAND)

        def cut(_: Catalogue) -> list[str]:
            raise SystemExit

        with monkeypatch.context() as patched:
            patched.setattr(erasing, "finish", cut)
            with pytest.raises(SystemExit):
                kept.erase("delete", lambda: True, lambda: None)
    assert made.exists() and forgotten == []
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get("/api/sources").json() == []
        assert not made.exists() and forgotten == [DATABASE]
        assert not list((ours / "services").iterdir())
        wait_for(lambda: not old.exists())
        services = client.app.state.services  # type: ignore[attr-defined]
        assert note(services.catalogue) is None


def test_only_one_at_a_time(backups: Backups) -> None:
    def meanwhile() -> bool:
        with pytest.raises(Refused, match="already"):
            backups.erase("keep", lambda: True, lambda: None)
        return True

    backups.erase("keep", meanwhile, lambda: None)
    assert backups.erase("keep", lambda: True, lambda: None) == []


def slowly(step: Callable[[], object]) -> Callable[..., Iterator[Folder]]:
    """Lists a folder like a drive that takes its time."""

    def listing(*about: Any) -> Iterator[Folder]:
        for folder in walk(*about):
            step()
            yield folder

    return listing


def test_a_scan_that_runs_ends_and_writes_nothing_more(
    client: TestClient, demo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    begun = Event()

    def step() -> None:
        begun.set()
        time.sleep(0.3)

    with monkeypatch.context() as patched:
        patched.setattr(scan, "walk", slowly(step))
        client.post("/api/sources", json={"path": str(demo)})
        assert begun.wait(120)
        assert erase(client, "keep").status_code == 200
    assert client.get("/api/sources").json() == []
    # A folder that now gets the same number holds only its own files.
    small = demo.parent / "Small"
    small.mkdir(exist_ok=True)
    (small / "points.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    source = client.post("/api/sources", json={"path": str(small)}).json()["id"]
    wait_until_idle(client, source)
    items = client.post("/api/search", json={}).json()["items"]
    assert [item["name"] for item in items] == ["points"]


def test_a_drive_that_does_not_answer_keeps_the_catalogue(
    client: TestClient, demo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    begun, answers = Event(), Event()

    def step() -> None:
        begun.set()
        answers.wait(60)

    monkeypatch.setattr(erasing_api, "PATIENCE", 0.1)
    with monkeypatch.context() as patched:
        patched.setattr(scan, "walk", slowly(step))
        client.post("/api/sources", json={"path": str(demo)})
        assert begun.wait(120)
        reply = erase(client, "keep")
        assert reply.status_code == 400 and "does not answer" in reply.json()["detail"]
    assert len(client.get("/api/sources").json()) == 1
    answers.set()
    wait_until_idle(client, client.get("/api/sources").json()[0]["id"])
    monkeypatch.setattr(erasing_api, "PATIENCE", 60)
    assert erase(client, "keep").status_code == 200
    assert client.get("/api/sources").json() == []


def test_reading_goes_on_meanwhile(backups: Backups) -> None:
    """Somebody who began to read before sees the catalogue of then until the end."""
    with backups.catalogue.read() as db:
        assert db.execute("SELECT count(*) FROM collection").fetchone()[0] == 1
        done = Thread(target=backups.erase, args=("keep", lambda: True, lambda: None))
        done.start()
        time.sleep(0.5)
        assert db.execute("SELECT count(*) FROM collection").fetchone()[0] == 1
    done.join(120)
    assert not done.is_alive() and names(backups) == []
