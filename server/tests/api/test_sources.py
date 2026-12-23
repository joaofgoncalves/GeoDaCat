import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import fixtures
import pytest
from api_helpers import BASE, HOST, wait_for, wait_until_idle
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.catalog import queries
from geodacat.catalog.database import Catalogue
from geodacat.config import Settings
from geodacat.crawl import scan, troubles
from geodacat.crawl.service import Crawler

TROUBLED = (sys.executable, str(Path(__file__).parents[1] / "crawl/troubled_reader.py"))


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for name in ("a.tif", "sub/b.tif"):
        fixtures.write_raster(tmp_path / "Dados" / name)
    return tmp_path / "Dados"


def add(client: TestClient, folder: Path, **options: Any) -> dict[str, Any]:
    answer = client.post("/api/sources", json={"path": str(folder), **options})
    assert answer.status_code == 201, answer.text
    return wait_until_idle(client, answer.json()["id"])


def test_add_change_and_remove_a_folder(
    client: TestClient, folder: Path, settings: Settings
) -> None:
    source = add(client, folder)
    address = f"/api/sources/{source['id']}"
    assert source["datasets"] == 2
    assert len(list(settings.thumbs.rglob("*.webp"))) == 2

    renamed = client.patch(address, json={"name": "My data"}).json()
    assert renamed["name"] == "My data"

    options = {"include": [], "exclude": ["sub\\*", " "], "max_depth": None}
    client.patch(address, json={"options": options})
    source = wait_for(lambda: s if (s := client.get("/api/sources").json()[0])["missing"] else None)
    assert source["exclude"] == ["sub/*"]

    assert client.delete(address).status_code == 204
    assert client.get("/api/sources").json() == []
    assert list(settings.thumbs.rglob("*.webp")) == []
    assert (folder / "a.tif").is_file()


def test_a_new_scan_finds_new_files(client: TestClient, folder: Path) -> None:
    source = add(client, folder)
    fixtures.write_raster(folder / "c.tif")
    assert client.post(f"/api/sources/{source['id']}/scan").status_code == 202
    wait_for(lambda: client.get("/api/sources").json()[0]["datasets"] == 3)


def test_bad_folders_are_explained(client: TestClient, folder: Path) -> None:
    for path, words in ((str(folder / "no"), "not found"), ("relative", "full path")):
        answer = client.post("/api/sources", json={"path": path})
        assert answer.status_code == 400
        assert words in answer.json()["detail"]
    for address in ("/api/sources/99", "/api/sources/99/scan"):
        method = client.post if address.endswith("scan") else client.delete
        assert method(address).status_code == 404


def test_what_cannot_be_fixed_can_be_dismissed(settings: Settings, folder: Path) -> None:
    fixtures.broken_files(folder)
    bad = "estragado/corrupt.tif"

    def dismiss(client: TestClient, source: dict[str, Any], **what: Any) -> dict[str, Any]:
        answer = client.post("/api/problems/dismiss", json={"source": source["id"], **what})
        assert answer.status_code == 204, answer.text
        found: dict[str, Any] = client.get("/api/sources").json()[0]
        return found

    def start() -> TestClient:
        return TestClient(create_app(settings), base_url=BASE, client=HOST)

    with start() as client:
        source = add(client, folder)
        assert (source["troubled"], source["dismissed"]) == (3, 0)
        files = client.get("/api/problems").json()["files"]
        one = next(f["asset_uid"] for f in files if f["path"] == bad)
        source = dismiss(client, source, group="unreadable", one=one)
        assert (source["troubled"], source["dismissed"], source["unreadable"]) == (2, 1, 3)
        # It is not tried again with the others.
        client.post(f"/api/sources/{source['id']}/retry")
        assert wait_until_idle(client, source["id"])["troubled"] == 2
    with start() as client:
        source = wait_until_idle(client, source["id"])
        assert (source["troubled"], source["dismissed"]) == (2, 1)
        assert client.get("/api/problems").json()["files"][-1]["dismissed"]
        source = dismiss(client, source, group="unreadable")
        assert (source["troubled"], source["dismissed"]) == (0, 3)
        source = dismiss(client, source, group="unreadable", one=one, dismissed=False)
        assert (source["troubled"], source["dismissed"]) == (1, 2)
        dismiss(client, source, group="unreadable")
        # A new version of the file is read, and speaks up when that fails too.
        (folder / bad).write_bytes(b"II*\x00" + b"\xff" * 300)
        client.post(f"/api/sources/{source['id']}/scan")
        assert wait_until_idle(client, source["id"])["troubled"] == 1


def test_folders_that_cannot_be_opened_can_be_dismissed(settings: Settings, folder: Path) -> None:
    with Catalogue(settings.data_dir) as catalogue, catalogue.write() as db:
        source = scan.add_source(catalogue, folder)
        for problem in ("Access is denied", "Access is denied", "The device is not ready"):
            db.execute(
                "INSERT INTO scan_run (source_id, started_at, problems) VALUES (?, '', ?)",
                (source, json.dumps([["secret", problem]])),
            )
            assert [f["dismissed"] for f in troubles.folders(db, source)] == [
                problem == "Access is denied"
                and db.execute("SELECT count(*) FROM dismissed_folder").fetchone()[0] == 1
            ]
            troubles.dismiss(db, source, "folders", "secret", True)
            assert troubles.folders(db, None)[0]["dismissed"]
        assert queries.sources(db)[0]["dismissed"] == 1
        troubles.dismiss(db, source, "folders", None, False)
        assert queries.sources(db)[0]["unlisted"] == 1


