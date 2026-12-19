import shutil
import sys
import time
from pathlib import Path
from typing import Any

import fixtures
import pytest
from api_helpers import BASE, wait_for, wait_until_idle
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.catalog.database import Catalogue
from geodacat.config import Settings
from geodacat.crawl import scan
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


def test_picking_a_folder(client: TestClient, folder: Path) -> None:
    start = client.get("/api/browse").json()
    assert any(f["path"] == folder.anchor for f in start["folders"])
    inside = client.get("/api/browse", params={"path": str(folder)}).json()
    assert [f["name"] for f in inside["folders"]] == ["sub"]
    assert inside["parent"] == str(folder.parent)
    assert client.get("/api/browse", params={"path": folder.anchor}).json()["parent"] == ""
    assert client.get("/api/browse", params={"path": str(folder / "no")}).status_code == 400


def test_a_catalogue_in_use_is_explained_not_a_crash(settings: Settings) -> None:
    with Catalogue(settings.data_dir), TestClient(create_app(settings), base_url=BASE) as client:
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
        assert time.monotonic() - started < 3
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
