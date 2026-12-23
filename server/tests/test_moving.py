"""Moving the catalogue to another folder (ADR 24), and everything that can go wrong with it."""

import os
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from threading import Event, Thread
from typing import Any

import pytest
from api_helpers import BASE, GUEST, HOST, wait_for, wait_until_idle
from fastapi.testclient import TestClient
from fixtures import on_linux, on_windows, snapshot

from geodacat import drives, place
from geodacat.api import services as running
from geodacat.api.app import create_app
from geodacat.api.services import Services
from geodacat.backup import fitness, moving
from geodacat.backup.fitness import UNFINISHED, Verdict
from geodacat.backup.moving import Progress, parts_of
from geodacat.backup.service import BY_SCHEDULE, Backups
from geodacat.catalog import backup
from geodacat.catalog.database import Catalogue, CatalogueError
from geodacat.config import Settings
from geodacat.crawl.listing import Rules, walk
from geodacat.drives import Drive
from geodacat.errors import Refused

PLACE = "/api/catalogue/place"


@pytest.fixture(autouse=True)
def not_temporary(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests lie in such a folder, which GeoDaCat refuses with good reason."""
    monkeypatch.setattr(fitness, "is_temporary", lambda real: False)
    monkeypatch.setattr(running, "WATCH", 0.05)


def services_of(client: TestClient) -> Services:
    services: Services = client.app.state.services  # type: ignore[attr-defined]
    return services


def move(client: TestClient, folder: Path, how: str = "move") -> dict[str, Any]:
    """Starts, waits, and says how it ended."""
    wanted = {"folder": str(folder), "sure": True, "how": how}
    answer = client.post(f"{PLACE}/move", json=wanted)
    assert answer.status_code == 202, answer.text
    wait_for(lambda: client.get(PLACE).json()["move"]["is_over"])
    result: dict[str, Any] = client.get(PLACE).json()
    return result


def judge(client: TestClient, folder: Path | str) -> Verdict:
    answer = client.post(f"{PLACE}/judge", json={"folder": str(folder)})
    assert answer.status_code == 200, answer.text
    return Verdict.model_validate(answer.json())


def projects(client: TestClient) -> list[str]:
    answer = client.get("/api/projects")
    assert answer.status_code == 200, answer.text
    return [project["name"] for project in answer.json()]


def files_in(folder: Path) -> list[str]:
    return sorted(f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file())


@pytest.fixture
def home(settings: Settings) -> Path:
    return settings.data_dir


@pytest.fixture
def filled(settings: Settings, home: Path) -> Path:
    """A catalogue with one project and something of every kind beside it."""
    with Catalogue(home) as catalogue:
        with catalogue.write() as db:
            db.execute("INSERT INTO collection (uid, name, created_at) VALUES ('a', 'Rivers', '')")
        Backups(catalogue, home).make(BY_SCHEDULE)
    for name in ("thumbs/ab/one.webp", "thumbs/cd/two.webp", "services/one.json.gz",
                 "map-tiles.sqlite", "damaged 2026-01-01 000000/catalogue.sqlite"):  # fmt: skip
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_bytes(name.encode() * 100)
    (home / "Example island").mkdir()
    (home / "Example island/coast.gpkg").write_bytes(b"data of the user")
    return home


# ---------- the whole way ----------


def test_moving_there_and_back(settings: Settings, home: Path, demo: Path, tmp_path: Path) -> None:
    target = tmp_path / "Dados — D" / "Catálogo"
    before = snapshot(demo)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(demo)}).json()["id"]
        wait_until_idle(client, source)
        client.post("/api/projects", json={"name": "Rivers"})
        client.post("/api/backups")
        found = client.post("/api/search", json={}).json()
        sizes = {part["kind"]: part for part in client.get(f"{PLACE}/size").json()}
        assert sizes["catalogue"]["size"] > 100_000 and sizes["backups"]["files"] == 1
        assert sizes["previews"]["files"] >= found["total"] - 2
        assert client.post(f"{PLACE}/check").json() == {"faults": []}

        verdict = judge(client, target)
        assert verdict.refusal is None and verdict.is_new and verdict.free > verdict.needed > 0
        assert not target.exists()  # judging makes nothing
        now = move(client, target)
        assert now["move"]["problem"] is None, now
        assert (now["folder"], now["is_usual"], now["left"]) == (str(target), False, [])
        assert now["move"]["done"] == now["move"]["total"] > 0

        # Everything is there, nothing is left behind, and all goes on.
        assert projects(client) == ["Rivers"]
        assert client.post("/api/search", json={}).json()["total"] == found["total"]
        assert len(client.get("/api/backups").json()["backups"]) == 1
        pictures = [client.get(f"/api/datasets/{item['uid']}/preview") for item in found["items"]]
        assert sum(picture.status_code == 200 for picture in pictures) > 3
        assert (target / "catalogue.sqlite").is_file() and not (target / UNFINISHED).exists()
        assert files_in(home) == [place.NOTE]
        assert not (home / "thumbs").exists() and not (home / "backups").exists()
        wait_until_idle(client, source)
        assert client.post(f"/api/sources/{source}/scan").status_code < 300
        wait_until_idle(client, source)

    # The next start finds it, and so does the command line.
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get(PLACE).json()["folder"] == str(target)
        assert projects(client) == ["Rivers"]
        verdict = judge(client, home)
        assert verdict.refusal is None and verdict.risks == [] and verdict.folder == str(home)
        now = move(client, home)
        assert now["is_usual"] and now["move"]["problem"] is None
        assert projects(client) == ["Rivers"]
        assert client.post("/api/search", json={}).json()["total"] == found["total"]
    assert not (home / place.NOTE).exists() and (home / "catalogue.sqlite").is_file()
    assert files_in(target) == []
    assert snapshot(demo) == before


def test_what_is_not_ours_stays(settings: Settings, filled: Path, tmp_path: Path) -> None:
    (filled / "backups/thesis.docx").write_bytes(b"not ours")
    ours = {file.relative_to(filled) for part in parts_of(filled).values() for file in part}
    contents = {name: (filled / name).read_bytes() for name in ours}
    target = tmp_path / "GeoDaCat"
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert move(client, target)["move"]["problem"] is None
        for name, content in contents.items():
            # The crawler clears away previews of nothing, and SQLite writes into its own file.
            if name.parts[0] not in ("catalogue.sqlite", "thumbs"):
                assert (target / name).read_bytes() == content
    assert files_in(filled) == [
        "Example island/coast.gpkg", "backups/thesis.docx", place.NOTE,
    ]  # fmt: skip
    if os.name != "nt":
        assert target.stat().st_mode & 0o077 == 0  # nobody else may look into it


def test_only_a_complete_request_from_this_computer_moves(
    client: TestClient, home: Path, tmp_path: Path
) -> None:
    wanted: dict[str, Any] = {"folder": str(tmp_path / "new"), "sure": True, "how": "move"}
    for lacks in wanted:
        body = {key: value for key, value in wanted.items() if key != lacks}
        assert client.post(f"{PLACE}/move", json=body).status_code == 422
    assert client.post(f"{PLACE}/move", json=wanted | {"sure": False}).status_code == 422
    page = {"Origin": "http://elsewhere.example"}
    assert client.post(f"{PLACE}/move", json=wanted, headers=page).status_code == 403
    guest = TestClient(client.app, base_url=BASE, client=GUEST)
    for path in ("move", "judge", "check", "show", "cancel", "try-again", "usual"):
        assert guest.post(f"{PLACE}/{path}", json=wanted).status_code == 403
    assert guest.get(PLACE).status_code == guest.get(f"{PLACE}/size").status_code == 403
    assert client.post(f"{PLACE}/judge", json={"folder": "GIS"}).status_code == 400
    assert (home / "catalogue.sqlite").is_file() and not (tmp_path / "new").exists()


def test_the_file_is_shown_and_never_opened(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[Path] = []
    monkeypatch.setattr("geodacat.api.place.show_in_explorer", shown.append)
    assert client.post(f"{PLACE}/show").status_code == 204
    assert shown == [home / "catalogue.sqlite"]


# ---------- which folders are fit ----------


def test_folders_that_are_not_fit(
    client: TestClient, home: Path, demo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = client.post("/api/sources", json={"path": str(demo)}).json()["id"]
    wait_until_idle(client, source)
    before = snapshot(demo)

    def refusal(folder: Path) -> str:
        return judge(client, folder).refusal or ""

    assert "already" in refusal(home)
    assert "belongs to GeoDaCat" in refusal(home / "logs")
    assert "never writes into folders" in refusal(demo)
    assert "never writes into folders" in refusal(demo / "new")
    assert "too long" in refusal(tmp_path / ("x" * 140))
    synced = tmp_path / "Dropbox"
    synced.mkdir()
    assert "Dropbox" in refusal(synced / "GIS")
    marked = tmp_path / "Shared"
    (marked / ".stfolder").mkdir(parents=True)
    assert "Syncthing" in refusal(marked / "GIS")
    with monkeypatch.context() as patched:
        patched.setattr(fitness, "on_network", lambda folder: True)
        assert "another computer" in refusal(tmp_path / "share")
    with monkeypatch.context() as patched:
        patched.setattr(fitness, "MARGIN", 1 << 62)
        assert "not enough room" in refusal(tmp_path / "small")
    with monkeypatch.context() as patched:
        patched.setattr(fitness, "is_writable", lambda folder: False)
        assert "cannot write" in refusal(tmp_path / "locked")
    assert snapshot(demo) == before

    # Beside other files it gets a folder of its own, and one with that name must be free.
    (tmp_path / "Work").mkdir()
    (tmp_path / "Work/letter.txt").write_bytes(b"x")
    assert judge(client, tmp_path / "Work").folder == str(tmp_path / "Work" / "GeoDaCat")
    (tmp_path / "Work/GeoDaCat").mkdir()
    (tmp_path / "Work/GeoDaCat/letter.txt").write_bytes(b"x")
    assert "other files" in refusal(tmp_path / "Work")


def test_the_same_checks_hold_when_moving(client: TestClient, demo: Path, home: Path) -> None:
    source = client.post("/api/sources", json={"path": str(demo)}).json()["id"]
    wait_until_idle(client, source)
    wanted = {"folder": str(demo / "GeoDaCat"), "sure": True, "how": "move"}
    answer = client.post(f"{PLACE}/move", json=wanted)
    assert answer.status_code == 400 and "never writes" in answer.json()["detail"]
    assert client.get(PLACE).json()["folder"] == str(home)


def test_risks_are_said_but_do_not_forbid(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fitness, "drive_of", lambda folder: Drive("exFAT", can_leave=True))
    verdict = judge(client, tmp_path / "stick")
    assert verdict.refusal is None and verdict.risks == ["can-leave", "simple"]


def test_the_drive_of_this_computer_is_known(tmp_path: Path) -> None:
    drive = drives.drive_of(tmp_path)
    assert drive.kind and not drive.is_simple
    assert drives.synced_by(tmp_path / "GIS") is None
    assert drives.synced_by(tmp_path / "OneDrive - Universidade" / "GIS") == "OneDrive"
    assert drives.synced_by(tmp_path / "Dropbox (Work)" / "GIS") == "Dropbox"


@on_windows
def test_onedrive_is_known_by_its_own_word(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OneDrive", str(tmp_path / "Cloud"))
    assert drives.synced_by(tmp_path / "Cloud" / "GIS") == "OneDrive"
    assert drives.synced_by(tmp_path / "Clouds" / "GIS") is None


@on_linux
def test_a_usb_disk_is_known_by_its_port(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from geodacat import drives_linux

    disk = tmp_path / "devices/pci0000:00/usb2/2-1/block/sdb/sdb1"
    disk.mkdir(parents=True)
    inside = tmp_path / "devices/pci0000:00/ata1/block/sda"
    (inside / "sda1").mkdir(parents=True)
    (inside / "removable").write_text("0\n")
    (tmp_path / "class").mkdir()
    (tmp_path / "class/sdb1").symlink_to(disk)
    (tmp_path / "class/sda1").symlink_to(inside / "sda1")
    monkeypatch.setattr(drives_linux, "DEVICES", tmp_path / "class")
    assert drives_linux.can_leave("sdb1")
    assert not drives_linux.can_leave("sda1") and not drives_linux.can_leave("nfs")


def test_temporary_folders_are_known(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.undo()
    assert fitness.is_temporary(os.path.realpath(tmp_path))
    assert not fitness.is_temporary(os.path.realpath(Path.home()))


def test_a_drive_on_which_databases_break(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fitness.prove(tmp_path)
    assert files_in(tmp_path) == []

    class Careless(sqlite3.Connection):
        """Like on a drive that knows no locks."""

        def execute(self, sql: str, *more: Any) -> sqlite3.Cursor:
            return super().execute("SELECT 1" if sql == "BEGIN IMMEDIATE" else sql, *more)

    connect = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: connect(*a, **k, factory=Careless))
    with pytest.raises(OSError, match="does not keep two programs apart"):
        fitness.prove(tmp_path)
    assert files_in(tmp_path) == []


# ---------- what goes wrong ----------


@pytest.fixture
def opened(filled: Path) -> Iterator[tuple[Catalogue, Path]]:
    with Catalogue(filled) as catalogue:
        yield catalogue, filled


def move_plainly(catalogue: Catalogue, home: Path, new: Path, progress: Progress) -> None:
    with catalogue.alone(is_long=True) as db:
        moving.move(db, home, home, new, progress)


STEPS = ("make_private", "prove", "settle", "copy", "copy_dear", "check", "place.choose")


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("fault", [OSError(28, "No space left on device"), SystemExit()])
def test_a_fault_at_any_step_leaves_all_as_it_was(
    opened: tuple[Catalogue, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    step: str, fault: BaseException,
) -> None:  # fmt: skip
    catalogue, home = opened
    before = files_in(home)
    where, name = (place, "choose") if "." in step else (moving, step)
    good, calls = getattr(where, name), []

    def fails(*about: Any, **more: Any) -> Any:
        calls.append(about)
        if len(calls) > (1 if step == "copy" else 0):  # in the middle
            raise fault
        return good(*about, **more)

    monkeypatch.setattr(where, name, fails)
    with pytest.raises(type(fault)):
        move_plainly(catalogue, home, tmp_path / "new", Progress())
    assert calls and files_in(home) == before and not (tmp_path / "new").exists()
    assert place.folder_of(home) == home
    with catalogue.write() as db:  # it goes on working
        db.execute("INSERT INTO collection (uid, name, created_at) VALUES ('b', 'Roads', '')")


@pytest.mark.parametrize("step", ["copy_dear", "check", "place.choose"])
def test_a_power_cut_at_any_step_is_put_right_by_the_next_start(
    settings: Settings, filled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """Nothing is cleared away in a power cut, so that part is switched off too."""
    new = tmp_path / "new"
    before = files_in(filled)
    with monkeypatch.context() as patched, Catalogue(filled) as catalogue:

        def cut(*_: Any, **__: Any) -> None:
            raise SystemExit

        patched.setattr(place if "." in step else moving, step.split(".")[-1], cut)
        for clearing in ("remove", "remove_empty", "forget"):
            patched.setattr(moving, clearing, lambda *_: [])
        with pytest.raises(SystemExit):
            move_plainly(catalogue, filled, new, Progress())
    assert (new / UNFINISHED).is_file() and (filled / moving.NOTE).is_file()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get(PLACE).json()["is_usual"] and projects(client) == ["Rivers"]
        assert files_in(new) == [] and not (filled / moving.NOTE).exists()
        assert set(before) <= set(files_in(filled)) | {"thumbs/ab/one.webp", "thumbs/cd/two.webp"}
        assert move(client, new)["move"]["problem"] is None
        assert projects(client) == ["Rivers"]


def test_a_power_cut_after_the_switch_is_finished_by_the_next_start(
    settings: Settings, filled: Path, tmp_path: Path
) -> None:
    new = tmp_path / "new"
    with Catalogue(filled) as catalogue:
        move_plainly(catalogue, filled, new, Progress())
        catalogue.close(as_it_is=True)
    assert (filled / "catalogue.sqlite").is_file() and (new / UNFINISHED).is_file()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert projects(client) == ["Rivers"]
        assert client.get(PLACE).json()["folder"] == str(new)
    assert not (new / UNFINISHED).exists()
    assert files_in(filled) == ["Example island/coast.gpkg", place.NOTE]


def test_an_old_catalogue_that_was_used_again_stays(
    settings: Settings, filled: Path, tmp_path: Path
) -> None:
    """For example by an older version of GeoDaCat, which does not know the note."""
    new = tmp_path / "new"
    with Catalogue(filled) as catalogue:
        move_plainly(catalogue, filled, new, Progress())
        catalogue.close(as_it_is=True)
    with Catalogue(filled) as catalogue, catalogue.write() as db:
        db.execute("INSERT INTO collection (uid, name, created_at) VALUES ('b', 'Roads', '')")
    before = files_in(filled)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get(PLACE).json()["left"] == [str(filled / "catalogue.sqlite")]
    assert set(before) - {moving.NOTE} == set(files_in(filled))


def test_a_file_that_cannot_be_deleted_goes_with_the_next_start(
    settings: Settings, filled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = filled / "map-tiles.sqlite"
    deleted = Path.unlink

    def unlink(file: Path, missing_ok: bool = False) -> None:
        if file == held:
            raise PermissionError(13, "in use", str(file))
        deleted(file, missing_ok)

    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        with monkeypatch.context() as patched:
            patched.setattr(Path, "unlink", unlink)
            now = move(client, tmp_path / "new")
        assert now["move"]["problem"] is None and now["left"] == [str(held)]
        assert (filled / "catalogue.sqlite").is_file()  # the proof for the next start
        assert projects(client) == ["Rivers"]
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get(PLACE).json()["left"] == []
    assert files_in(filled) == ["Example island/coast.gpkg", place.NOTE]


def test_without_the_old_catalogue_nothing_is_deleted(
    settings: Settings, filled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The drive may be another one now, with the same letter."""
    stick = tmp_path / "stick"
    deleted = Path.unlink

    def unlink(file: Path, missing_ok: bool = False) -> None:
        if file == stick / "map-tiles.sqlite":
            raise PermissionError(13, "in use", str(file))
        deleted(file, missing_ok)

    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert move(client, stick)["move"]["problem"] is None
        with monkeypatch.context() as patched:
            patched.setattr(Path, "unlink", unlink)
            assert move(client, tmp_path / "third")["left"]
    (stick / "catalogue.sqlite").unlink()
    theirs = stick / "thumbs" / "ab" / "holiday.webp"
    theirs.parent.mkdir(parents=True, exist_ok=True)
    theirs.write_bytes(b"not ours")
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert projects(client) == ["Rivers"] and client.get(PLACE).json()["left"] == []
    assert theirs.is_file() and (stick / "map-tiles.sqlite").is_file()
    assert not (filled / moving.NOTE).exists()


def test_what_cannot_be_cleared_away_goes_with_the_next_start(
    settings: Settings, filled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """For example because a virus scanner still looks at a copy when the move is cancelled."""
    new = tmp_path / "new"
    deleted = Path.unlink

    def unlink(file: Path, missing_ok: bool = False) -> None:
        if file == new / "map-tiles.sqlite":
            raise PermissionError(13, "in use", str(file))
        deleted(file, missing_ok)

    def full(*_: Any) -> None:
        raise OSError(28, "No space left on device")

    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        with monkeypatch.context() as patched:
            patched.setattr(Path, "unlink", unlink)
            patched.setattr(moving, "check", full)
            now = move(client, new)
        assert "No space left" in now["move"]["problem"] and now["is_usual"]
        assert files_in(new) == ["map-tiles.sqlite", UNFINISHED]
        assert judge(client, new).refusal is None  # another try is welcome
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert projects(client) == ["Rivers"]
    assert files_in(new) == [] and not (filled / moving.NOTE).exists()


def test_a_copy_that_differs_is_noticed(
    opened: tuple[Catalogue, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue, home = opened
    digest = backup.digest

    def bad(file: Path) -> bytes:
        return b"other" if file.name.endswith(".sqlite.part") else digest(file)

    monkeypatch.setattr(moving, "digest", bad)
    with pytest.raises(OSError, match="differs"):
        move_plainly(catalogue, home, tmp_path / "new", Progress())
    assert not (tmp_path / "new").exists() and place.folder_of(home) == home


def test_a_damaged_catalogue_is_not_moved(
    opened: tuple[Catalogue, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue, home = opened
    copy = moving.copy

    def damaged(file: Path, target: Path, *about: Any, **more: Any) -> str:
        proof = copy(file, target, *about, **more)
        if file.name == "catalogue.sqlite" and file.parent == home:
            content = bytearray(target.read_bytes())
            content[8192:12288] = b"\x07" * 4096  # as it would also be in the original
            target.write_bytes(content)
        return proof

    monkeypatch.setattr(moving, "copy", damaged)
    with pytest.raises((Refused, sqlite3.DatabaseError)):
        move_plainly(catalogue, home, tmp_path / "new", Progress())
    assert not (tmp_path / "new").exists() and place.folder_of(home) == home


def test_somebody_who_reads_is_waited_for(
    opened: tuple[Catalogue, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue, home = opened
    monkeypatch.setattr(moving, "PATIENCE", 0.5)
    with closing(catalogue.connect(read_only=True)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM collection").fetchone()
        with catalogue.write() as db:
            db.execute("INSERT INTO collection (uid, name, created_at) VALUES ('b', 'Roads', '')")
        with pytest.raises(Refused, match="still reading"):
            move_plainly(catalogue, home, tmp_path / "new", Progress())
        reader.execute("COMMIT")
    move_plainly(catalogue, home, tmp_path / "new", Progress())
    with closing(sqlite3.connect(tmp_path / "new/catalogue.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM collection").fetchone()[0] == 2


def test_cancelling_and_quitting_in_the_middle(
    settings: Settings, filled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    begun = Event()
    copy = moving.copy

    def slowly(*about: Any, **more: Any) -> str:
        begun.set()
        time.sleep(0.2)
        return copy(*about, **more)

    monkeypatch.setattr(moving, "copy", slowly)
    wanted = {"folder": str(tmp_path / "new"), "sure": True, "how": "move"}
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.post(f"{PLACE}/move", json=wanted).status_code == 202
        assert begun.wait(60)
        # Reading goes on, and whoever wants to write or move learns at once that it is not now.
        assert projects(client) == ["Rivers"]
        asked = time.monotonic()
        assert client.post("/api/projects", json={"name": "Roads"}).status_code == 503
        assert client.post(f"{PLACE}/move", json=wanted).status_code == 400
        assert time.monotonic() - asked < 5
        assert client.post(f"{PLACE}/cancel").status_code == 204
        wait_for(lambda: client.get(PLACE).json()["move"]["is_over"])
        assert "cancelled" in client.get(PLACE).json()["move"]["problem"]
        assert client.post("/api/projects", json={"name": "Roads"}).status_code < 300
        assert not (tmp_path / "new").exists()
        begun.clear()
        assert client.post(f"{PLACE}/move", json=wanted).status_code == 202
        assert begun.wait(60)
    assert not (tmp_path / "new").exists() and place.folder_of(filled) == filled
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert sorted(projects(client)) == ["Rivers", "Roads"]


def test_a_new_place_that_cannot_be_opened_is_left_again(
    settings: Settings, filled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    new = tmp_path / "new"

    def picky(folder: Path, may_begin: bool = True) -> Catalogue:
        if folder == new:
            raise CatalogueError("Forbidden by a virus scanner.")
        return Catalogue(folder, may_begin)

    monkeypatch.setattr(running, "Catalogue", picky)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        now = move(client, new)
        assert "virus scanner" in now["move"]["problem"] and now["is_usual"]
        assert projects(client) == ["Rivers"]
    assert files_in(new) == [] and (filled / "map-tiles.sqlite").is_file()


# ---------- drives that go and come back ----------


def unplug(client: TestClient, folder: Path) -> Path:
    """Takes the folder away, as when a cable is pulled. Windows does not rename a folder with
    open files, so there GeoDaCat has to let go first."""
    services, elsewhere = services_of(client), folder.with_name(f"{folder.name} unplugged")
    if os.name == "nt":
        with services.changing:
            services._lose(folder)
            folder.rename(elsewhere)
    else:
        folder.rename(elsewhere)
    return elsewhere


def test_a_drive_that_is_unplugged_and_comes_back(
    settings: Settings, filled: Path, tmp_path: Path
) -> None:
    stick = tmp_path / "stick"
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert move(client, stick)["move"]["problem"] is None
        away = unplug(client, stick)
        wait_for(lambda: client.get(PLACE).json()["is_away"])
        answer = client.get("/api/sources")
        assert answer.status_code == 503 and str(stick) in answer.json()["detail"]
        assert client.get(PLACE).json()["problem"] == answer.json()["detail"]
        assert client.post(f"{PLACE}/try-again").status_code == 400
        assert not stick.exists()  # and no empty catalogue in its place
        away.rename(stick)
        wait_for(lambda: not client.get(PLACE).json()["is_away"])
        assert projects(client) == ["Rivers"]
        away = unplug(client, stick)
        wait_for(lambda: client.get(PLACE).json()["is_away"])

    # The same when the computer starts without it.
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert client.get(PLACE).json()["is_away"] and not stick.exists()
        assert client.get("/api/health").status_code == 200
        away.rename(stick)
        wait_for(lambda: not client.get(PLACE).json()["is_away"])
        assert projects(client) == ["Rivers"]


def test_a_drive_that_is_lost_or_has_another_letter(
    settings: Settings, filled: Path, tmp_path: Path
) -> None:
    stick = tmp_path / "stick"
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        move(client, stick)
        assert client.post(f"{PLACE}/usual").status_code == 400  # it is there
        away = unplug(client, stick)
        wait_for(lambda: client.get(PLACE).json()["is_away"])
        assert client.post(f"{PLACE}/usual").status_code == 204
        assert client.get(PLACE).json()["is_usual"] and projects(client) == []

        # It turns up again, somewhere else. The one in the usual folder stays where it is.
        client.post("/api/projects", json={"name": "Meanwhile"})
        verdict = judge(client, away)
        assert verdict.refusal is None and verdict.there and verdict.there.projects == 1
        assert (
            client.post(
                f"{PLACE}/move", json={"folder": str(away), "sure": True, "how": "move"}
            ).status_code
            == 400
        )
        now = move(client, away, "use")
        assert now["move"]["problem"] is None and now["folder"] == str(away)
        assert projects(client) == ["Rivers"] and (filled / "catalogue.sqlite").is_file()

        # Also straight from the page that says that it is away.
        third = unplug(client, away)
        wait_for(lambda: client.get(PLACE).json()["is_away"])
        earlier, now = now["move"]["uid"], move(client, third, "use")
        assert now["move"]["problem"] is None and now["move"]["uid"] != earlier
        assert projects(client) == ["Rivers"]
        assert move(client, filled, "use")["move"]["problem"] is None
        assert projects(client) == ["Meanwhile"] and client.get(PLACE).json()["is_usual"]


def test_another_catalogue_does_not_open_this_computer(
    settings: Settings, filled: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    with Catalogue(other) as catalogue, catalogue.write() as db:
        db.execute("""INSERT INTO setting VALUES ('network', '{"on": true}')""")
        db.execute("INSERT INTO collection (uid, name, created_at) VALUES ('c', 'Theirs', '')")
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        assert move(client, other, "use")["move"]["problem"] is None
        assert projects(client) == ["Theirs"]
        assert client.get("/api/network").json()["on"] is False


def test_what_only_looks_like_a_catalogue_is_not_used(
    client: TestClient, tmp_path: Path, home: Path
) -> None:
    for name, content in (("text", b"no database at all"), ("empty", b"")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "catalogue.sqlite").write_bytes(content)
        verdict = judge(client, tmp_path / name)
        assert verdict.refusal and "cannot be used" in verdict.refusal
        assert files_in(tmp_path / name) == ["catalogue.sqlite"]
    assert client.get(PLACE).json()["folder"] == str(home)


@pytest.mark.parametrize("note", ["", "GeoDaCat", "\x00\x01"])
def test_a_note_that_leads_nowhere(settings: Settings, filled: Path, note: str) -> None:
    (filled / place.NOTE).write_text(note, encoding="utf-8")
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        now = client.get(PLACE).json()
        assert now["is_away"] and now["folder"] is None
        assert place.NOTE in client.get("/api/sources").json()["detail"]
        assert client.post(f"{PLACE}/usual").status_code == 204
        assert projects(client) == ["Rivers"]


# ---------- together with the rest ----------


def test_backups_and_erasing_follow(settings: Settings, filled: Path, tmp_path: Path) -> None:
    new = tmp_path / "new"
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        move(client, new)
        made = client.post("/api/backups")
        assert made.status_code < 300
        assert len(list((new / "backups").iterdir())) == 2
        client.post("/api/projects", json={"name": "Roads"})
        name = client.get("/api/backups").json()["backups"][0]["name"]
        assert client.post(f"/api/backups/{name}/restore").status_code == 204
        assert projects(client) == ["Rivers"] and client.get(PLACE).json()["folder"] == str(new)
        wanted = {"sure": True, "backups": "delete"}
        assert client.post("/api/catalogue/erase", json=wanted).json() == {"left": []}
        assert projects(client) == [] and not (new / "map-tiles.sqlite").exists()
        assert client.get(PLACE).json()["folder"] == str(new)
    assert files_in(filled) == ["Example island/coast.gpkg", place.NOTE]


def test_a_damaged_catalogue_elsewhere_goes_back_to_a_backup(
    settings: Settings, filled: Path, tmp_path: Path
) -> None:
    new = tmp_path / "new"
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        move(client, new)
    (new / "catalogue.sqlite").write_bytes(b"\x07" * 50_000)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        there = client.get("/api/rescue").json()
        assert there["is_damaged"] and len(there["backups"]) == 1
        wanted = {"backup": there["backups"][0]["name"]}
        assert client.post("/api/rescue", json=wanted).status_code == 204
        assert projects(client) == ["Rivers"] and client.get(PLACE).json()["folder"] == str(new)


def test_a_fault_in_the_file_is_found(settings: Settings, filled: Path) -> None:
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        with closing(sqlite3.connect(filled / "catalogue.sqlite")) as db, db:
            db.execute("PRAGMA foreign_keys = OFF")
            db.execute(
                """INSERT INTO collection (uid, name, created_at, parent_id)
                   VALUES ('d', 'Lost', '', 999)"""
            )
        (fault,) = client.post(f"{PLACE}/check").json()["faults"]
        assert "collection" in fault


def test_a_scan_passes_by_the_catalogue(client: TestClient, home: Path, tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "points.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    with Catalogue(data / "GeoDaCat"):
        pass
    assert [folder.path for folder in walk(str(data), Rules(), [])] == [""]
    source = client.post("/api/sources", json={"path": str(data)}).json()["id"]
    wait_until_idle(client, source)
    items = client.post("/api/search", json={}).json()["items"]
    assert [item["name"] for item in items] == ["points"]
    answer = client.post("/api/sources", json={"path": str(home)})
    assert answer.status_code >= 400 and "catalogue of GeoDaCat" in answer.json()["detail"]


def test_the_command_line_follows(filled: Path, tmp_path: Path, demo: Path) -> None:
    def run(*words: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "geodacat", *words, "--data-dir", str(filled)],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )  # fmt: skip

    new = tmp_path / "new"
    with Catalogue(filled) as catalogue:
        move_plainly(catalogue, filled, new, Progress())
        catalogue.close(as_it_is=True)
    assert run("scan", str(demo)).returncode == 0
    with closing(sqlite3.connect(new / "catalogue.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM source").fetchone()[0] == 1
    assert run("forget-passwords").returncode == 0
    shutil.rmtree(new)
    answer = run("list")
    assert answer.returncode == 1 and "cannot be reached" in answer.stderr and not new.exists()


def test_moves_do_not_meet(client: TestClient, tmp_path: Path) -> None:
    """Two windows ask at the same moment."""
    answers: list[int] = []

    def ask(name: str) -> None:
        wanted = {"folder": str(tmp_path / name), "sure": True, "how": "move"}
        answers.append(client.post(f"{PLACE}/move", json=wanted).status_code)

    threads = [Thread(target=ask, args=(name,)) for name in ("one", "two")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wait_for(lambda: client.get(PLACE).json()["move"]["is_over"])
    folder = Path(client.get(PLACE).json()["folder"])
    assert 202 in answers and (folder / "catalogue.sqlite").is_file()
    assert client.get("/api/sources").json() == []
