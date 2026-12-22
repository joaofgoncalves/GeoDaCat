"""Backups by hand and by schedule, and going back to one."""

import shutil
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from api_helpers import BASE, HOST, wait_for, wait_until_idle
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.backup import service
from geodacat.backup.service import BEFORE_RESTORE, BY_HAND, BY_SCHEDULE, Backups, BackupSettings
from geodacat.catalog import backup as copying
from geodacat.catalog.database import Catalogue, CatalogueError, migrate
from geodacat.composer import store
from geodacat.composer.model import MapDocument
from geodacat.config import Settings
from geodacat.crawl.schedule import Schedule
from geodacat.errors import Refused
from geodacat.organise import changes, projects, searches
from geodacat.search.query import Query


@pytest.fixture
def backups(tmp_path: Path) -> Iterator[Backups]:
    with Catalogue(tmp_path / "ours") as catalogue:
        yield Backups(catalogue, tmp_path / "ours")


def add_project(catalogue: Catalogue, name: str) -> None:
    with catalogue.write() as db, changes.recorded(db, "project-made"):
        projects.add(db, name)


def content(client: TestClient) -> dict[str, Any]:
    """The catalogue as a user sees it."""
    found = client.post("/api/search", json={"facets": True, "limit": 500}).json()
    details = []
    for item in found["items"]:
        details.append(client.get(f"/api/datasets/{item['uid']}").json())
        for part in (item, details[-1]):  # drawn again, so only the moment differs
            part.pop("preview_version")
    return {
        "found": found,
        "details": details,
        "projects": client.get("/api/projects").json(),
        "tags": client.get("/api/tags").json(),
        "searches": client.get("/api/searches").json(),
        "maps": client.get("/api/maps").json(),
        "changes": client.get("/api/changes").json(),
    }


def test_restoring_gives_back_the_same_catalogue(demo: Path, tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(demo)}).json()["id"]
        wait_until_idle(client, source)
        items = client.post("/api/search", json={}).json()["items"]
        what = {"uids": [item["uid"] for item in items[:3]]}
        client.post("/api/tags/change", json={"what": what, "add": ["important"]})
        client.post("/api/projects/from-folders", json={"source": source})
        client.post("/api/searches", json={"name": "S", "query": {"source": source}})
        client.post("/api/maps", json={"name": "M"})
        edit = {"what": what, "edit": {"credit": "Me"}}
        assert client.post("/api/datasets/edit", json=edit).is_success
        before = content(client)

        made = client.post("/api/backups")
        assert made.status_code == 201
        (copy,) = made.json()["backups"]
        assert copy["reason"] == BY_HAND
        inside = client.get(f"/api/backups/{copy['name']}").json()
        assert inside["datasets"] == len(before["details"])
        assert (inside["tags"], inside["projects"]) == (1, len(before["projects"]))

        # An accident. The network settings belong to the computer, so they stay as they are.
        client.patch("/api/network", json={"changes_from_host_only": True})
        assert client.delete(f"/api/sources/{source}").status_code == 204
        wait_for(lambda: client.post("/api/search", json={}).json()["total"] == 0)
        shutil.rmtree(settings.thumbs)
        after_accident = content(client)

        assert client.post(f"/api/backups/{copy['name']}/restore").status_code == 204
        wait_until_idle(client, source)
        assert content(client) == before
        assert client.get("/api/network").json()["changes_from_host_only"] is True
        picture = next(i["uid"] for i in before["found"]["items"] if i["preview"] == "ready")
        assert client.get(f"/api/datasets/{picture}/preview").status_code == 200

        # And back again, because restoring can be a mistake too.
        names = [b["name"] for b in client.get("/api/backups").json()["backups"]]
        undo = next(name for name in names if "before restoring" in name)
        assert client.post(f"/api/backups/{undo}/restore").status_code == 204
        assert content(client) == after_accident


def test_maps_and_searches_are_news_for_a_backup(backups: Backups) -> None:
    def is_news(work: Callable[[sqlite3.Connection], object]) -> bool:
        backups._remember(backups._state())
        assert not backups.has_news()
        with backups.catalogue.write() as db:
            work(db)
        return backups.has_news()

    uids: list[str] = []
    assert is_news(lambda db: uids.append(store.add(db, "M", MapDocument())))
    assert is_news(lambda db: store.save(db, uids[0], MapDocument(), 1))
    assert is_news(lambda db: store.rename(db, uids[0], "N"))
    assert is_news(lambda db: store.remove(db, uids))
    assert is_news(lambda db: searches.add(db, "S", Query(), searches.View()))