def test_picking_a_folder(client: TestClient, folder: Path) -> None:
    start = client.post("/api/browse", json={"path": ""}).json()
    assert any(f["path"] == folder.anchor for f in start["folders"])
    inside = client.post("/api/browse", json={"path": str(folder)}).json()
    assert [f["name"] for f in inside["folders"]] == ["sub"]
    assert inside["parent"] == str(folder.parent)
    assert client.post("/api/browse", json={"path": folder.anchor}).json()["parent"] == ""
    assert client.post("/api/browse", json={"path": str(folder / "no")}).status_code == 400


def test_a_catalogue_in_use_is_explained_not_a_crash(settings: Settings) -> None:
    with (
        Catalogue(settings.data_dir),
        TestClient(create_app(settings), base_url=BASE, client=HOST) as client,
    ):
        assert "Another copy" in client.get("/api/health").json()["problem"]
        answer = client.get("/api/sources")
        assert answer.status_code == 503
        assert "Another copy" in answer.json()["detail"]


def test_pausing_stops_the_reading(tmp_path: Path, folder: Path) -> None:
    with Catalogue(tmp_path / "c") as catalogue:
        source = scan.add_source(catalogue, folder)
        with catalogue.write() as db:
            db.execute("UPDATE source SET paused = 1")
        crawler = Crawler(catalogue, tmp_path / "thumbs")
        crawler.start()
        crawler.request(source)

        def states() -> set[str]:
            with catalogue.read() as db:
                return {row[0] for row in db.execute("SELECT state FROM asset")}

        wait_for(lambda: states() == {"waiting"})
        time.sleep(0.5)
        assert states() == {"waiting"}
        with catalogue.write() as db:
            db.execute("UPDATE source SET paused = 0")
        crawler.wake()
        wait_for(lambda: states() == {"current"})
        crawler.stop()


def test_the_number_of_readers_can_change_during_a_scan(tmp_path: Path) -> None:
    """No file is lost or read twice, and a reader that has to go finishes its file."""
    many = tmp_path / "many"
    for number in range(60):
        fixtures.write_raster(many / f"{number:02}.tif", pixel=10 + number)
    with Catalogue(tmp_path / "c") as catalogue:
        source = scan.add_source(catalogue, many)
        crawler = Crawler(catalogue, tmp_path / "thumbs", workers=1)
        crawler.start()
        crawler.request(source)

        def done() -> int:
            with catalogue.read() as db:
                row = db.execute("SELECT count(*) FROM asset WHERE state = 'current'").fetchone()
            return int(row[0])

        for files, count in ((3, 5), (12, 2), (20, 6), (30, 1)):
            while done() < files:
                time.sleep(0.01)
            crawler.employ(count)
            assert sum(not worker.leaving for worker in crawler.workers) == count
        wait_for(lambda: len(crawler.workers) == 1)
        wait_for(lambda: done() == 60 and not crawler.is_busy())
        crawler.stop()
        with catalogue.read() as db:
            assert db.execute("SELECT count(*) FROM job").fetchone()[0] == 0
            assert db.execute("SELECT count(*), max(attempts) FROM preview").fetchone()[:] == (
                60,
                1,
            )


def test_the_pace_is_kept(client: TestClient) -> None:
    first = client.get("/api/indexing").json()
    assert (first["parallel"], first["readers"]) == (True, None)
    crawler = client.app.state.services.crawler  # type: ignore[attr-defined]
    assert crawler.wanted == first["automatic"]
    for body, count in (
        ({"parallel": True, "readers": 2}, 2),
        ({"parallel": False, "readers": 2}, 1),
    ):
        assert client.put("/api/indexing", json=body).json()["readers"] == 2
        assert sum(not worker.leaving for worker in crawler.workers) == count
    assert client.put("/api/indexing", json={"readers": 99}).status_code == 422
    assert client.get("/api/indexing").json()["parallel"] is False


def test_quitting_is_quick_and_not_held_against_the_file(tmp_path: Path, folder: Path) -> None:
    shutil.copy(folder / "a.tif", folder / "hang.tif")
    with Catalogue(tmp_path / "c") as catalogue:
        source = scan.add_source(catalogue, folder)
        crawler = Crawler(catalogue, tmp_path / "thumbs", workers=1, command=TROUBLED, limit=60)
        crawler.start()
        crawler.request(source)

        def hanging() -> bool:
            with catalogue.read() as db:
                row = db.execute(
                    """SELECT j.running FROM job j JOIN asset a ON a.id = j.asset_id
                       WHERE a.name = 'hang.tif'"""
                ).fetchone()
            return bool(row and row[0])

        wait_for(hanging)
        started = time.monotonic()
        crawler.stop()
        assert time.monotonic() - started < 20  # and does not wait for the file
        assert not any(thread.is_alive() for thread in crawler.threads)
        with catalogue.read() as db:
            row = db.execute(
                """SELECT j.running, j.attempts, a.state FROM job j
                   JOIN asset a ON a.id = j.asset_id WHERE a.name = 'hang.tif'"""
            ).fetchone()
        assert tuple(row) == (0, 0, "waiting")


