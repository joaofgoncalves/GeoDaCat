"""Shares, drives, the file manager and the firewall on Linux. Everything around is invented."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from geodacat import desktop_linux, mounts
from geodacat.__main__ import main
from geodacat.catalog import uses
from geodacat.catalog.database import Catalogue
from geodacat.errors import Refused
from geodacat.extract import projects
from geodacat.network import firewall_linux, neighbours, shares, shares_linux

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux only")
Client = TestClient


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A computer with a share of a NAS, one that the desktop has connected, NFS and two disks."""
    gvfs = tmp_path / "gvfs"
    for place in ("nas/Maps/Rivers", "nas/.trash", "nfs", "USB stick",
                  "gvfs/smb-share:server=archive.local,share=old%20maps/a"):  # fmt: skip
        (tmp_path / place).mkdir(parents=True)
    table = (
        mounts.Mount("/", "ext4", "/dev/sda2"),
        mounts.Mount("/boot/efi", "vfat", "/dev/sda1"),
        mounts.Mount("/snap/core/1", "squashfs", "/dev/loop3"),
        mounts.Mount(str(tmp_path / "USB stick"), "exfat", "/dev/sdb1"),
        mounts.Mount(str(tmp_path / "nas"), "cifs", "//NAS/GIS"),
        mounts.Mount(str(tmp_path / "nfs"), "nfs4", "server:/srv/data"),
        mounts.Mount(str(gvfs), "fuse.gvfsd-fuse", "gvfsd-fuse"),
    )
    monkeypatch.setattr(mounts, "mounts", lambda: table)
    return tmp_path


def test_folders_of_a_share_have_the_name_that_others_know(desk: Path) -> None:
    assert shares.network_path(str(desk / "nas")) == r"\\NAS\GIS"
    assert shares.network_path(str(desk / "nas/Maps/a b")) == r"\\NAS\GIS\Maps\a b"
    connected = desk / "gvfs/smb-share:server=archive.local,share=old%20maps"
    assert shares.network_path(str(connected / "a")) == r"\\archive.local\old maps\a"
    assert shares.network_path(str(desk / "nasty")) is None  # only begins like it
    for written in (r"\\nas\gis\Maps", "smb://NAS/GIS/Maps", "smb://ana@nas/gis/Maps"):
        assert shares_linux.local_place(written) == str(desk / "nas/Maps")
    assert shares_linux.local_place(r"\\nas\gis2") is None


def test_folders_that_this_computer_shares(tmp_path: Path) -> None:
    config, own = tmp_path / "smb.conf", tmp_path / "usershares"
    config.write_text(
        "[global]\n path = /never\n[homes]\npath = /home/%U\n[Maps]\n  Path = /srv/maps/\n"
        "; path = /no\n[print$]\npath = /var/lib/samba\n[each]\npath = /srv/%u\n"
    )
    own.mkdir()
    (own / "photos").write_text("#VERSION 2\npath=/home/ana/Photos\ncomment=\n")
    found = shares_linux.own_shares(config, own)
    assert found == [("Maps", "/srv/maps"), ("photos", "/home/ana/Photos")]
    assert shares.through_share("/srv/maps/old/x.tif", found, "PC") == r"\\PC\Maps\old\x.tif"
    assert shares.through_share("/srv/mapsheets", found, "PC") is None
    assert shares.through_share("/SRV/maps", found, "PC") is None
    assert shares_linux.own_shares(tmp_path / "none", tmp_path / "none") == []


