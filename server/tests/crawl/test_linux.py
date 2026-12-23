"""What is different about files on Linux. Whatever can also be tried on Windows is."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import fixtures
import pytest
from fixtures import Expected
from test_scan import run, states

from geodacat import mounts, paths
from geodacat.catalog import database
from geodacat.catalog.database import Catalogue
from geodacat.crawl import protection, scan
from geodacat.crawl.grouping import group
from geodacat.crawl.listing import File, Folder, Rules, walk
from geodacat.crawl.readers import ReaderProcess

on_linux = pytest.mark.skipif(sys.platform != "linux", reason="Windows does not have this")
UNPROTECTED = (
    sys.executable, "-c",
    "from geodacat.crawl import rights_linux as r; r.level = lambda: 0; "
    "from geodacat.crawl.reader_process import main; main()",
)  # fmt: skip
TABLE = r"""
22 28 0:21 / /proc rw,nosuid shared:5 - proc proc rw
28 1 8:2 / / rw,relatime shared:1 - ext4 /dev/sda2 rw
40 28 8:17 / /mnt/usb\040disk rw shared:9 - exfat /dev/sdb1 rw
41 28 0:50 / /mnt/nas rw,relatime shared:11 - nfs4 nas:/gis rw,vers=4.2
42 28 0:51 / /mnt/share rw shared:12 - cifs //NAS/GIS rw,username=ana
43 28 0:52 / /home/ana/Drive rw shared:13 - fuse.rclone gdrive: rw
44 28 0:53 / /home/ana/server rw shared:14 - fuse.sshfs ana@host:/data rw
45 28 0:54 / /home/ana/safe rw shared:15 - fuse.gocryptfs /home/ana/.safe rw
46 28 0:55 / /net/maps rw shared:16 - autofs /etc/auto.net rw
47 46 0:56 / /net/maps rw shared:17 - nfs nas:/maps rw
"""


@pytest.fixture
def table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    file = tmp_path / "mountinfo"
    file.write_text(TABLE.lstrip(), encoding="utf-8", newline="\n")
    monkeypatch.setattr(mounts, "TABLE", file)
    return file


def connect(table: Path, *places: Path) -> None:
    """Writes a table in which these folders are drives of their own."""
    lines = ["28 1 8:2 / / rw shared:1 - ext4 /dev/sda2 rw"]
    lines += [f"5{i} 28 0:6{i} / {p} rw - ext4 /dev/sd{i} rw" for i, p in enumerate(places)]
    table.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


@pytest.mark.parametrize(
    ("path", "point", "network", "cloud"),
    [
        ("/home/ana/data", "/", False, None),
        ("/mnt/usb disk/a", "/mnt/usb disk", False, None),
        ("/mnt/nas", "/mnt/nas", True, None),
        ("/mnt/nas2/x", "/", False, None),
        ("/mnt/share/GIS", "/mnt/share", True, None),
        ("/home/ana/Drive/x", "/home/ana/Drive", True, "rclone"),
        ("/home/ana/server", "/home/ana/server", True, None),
        ("/home/ana/safe/x", "/home/ana/safe", False, None),
        ("/net/maps/x", "/net/maps", True, None),
    ],
)
def test_the_drive_of_a_path(
    table: Path, path: str, point: str, network: bool, cloud: str | None
) -> None:
    found = mounts.mount_of(path)
    assert found and (found.point, found.is_network, found.cloud) == (point, network, cloud)


def test_drives_in_a_folder(table: Path) -> None:
    assert mounts.drives_in("/mnt") == ["nas", "share", "usb disk"]
    assert mounts.drives_in("/mnt/nas/2024") == [""]
    assert mounts.drives_in("/home/ana") == ["Drive", "safe", "server"]
    assert mounts.drives_in("/var") == []
    assert "/proc" not in mounts.drives_in("/")


def test_a_later_drive_hides_the_one_before(table: Path) -> None:
    found = mounts.mount_of("/net/maps")
    assert found and found.device == "nas:/maps"


@on_linux
def test_the_table_of_this_computer_is_understood() -> None:
    found = mounts.mount_of("/proc/self")
    assert found and (found.point, found.kind) == ("/proc", "proc")
    assert mounts.mount_of("/")


@on_linux
def test_names_that_differ_only_in_their_letters_are_two_files(tmp_path: Path) -> None:
    folder = tmp_path / "Dados"
    for name, epsg in (("a.tif", 3763), ("A.tif", 25829), ("sub/b.tif", 3763), ("Sub/b.tif", 3763)):
        fixtures.write_raster(folder / name, epsg=epsg)
    everything = {"a.tif", "A.tif", "sub/b.tif", "Sub/b.tif"}
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, folder)
        assert states(catalogue) == dict.fromkeys(everything, "current")
        with catalogue.read() as db:
            ids = dict(db.execute("SELECT path, id FROM asset").fetchall())
            assert db.execute("SELECT count(DISTINCT folder_id) FROM asset").fetchone()[0] == 3
        listing, opened = run(catalogue, folder)
        assert dict(listing.counts) == {"unchanged": 4} and opened == 0
        # Only the one that goes is missing, and another way of writing it is a move.
        (folder / "A.tif").unlink()
        (folder / "a.tif").rename(folder / "a.TIF")
        run(catalogue, folder)
        assert states(catalogue)["A.tif"] == "missing" and states(catalogue)["a.TIF"] == "current"
        with catalogue.read() as db:
            row = db.execute("SELECT id FROM asset WHERE path = 'a.TIF'").fetchone()
        assert row["id"] == ids["a.tif"]


def test_companions_go_to_the_file_that_is_written_like_them() -> None:
    files = [File(n, 1, 1) for n in ("roads.shp", "ROADS.shp", "roads.dbf", "ROADS.dbf")]
    found = {a.name: set(a.members) for a in group(Folder("f", files), Rules())}
    assert found == {
        "roads.shp": {"roads.shp", "roads.dbf"}, "ROADS.shp": {"ROADS.shp", "ROADS.dbf"},
    }  # fmt: skip


def test_a_catalogue_from_windows_learns_to_tell_letters_apart(tmp_path: Path) -> None:
    file = tmp_path / "catalogue.sqlite"

    def add(db: sqlite3.Connection, path: str) -> None:
        db.execute(
            """INSERT INTO asset (uid, source_id, folder_id, path, name, format, members, size,
                                  modified_at, signature, state)
               VALUES (?, 1, 1, ?, ?, 'GeoTIFF', '[]', 1, '', '', 'waiting')""",
            (path, path, path),
        )

    db = sqlite3.connect(file, isolation_level=None)
    database.migrate(db)
    db.execute(
        "INSERT INTO source (uid, path, name, created_at) VALUES ('s', 'D:\\GIS', 'GIS', '')"
    )
    db.execute("INSERT INTO folder (source_id, path, name) VALUES (1, '', 'GIS')")
    for name in ("b.tif", "A.tif", "Z.tif", "c.tif"):
        add(db, name)
    with pytest.raises(sqlite3.IntegrityError):
        add(db, "a.tif")
    for _ in range(2):  # a second time there is nothing to do
        database.tell_letters_apart(db)
    add(db, "a.tif")
    db.close()
    db = sqlite3.connect(file)
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert [r[0] for r in db.execute("SELECT path FROM asset WHERE path = 'a.tif'")] == ["a.tif"]
    assert [r[0] for r in db.execute("SELECT path FROM asset WHERE path = 'B.TIF'")] == []
    db.close()


@on_linux
def test_pipes_links_and_broken_names(tmp_path: Path) -> None:
    if sys.platform == "win32":
        return  # the type check needs to be told
    folder = tmp_path / "Dados"
    fixtures.write_raster(folder / "a.tif")
    os.mkfifo(folder / "pipe.tif")
    with socket.socket(socket.AF_UNIX) as door:
        door.bind(str(folder / "door.tif"))
    (folder / "loop").symlink_to(folder)
    (folder / "link.tif").symlink_to(folder / "a.tif")
    (folder / "nowhere.tif").symlink_to(folder / "gone.tif")
    Path(os.fsdecode(os.fsencode(folder) + b"/caf\xe9.tif")).write_bytes(b"")
    problems: list[tuple[str, str]] = []
    (found,) = walk(str(folder), Rules(), problems)
    assert [f.name for f in found.files] == ["a.tif"] and found.folders == [] and found.links == 3
    assert problems == [("caf?.tif", "The name contains invalid characters.")]
    with Catalogue(tmp_path / "catalogue") as catalogue:
        listing, _ = run(catalogue, folder)
        assert states(catalogue) == {"a.tif": "current"}
        assert listing.counts["links"] == 3


def test_the_system_itself_is_no_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("proc/a.tif", "home/b.tif"):
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).write_bytes(b"")
    base = paths.extended(tmp_path)
    monkeypatch.setattr("geodacat.crawl.listing.NO_DATA", {f"{base}{os.sep}proc"})
    assert {f.path for f in walk(str(tmp_path), Rules(), [])} == {"", "home"}


@pytest.fixture
def usb(tmp_path: Path) -> Path:
    folder = tmp_path / "media" / "usb"
    for name in ("a.tif", "b.tif"):
        fixtures.write_raster(folder / name)
    return folder


@on_linux
def test_a_drive_that_is_not_connected_is_offline(usb: Path, table: Path, tmp_path: Path) -> None:
    """Its place is still there, and even holds a file that somebody has copied to it by mistake."""
    connect(table, usb)
    away = tmp_path / "unplugged"
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, usb)
        usb.rename(away)
        fixtures.write_raster(usb / "by mistake.tif")
        connect(table)
        listing, opened = run(catalogue, usb)
        assert listing.outcome == "offline" and opened == 0
        assert states(catalogue) == {"a.tif": "current", "b.tif": "current"}
        with catalogue.read() as db:
            row = db.execute("SELECT path, drives, online FROM source").fetchone()
        assert not row["online"] and scan.lost_its_drive(row["path"], row["drives"])
        # Back again.
        (usb / "by mistake.tif").unlink()
        usb.rmdir()
        away.rename(usb)
        connect(table, usb)
        listing, _ = run(catalogue, usb)
        assert dict(listing.counts) == {"unchanged": 2}
        assert not scan.lost_its_drive(row["path"], row["drives"])


@on_linux
def test_a_drive_inside_a_source_is_not_missed(usb: Path, table: Path, tmp_path: Path) -> None:
    connect(table, usb)
    home = usb.parent
    fixtures.write_raster(home / "own.tif")
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, home)
        usb.rename(tmp_path / "unplugged")
        usb.mkdir()
        connect(table)
        for _ in range(2):  # also when it is still away the next time
            listing, _ = run(catalogue, home)
            assert listing.outcome == "partial"
            assert listing.problems == [("usb", "The drive is not connected.")]
        assert set(states(catalogue).values()) == {"current"}
        # The user may say that the files are really gone.
        with catalogue.read() as db:
            source = db.execute("SELECT id FROM source").fetchone()["id"]
        scan.list_and_queue(catalogue, source, accept_missing=True)
        assert states(catalogue) == {
            "own.tif": "current", "usb/a.tif": "missing", "usb/b.tif": "missing",
        }  # fmt: skip


@on_linux
def test_files_that_were_moved_from_a_drive_to_its_place(
    usb: Path, table: Path, tmp_path: Path
) -> None:
    connect(table, usb)
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, usb)
        connect(table)
        listing, _ = run(catalogue, usb)
        assert listing.outcome == "complete" and dict(listing.counts) == {"unchanged": 2}
        with catalogue.read() as db:
            assert json.loads(db.execute("SELECT drives FROM source").fetchone()[0]) == []


@on_linux
def test_a_drive_that_goes_in_the_middle_of_a_listing(
    usb: Path, table: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect(table, usb)
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, usb)
        real = group

        def group_and_go(folder: Folder, rules: Rules) -> object:
            connect(table)
            return real(Folder(folder.path, folder.files[:1]), rules)

        monkeypatch.setattr(scan, "group", group_and_go)
        assert run(catalogue, usb)[0].outcome == "offline"
        assert set(states(catalogue).values()) == {"current"}


@on_linux
def test_a_drive_that_never_answers_holds_nobody_up(
    table: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nas = tmp_path / "nas"
    fixtures.write_raster(nas / "a.tif")
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, nas)
        table.write_text(
            f"28 1 8:2 / / rw - ext4 /dev/sda2 rw\n9 28 0:5 / {nas} rw - nfs n:/g rw\n"
        )
        answer = threading.Event()
        monkeypatch.setattr(paths, "PATIENCE", 0.2)
        monkeypatch.setattr(paths, "look_at", lambda place: answer.wait(120))
        before = threading.active_count()
        for _ in range(5):
            assert not paths.has_content(nas)
        assert threading.active_count() == before + 1  # not one more for each question
        assert run(catalogue, nas)[0].outcome == "offline"
        assert states(catalogue) == {"a.tif": "current"}
        answer.set()
        for thread in threading.enumerate():
            if thread.name == "ask-drive":
                thread.join(60)
        monkeypatch.setattr(paths, "PATIENCE", 60)
        assert paths.has_content(nas)


@on_linux
def test_folders_of_ours_are_private(tmp_path: Path) -> None:
    paths.make_private(tmp_path / "new" / "inner")
    assert (tmp_path / "new" / "inner").stat().st_mode & 0o777 == 0o700
    (tmp_path / "shared").mkdir(mode=0o755)
    paths.make_private(tmp_path / "shared")
    assert (tmp_path / "shared").stat().st_mode & 0o777 == 0o755
    assert protection.is_ours(tmp_path) and protection.is_ours(Path("/etc/passwd"))


FORBIDDEN = """
import os, socket, sys
from pathlib import Path
from geodacat.crawl.protection import lower_own_rights, make_temporary_folder
from geodacat.crawl.protection import use_own_temporary_folder
make_temporary_folder()
use_own_temporary_folder()
folder, port = Path(sys.argv[1]), int(sys.argv[2])
assert lower_own_rights(may_connect=sys.argv[3] == "database")
def tried(what):
    try:
        what()
    except OSError:
        return "refused"
    return "allowed"