def test_backups_by_the_clock(backups: Backups) -> None:
    backups.change(BackupSettings(schedule=Schedule(every="hours", hours=1), keep=2))
    moment = datetime.now().astimezone()
    backups.look_at_clock(moment + timedelta(minutes=1))
    assert [copy.reason for copy in backups.listed()] == [BY_SCHEDULE]
    backups.look_at_clock(moment + timedelta(hours=2))
    assert len(backups.listed()) == 1  # nothing has changed since
    add_project(backups.catalogue, "New")
    backups.look_at_clock(moment + timedelta(minutes=30))
    assert len(backups.listed()) == 1  # not due yet
    for number in range(3):
        add_project(backups.catalogue, f"More {number}")
        time.sleep(1.01)  # the name has seconds
        backups.look_at_clock(moment + timedelta(hours=2))
    assert len(backups.listed()) == 2  # only the newest are kept
    backups.make()
    assert len(backups.listed()) == 3  # those made by hand do not count


def test_a_backup_that_fails_says_so(
    backups: Backups, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "Copies"
    backups.change(BackupSettings(folder=f'"{target}"'))
    assert backups.folder == target
    monkeypatch.setattr(service, "backup", lambda *_: (_ for _ in ()).throw(OSError("no room")))
    backups.look_at_clock(datetime.now().astimezone() + timedelta(days=2))
    assert backups.problem == "The last backup failed: no room"
    for folder, reason in (
        ("Copies", "full path"),
        (str(tmp_path / "ours/catalogue.sqlite"), "write"),
    ):
        with pytest.raises(Refused, match=reason):
            backups.change(BackupSettings(folder=folder))


def test_a_network_drive_gets_a_finished_file(
    backups: Backups, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "NAS"
    monkeypatch.setattr(copying, "on_network", lambda folder: folder == target)
    backups.change(BackupSettings(folder=str(target)))
    file = backups.make()
    assert [f.name for f in target.iterdir()] == [file.name]
    assert list(backups.workshop.iterdir()) == []
    assert backups.contents(file.name).datasets == 0

    monkeypatch.setattr("shutil.copyfile", lambda a, b: b.write_bytes(b"half"))
    with pytest.raises(OSError, match="differs"):
        backups.make()
    assert [f.name for f in target.iterdir()] == [file.name]


def test_only_whole_catalogues_are_restored(backups: Backups) -> None:
    add_project(backups.catalogue, "Mine")
    good = backups.make()
    broken = good.with_name("catalogue 2020-01-01 000000 by hand.sqlite")
    broken.write_bytes(good.read_bytes()[:9000])
    foreign = good.with_name("catalogue 2020-01-02 000000 by hand.sqlite")
    sqlite3.connect(foreign).close()
    newer = good.with_name("catalogue 2020-01-03 000000 by hand.sqlite")
    shutil.copy(good, newer)
    with sqlite3.connect(newer) as db:
        db.execute("PRAGMA user_version = 999")
    db.close()
    calls: list[str] = []
    for file in (broken, foreign, newer):
        with pytest.raises(Refused):
            backups.restore(file.name, lambda: calls.append("pause"), lambda: calls.append("on"))
    with pytest.raises(Refused, match="no longer"):
        backups.restore("..\\catalogue.sqlite", lambda: None, lambda: None)
    assert calls == []  # nothing was touched
    with backups.catalogue.read() as db:
        assert [p["name"] for p in projects.listed(db)] == ["Mine"]


def test_a_fault_in_the_middle_leaves_the_present_catalogue(
    backups: Backups, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = backups.make()
    add_project(backups.catalogue, "Newer than the backup")
    tries: list[int] = []

    def fail_once(db: sqlite3.Connection) -> None:
        tries.append(1)
        if len(tries) == 1:
            raise sqlite3.OperationalError("power cut")
        migrate(db)

    monkeypatch.setattr(service, "migrate", fail_once)
    calls: list[str] = []
    with pytest.raises(Refused, match="could not be restored"):
        backups.restore(old.name, lambda: calls.append("pause"), lambda: calls.append("on"))
    assert calls == ["pause", "on"]
    with backups.catalogue.read() as db:
        assert [p["name"] for p in projects.listed(db)] == ["Newer than the backup"]


def test_only_one_backup_is_restored_at_a_time(backups: Backups) -> None:
    file = backups.make()

    def meanwhile() -> None:
        with pytest.raises(Refused, match="Another backup"):
            backups.restore(file.name, lambda: None, lambda: None)

    backups.restore(file.name, meanwhile, lambda: None)
    backups.restore(file.name, lambda: None, lambda: None)  # and afterwards again


def test_a_backup_of_an_older_version_is_brought_up_to_date(backups: Backups) -> None:
    backups.own_folder.mkdir(exist_ok=True)
    file = backups.own_folder / "catalogue 2026-01-01 000000 before version 6.sqlite"
    db = sqlite3.connect(file, isolation_level=None)
    db.execute("PRAGMA application_id = 0x47444354")
    migrate(db, target=5)
    db.execute("INSERT INTO source (uid, path, name, created_at) VALUES ('s', 'D:', 'Old', '')")
    db.close()
    inside = backups.contents(file.name)
    assert (inside.version, inside.sources, inside.tags) == (5, 1, 0)
    backups.restore(file.name, lambda: None, lambda: None)
    with backups.catalogue.read() as read:
        assert read.execute("PRAGMA user_version").fetchone()[0] >= 6
        assert read.execute("SELECT name FROM source").fetchall()[0][0] == "Old"


@pytest.mark.parametrize("fault", ["no database", "half of it"])
def test_a_damaged_catalogue_is_replaced_by_a_backup(tmp_path: Path, fault: str) -> None:
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    file = settings.data_dir / "catalogue.sqlite"
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get("/api/rescue").json() == {"is_damaged": False, "backups": []}
        assert client.post("/api/rescue", json={}).status_code == 400
        client.post("/api/projects", json={"name": "Rivers"})
        assert client.post("/api/backups").status_code == 201
    broken = b"nothing of use" * 500 if fault == "no database" else file.read_bytes()[:3000]
    file.write_bytes(broken)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        answer = client.get("/api/sources")
        assert answer.status_code == 503 and "damaged" in answer.json()["detail"]
        found = client.get("/api/rescue").json()
        assert found["is_damaged"] and len(found["backups"]) == 1
        assert client.post("/api/rescue", json={"backup": "x"}).status_code == 404
        assert client.get("/api/sources").status_code == 503
        name = found["backups"][0]["name"]
        assert client.post("/api/rescue", json={"backup": name}).status_code == 204
        assert [p["name"] for p in client.get("/api/projects").json()] == ["Rivers"]
        assert client.get("/api/health").json()["problem"] is None
        assert client.get("/api/rescue").json()["is_damaged"] is False
    (kept,) = settings.data_dir.glob("damaged */catalogue.sqlite")
    assert kept.read_bytes() == broken


def test_without_a_backup_an_empty_catalogue(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    (settings.data_dir / "catalogue.sqlite").write_bytes(b"nothing of use" * 500)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get("/api/rescue").json() == {"is_damaged": True, "backups": []}
        guest = TestClient(client.app, base_url=BASE, client=("192.168.1.9", 4000))
        assert guest.post("/api/rescue", json={}).status_code == 403
        assert client.post("/api/rescue", json={}).status_code == 204
        assert client.get("/api/sources").json() == []


def test_the_oldest_copy_can_be_restored_too(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        folder = settings.data_dir / "backups"
        client.post("/api/projects", json={"name": "Rivers"})
        client.post("/api/backups")
        (made,) = folder.glob("*.sqlite")
        oldest = f"catalogue 2020-01-01 000000 {BEFORE_RESTORE}.sqlite"
        for name in (oldest, *(oldest.replace("2020", str(y)) for y in (2021, 2022))):
            shutil.copyfile(made, folder / name)
        client.post("/api/projects", json={"name": "Later"})
        assert client.post(f"/api/backups/{oldest}/restore").status_code == 204
        assert [p["name"] for p in client.get("/api/projects").json()] == ["Rivers"]
        assert (folder / oldest).exists()


def test_an_upgrade_that_fails_again_and_again_keeps_the_first_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Catalogue(tmp_path).close()
    with closing(sqlite3.connect(tmp_path / "catalogue.sqlite")) as db:
        db.execute("PRAGMA user_version = 13")
        db.execute("DROP TRIGGER map_update")
        db.execute("DROP TRIGGER map_delete")
        db.execute("DROP INDEX map_project")
        db.execute("ALTER TABLE map DROP COLUMN project_id")
        db.execute("ALTER TABLE source DROP COLUMN service")
        db.execute("ALTER TABLE source DROP COLUMN shelf")
        for when in ("UPDATE", "DELETE"):  # as version 13 left it, as far as the next one minds
            db.execute(f"CREATE TRIGGER map_{when} AFTER {when} ON map BEGIN SELECT 1; END")

    def full(_: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as patched:
        patched.setattr("geodacat.catalog.database.migrate", full)
        for _ in range(8):
            with pytest.raises(CatalogueError, match="disk is full"):
                Catalogue(tmp_path)
    assert len(list((tmp_path / "backups").iterdir())) == 1
    Catalogue(tmp_path).close()
    assert not (tmp_path / "catalogue.upgrading").exists()