def test_places_to_begin(desk: Path, client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    home = desk / "ana"
    (home / "Documentos").mkdir(parents=True)
    (home / ".config").mkdir()
    (home / ".config/user-dirs.dirs").write_text('XDG_DOCUMENTS_DIR="$HOME/Documentos"\n')
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    top = client.post("/api/browse", json={"path": ""}).json()["folders"]
    assert [(place["name"], place["path"]) for place in top] == [
        ("Home", str(home)), ("Documents", str(home / "Documentos")),
        ("USB stick", str(desk / "USB stick")), ("Whole computer (/)", "/"),
    ]  # fmt: skip
    drives = client.post("/api/browse", json={"path": "\\\\"}).json()["folders"]
    assert [(place["name"], place["path"]) for place in drives] == [
        ("GIS on NAS", str(desk / "nas")),
        ("old maps on archive.local",
         str(desk / "gvfs/smb-share:server=archive.local,share=old%20maps")),
        ("data on server", str(desk / "nfs")),
    ]  # fmt: skip
    assert client.get("/api/computers").json() == {"folders": []}


def test_a_share_as_windows_writes_it(desk: Path, client: Client) -> None:
    def look(path: str) -> Any:
        return client.post("/api/browse", json={"path": path}).json()

    here = look(r"\\nas\gis")
    assert (here["path"], [place["name"] for place in here["folders"]]) == (
        str(desk / "nas"), ["Maps"],
    )  # fmt: skip
    away = look("smb://other/data")
    assert (away["path"], away["sign_in"]) == (r"\\other\data", True)
    refused = client.post("/api/sources", json={"path": r"\\other\data"})
    assert refused.status_code == 400
    assert "not connected yet" in refused.json()["detail"]
    added = client.post("/api/sources", json={"path": r"\\NAS\GIS\Maps"}).json()
    assert (added["path"], added["network_path"]) == (str(desk / "nas/Maps"), r"\\NAS\GIS\Maps")


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[tuple[list[str], Any]]:
    calls: list[tuple[list[str], Any]] = []

    class Started:
        def __init__(self, command: list[str], **more: Any) -> None:
            calls.append((command, more["env"]))

        def wait(self) -> int:
            return 0

    monkeypatch.setattr(subprocess, "Popen", Started)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setenv("DISPLAY", ":77")
    monkeypatch.setenv("GDAL_DATA", "/opt/geodacat/share")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", f"unix:path={tmp_path}/none")
    return calls


def test_opening_the_file_manager(
    tmp_path: Path, opened: list[tuple[list[str], Any]], client: Client
) -> None:
    desktop_linux.select(tmp_path / "Rios é.tif")
    desktop_linux.open_folder(tmp_path)
    share = {"path": r"\\NAS\my maps\tool.exe"}  # only the share, whatever lies in it
    assert client.post("/api/browse/explorer", json=share).status_code == 204
    assert [command for command, _ in opened] == [
        ["/usr/bin/xdg-open", str(tmp_path)], ["/usr/bin/xdg-open", str(tmp_path)],
        ["/usr/bin/xdg-open", "smb://NAS/my%20maps"],
    ]  # fmt: skip
    assert all("GDAL_DATA" not in env and "DISPLAY" in env for _, env in opened)
    for path in ("/etc", "-x", "https://example.org", r"\\?\x", '\\\\NAS" x'):
        answer = client.post("/api/browse/explorer", json={"path": path})
        assert answer.status_code == 400, path


def test_a_link_from_another_computer_shows_the_file(
    desk: Path, opened: list[tuple[list[str], Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    (desk / "nas/Maps/a.tif").touch()
    assert main(["show-place", r"\\NAS\GIS\Maps\a.tif"]) == 0
    assert main(["show-place", r"\\other\data\old maps\tool.sh"]) == 0
    assert main(["show-place", r"\\other\data"]) == 0
    assert [command[1] for command, _ in opened] == [
        str(desk / "nas/Maps"), "smb://other/data/old%20maps", "smb://other/data",
    ]  # fmt: skip
    assert main(["show-place", r"\\NAS\GIS\gone.tif"]) == 1
    assert "Is the drive on?" in capsys.readouterr().err


def test_without_a_screen_it_says_where_to_look(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with pytest.raises(Refused, match=r"no desktop.*a\.tif"):
        desktop_linux.select(tmp_path / "a.tif")


def test_the_firewall_gets_a_command_and_no_change(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ufw, daemon = tmp_path / "ufw.conf", tmp_path / "firewalld.pid"
    monkeypatch.setattr(firewall_linux, "UFW", ufw)
    monkeypatch.setattr(firewall_linux, "FIREWALLD", (daemon,))
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert firewall_linux.hint(8737, "192.168.1.20") is None
    ufw.write_text("# x\nENABLED=no\n")
    assert firewall_linux.hint(8737, None) is None
    daemon.write_text("1")
    hint = firewall_linux.hint(8737, "192.168.1.20")
    assert hint and hint.name == "firewalld" and "--add-port=8737/tcp" in hint.command
    ufw.write_text("ENABLED=yes\nLOGLEVEL=low\n")
    hint = firewall_linux.hint(8737, "192.168.1.20")
    assert hint and hint.command == (
        "sudo ufw allow from 192.168.1.0/24 to any port 8737 proto tcp"
    )


def test_own_addresses_leave_out_what_is_only_inside() -> None:
    if sys.platform == "win32":
        return
    from geodacat.network import interfaces_linux

    found = interfaces_linux.addresses()
    assert "127.0.0.1" in found
    assert not any(address.startswith("172.17.") for address in found)
    assert interfaces_linux.leads_inside("docker0")
    assert not interfaces_linux.leads_inside("lo")


def test_known_places_come_from_the_list_of_drives(desk: Path) -> None:
    assert [place.about for place in neighbours.known([])] == ["drive"] * 3
    assert neighbours.computers() == []


def test_a_name_that_is_no_text_does_not_stop_browsing(tmp_path: Path, client: Client) -> None:
    (tmp_path / os.fsdecode(b"\xff\xfe")).mkdir()
    (tmp_path / "good").mkdir()
    made = {str(tmp_path / "good"), *(str(p) for p in tmp_path.iterdir() if not p.name.isascii())}
    found = client.post("/api/browse", json={"path": str(tmp_path)}).json()["folders"]
    assert [place["name"] for place in found if place["path"] in made] == ["good"]


def test_projects_name_places_on_both_systems(tmp_path: Path) -> None:
    folder = Path("/home/ana/work")
    for written, expected in {
        "../data/a.shp": "/home/ana/data/a.shp", r"..\data\a.shp": "/home/ana/data/a.shp",
        "/srv/x.tif": "/srv/x.tif", "file:///srv/my%20x.csv": "/srv/my x.csv",
        r"D:\GIS\a.tif": r"D:\GIS\a.tif", r"\\NAS\GIS\a.tif": r"\\NAS\GIS\a.tif",
    }.items():  # fmt: skip
        assert projects.absolute(folder, written) == expected
    assert uses.is_there(r"D:\GIS\a.tif") is None
    assert uses.is_there(str(tmp_path)) is True
    assert uses.is_there(str(tmp_path / "gone.tif")) is False


def test_projects_find_their_data_with_exact_letters_first(client: Client) -> None:
    catalogue: Catalogue = client.app.state.services.catalogue  # type: ignore[attr-defined]
    with catalogue.write() as db:
        db.execute(
            """INSERT INTO source (id, uid, path, name, created_at, paused)
               VALUES (7, 'u', '/srv/GIS', 'GIS', '', 1)"""
        )
        db.execute("INSERT INTO folder (id, source_id, path, name) VALUES (7, 7, 'a', 'a')")
        for number, path in enumerate(("a/dem.tif", "a/DEM.tif", "a/Roads.shp"), 70):
            db.execute(
                """INSERT INTO asset (id, uid, source_id, folder_id, path, name, format, members,
                       size, modified_at, signature, state)
                   VALUES (?1, ?1, 7, 7, ?2, 'x', 'x', '[]', 0, '', '', 'current')""",
                (number, path),
            )

    def located(path: str) -> int | None:
        with catalogue.read() as db:
            row = uses.locate(db, path)
        return row["id"] if row else None

    assert (located("/srv/GIS/a/dem.tif"), located("/srv/GIS/a/DEM.tif")) == (70, 71)
    assert located("/srv/GIS/a/Dem.tif") is None  # which of the two?
    assert located("/srv/GIS/a/ROADS.SHP") == 72
    assert located("/srv/gis/a/Roads.shp") is None