def test_a_file_that_changes_while_it_is_read_is_read_again(tmp_path: Path, folder: Path) -> None:
    from geodacat.crawl import jobs
    from geodacat.crawl.readers import Answer

    with Catalogue(tmp_path / "c") as catalogue:
        scan.list_source(catalogue, scan.add_source(catalogue, folder))
        job = jobs.claim(catalogue)
        assert job
        with catalogue.write() as db:
            db.execute("UPDATE asset SET signature = 'new' WHERE id = ?", (job.asset_id,))
            jobs.finish(db, job.asset_id, job.signature, Answer("read"))
            row = db.execute(
                """SELECT a.state, j.running FROM asset a JOIN job j ON j.asset_id = a.id
                   WHERE a.id = ?""",
                (job.asset_id,),
            ).fetchone()
        assert tuple(row) == ("waiting", 0)


def test_a_source_has_a_schedule(client: TestClient, folder: Path) -> None:
    source = add(client, folder, schedule={"every": "day", "at": "22:15"})
    assert source["schedule"] == {"every": "day", "at": "22:15", "hours": 6, "weekday": 0}
    assert "T22:15" in source["next_scan"]
    address = f"/api/sources/{source['id']}"
    changed = client.patch(address, json={"schedule": {"every": "manual"}}).json()
    assert changed["next_scan"] is None
    wrong = client.patch(address, json={"schedule": {"every": "day", "at": "soon"}})
    assert wrong.status_code == 422


def test_the_history_tells_what_each_scan_found(client: TestClient, folder: Path) -> None:
    source = add(client, folder)
    fixtures.write_raster(folder / "c.tif", size=(33, 33))
    (folder / "a.tif").unlink()
    client.post(f"/api/sources/{source['id']}/scan")
    wait_until_idle(client, source["id"])
    runs = client.get(f"/api/sources/{source['id']}/scans").json()
    assert [run["counts"] for run in runs] == [{"new": 1, "missing": 1, "unchanged": 1}, {"new": 2}]
    assert all(run["outcome"] == "complete" for run in runs)


def test_entries_of_missing_files_can_be_removed(
    client: TestClient, folder: Path, settings: Settings
) -> None:
    source = add(client, folder)
    address = f"/api/sources/{source['id']}"
    (folder / "a.tif").unlink()
    client.post(f"{address}/scan")
    wait_for(lambda: client.get("/api/sources").json()[0]["missing"] == 1)
    assert client.delete(f"{address}/missing").status_code == 204
    left = client.get("/api/sources").json()[0]
    assert (left["missing"], left["datasets"]) == (0, 1)
    assert len(list(settings.thumbs.rglob("*.webp"))) == 1
    assert (folder / "sub/b.tif").is_file()


def test_the_user_confirms_that_many_files_were_deleted(client: TestClient, folder: Path) -> None:
    for number in range(25):
        fixtures.write_raster(folder / f"old/{number}.tif", size=(40 + number, 10))
    source = add(client, folder)
    address = f"/api/sources/{source['id']}"
    shutil.rmtree(folder / "old")
    client.post(f"{address}/scan")
    held = wait_for(lambda: s if (s := client.get("/api/sources").json()[0])["held"] else None)
    assert (held["held"], held["missing"]) == (25, 0)
    client.post(f"{address}/scan", params={"accept_missing": True})
    wait_for(lambda: client.get("/api/sources").json()[0]["missing"] == 25)
    assert client.get("/api/sources").json()[0]["held"] == 0


def test_files_on_a_cloud_drive_are_only_listed(
    client: TestClient, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("geodacat.api.sources.cloud_drive", lambda path: "Google Drive")
    source = add(client, folder)
    assert (source["list_only"], source["cloud_only"], source["datasets"]) == (True, 2, 0)
    client.patch(f"/api/sources/{source['id']}", json={"list_only": False})
    wait_for(lambda: client.get("/api/sources").json()[0]["datasets"] == 2)


def test_a_scan_that_ends_meanwhile_is_not_reported_with_old_numbers(
    client: TestClient, demo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from geodacat.catalog import queries

    source = client.post("/api/sources", json={"path": str(demo)}).json()["id"]
    wait_until_idle(client, source)
    crawler = client.app.state.services.crawler  # type: ignore[attr-defined]
    read = queries.sources

    def ends_right_after(db: Any) -> Any:
        found = read(db)
        crawler.listing = None
        return found

    monkeypatch.setattr(queries, "sources", ends_right_after)
    crawler.listing = source
    (told,) = client.get("/api/sources").json()
    assert told["activity"] == "listing"  # so that somebody asks again soon
    (told,) = client.get("/api/sources").json()
    assert told["activity"] == "idle"