print(folder.joinpath("a.txt").read_text(), sorted(os.listdir(folder)))
for what in (
    lambda: folder.joinpath("a.txt").write_text("x"), lambda: folder.joinpath("b.txt").touch(),
    lambda: folder.joinpath("c").mkdir(), lambda: folder.joinpath("a.txt").unlink(),
    lambda: folder.joinpath("a.txt").rename(folder / "d.txt"),
    lambda: os.link(folder / "a.txt", folder / "e.txt"),
    lambda: folder.joinpath("f").symlink_to(folder / "a.txt"),
    lambda: os.system(f"echo x > '{folder}/g.txt'") and 1 / 0,
):
    try:
        print(tried(what))
    except ZeroDivisionError:
        print("refused")
print(tried(lambda: socket.create_connection(("127.0.0.1", port), 5).close()))
"""


@on_linux
@pytest.mark.skipif(not protection.can_protect(), reason="This kernel has no Landlock")
@pytest.mark.parametrize("what", ["files", "database"])
def test_a_protected_reader_changes_nothing(tmp_path: Path, what: str) -> None:
    (tmp_path / "a.txt").write_text("hello")
    with socket.create_server(("127.0.0.1", 0)) as server:
        command = (sys.executable, "-c", FORBIDDEN, tmp_path, str(server.getsockname()[1]), what)
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    first, *others, connection = done.stdout.splitlines()
    assert first == "hello ['a.txt']" and others == ["refused"] * 8
    if what == "database":
        assert connection == "allowed"
    assert [p.name for p in tmp_path.iterdir()] == ["a.txt"]


@on_linux
def test_without_protection_our_own_care_is_enough(
    data: tuple[Path, list[Expected]], tmp_path: Path
) -> None:
    """Older kernels have no Landlock."""
    folder, expected = data
    before = fixtures.snapshot(folder)
    with Catalogue(tmp_path) as catalogue:
        run(catalogue, folder, command=UNPROTECTED)
        with catalogue.read() as db:
            assert db.execute("SELECT count(*) FROM dataset").fetchone()[0] == len(expected)
    assert fixtures.snapshot(folder) == before


@on_linux
def test_a_reader_ends_when_the_server_was_killed() -> None:
    """Also in the middle of a file, when it does not listen."""
    script = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", '''
import time
from geodacat.programs import step_back
step_back()
print("ready", flush=True)
time.sleep(60)
'''], stdout=subprocess.PIPE)
child.stdout.readline()
print(child.pid, flush=True)
time.sleep(60)
"""
    server = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE)
    assert server.stdout
    reader = int(server.stdout.readline())
    server.kill()
    server.wait()
    gone = threading.Event()
    for _ in range(100):
        if not Path(f"/proc/{reader}").exists():
            break
        gone.wait(0.1)
    assert not Path(f"/proc/{reader}").exists()


@on_linux
def test_readers_of_databases_and_files_are_not_the_same(tmp_path: Path) -> None:
    fixtures.write_raster(tmp_path / "a.tif")
    reader = ReaderProcess()
    try:
        assert reader.read(tmp_path / "a.tif", "GeoTIFF").status == "read"
        first = reader.process
        reader.ask({"do": "tables", "path": "postgresql://ana@127.0.0.1:9/gis"})
        assert reader.process is not first and reader.extra == ("--database",)
        assert reader.read(tmp_path / "a.tif", "GeoTIFF").status == "read"
        assert not reader.extra
    finally:
        reader.close()
