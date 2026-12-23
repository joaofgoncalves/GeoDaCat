"""Folders of other computers. All of them are invented: no test asks the real network."""

import struct
import subprocess
from pathlib import Path
from typing import Any

import fixtures
import pytest
from fastapi.testclient import TestClient

from geodacat.api import browse
from geodacat.api.datasets import explorer
from geodacat.catalog.database import Catalogue
from geodacat.crawl.scan import name_of
from geodacat.network import neighbours


def shortcut(share: str, rest: str, wide: bool) -> bytes:
    """As Explorer writes them, with only the parts that matter."""
    kind, end = ("utf-16-le", b"\0\0") if wide else ("cp1252", b"\0")
    name, suffix = share.encode(kind) + end, rest.encode(kind) + end
    net_head = 28 if wide else 20
    net = struct.pack("<5I", net_head + len(name), 2, net_head, 0, 0x20000)
    net += struct.pack("<2I", net_head, 0) if wide else b""
    net += name
    head = 36 if wide else 28
    parts = [head, 2, 0, 0, head, head + len(net)] + ([0, head + len(net)] if wide else [])
    info = struct.pack(f"<{len(parts)}I", *parts) + net + suffix
    items = b"\x05\x00hello"
    return (
        struct.pack("<I16xI52x", 76, 3) + items + struct.pack("<I", len(info) + 4) + info
    )  # fmt: skip


@pytest.mark.parametrize("wide", [False, True])
def test_places_saved_in_windows(tmp_path: Path, wide: bool) -> None:
    share = r"\\NAS\Câmara"
    for name, data in {
        "Maps": shortcut(share, "Mapas\\2024", wide),
        "Top": shortcut(share, "", wide),
        "Web": b"L\0\0\0" + bytes(72),
        "Damaged": b"L",
    }.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "target.lnk").write_bytes(data)
    found = {place.name: place.path for place in neighbours.saved_places(tmp_path)}
    assert found == {"Maps": rf"{share}\Mapas\2024", "Top": share}
    assert neighbours.saved_places(tmp_path / "none") == []


@fixtures.on_windows
def test_known_places_are_offered_once(monkeypatch: pytest.MonkeyPatch) -> None:
    drive = neighbours.Place("GIS on NAS (Z:)", "Z:\\", "drive")
    monkeypatch.setattr(neighbours, "drives_of_user", lambda: ([drive], {r"\\nas\gis"}))
    monkeypatch.setattr(neighbours, "saved_places", list)
    sources = [r"\\NAS\GIS\Maps", r"\\SERVER\Data\a", r"\\server\data\b", "D:\\GIS", "wms:x"]
    assert [place.path for place in neighbours.known(sources)] == ["Z:\\", r"\\SERVER\Data"]


@fixtures.on_windows
def test_only_names_of_computers_are_taken_for_them() -> None:
    assert neighbours.server_of(r"\\NAS") == "NAS"
    assert neighbours.server_of("//192.168.1.5/") == "192.168.1.5"
    for path in ("\\\\", r"\\NAS\GIS", r"\\?", r"\\.", r'\\a" /select', "D:\\", "NAS"):
        assert neighbours.server_of(path) is None
    assert (name_of(r"\\NAS\GIS"), name_of(r"\\NAS\GIS\Maps")) == ("GIS", "Maps")


@fixtures.on_windows
def test_the_list_that_windows_makes(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(text: str) -> Any:
        return lambda *_, **__: subprocess.CompletedProcess([], 0, text.encode(), b"")

    monkeypatch.setattr("socket.gethostname", lambda: "Desk")
    monkeypatch.setattr(subprocess, "run", answer(r'["\\\\NAS","\\\\DESK","\\\\archive","::{x}"]'))
    assert neighbours.computers() == [r"\\archive", r"\\NAS"]
    monkeypatch.setattr(subprocess, "run", answer("nonsense"))
    assert neighbours.computers() == []

    def slow(*_: Any, **__: Any) -> None:
        raise subprocess.TimeoutExpired("powershell", 25)

    monkeypatch.setattr(subprocess, "run", slow)
    assert neighbours.computers() == []


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> None:
    def listed(server: str) -> tuple[int, list[tuple[str, int]]]:
        shares = [("maps", 0), ("Aerial", 0), ("C$", 0x80000000), ("old$", 0), ("Printer", 1)]
        return {"NAS": (0, shares), "SAFE": (5, [])}.get(server, (53, []))

    class Connection:
        def close(self) -> None:
            pass

    def connect(address: tuple[str, int], timeout: float) -> Connection:
        if address[0] == "OFF":
            raise TimeoutError
        return Connection()

    monkeypatch.setattr(neighbours, "listed", listed)
    monkeypatch.setattr("socket.create_connection", connect)
    monkeypatch.setattr(neighbours, "computers", lambda: [r"\\NAS", r"\\SAFE"])
    monkeypatch.setattr(neighbours, "known", lambda sources: [])


@fixtures.on_windows
@pytest.mark.usefixtures("network")
def test_walking_through_the_network(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def look(path: str) -> Any:
        return client.post("/api/browse", json={"path": path})

    top = look("\\\\").json()
    assert (top["path"], top["parent"], top["folders"]) == ("\\\\", None, [])
    found = client.get("/api/computers").json()["folders"]
    assert [one["name"] for one in found] == ["NAS", "SAFE"]
    nas = look(r"\\NAS").json()
    assert [one["path"] for one in nas["folders"]] == [r"\\NAS\Aerial", r"\\NAS\maps"]
    assert (nas["parent"], nas["sign_in"]) == ("\\\\", False)
    safe = look(r"\\SAFE").json()
    assert (safe["folders"], safe["sign_in"]) == ([], True)
    for name in ("OFF", "NOBODY"):
        assert "does not answer" in look(rf"\\{name}").json()["detail"]

    def folders_in(folder: Path) -> list[browse.FolderEntry]:
        if "closed" in str(folder):
            raise OSError(22, "Logon failure", str(folder), 1326)
        return [browse.FolderEntry(name="Rivers", path=str(folder / "Rivers"))]

    monkeypatch.setattr(browse, "folders_in", folders_in)
    monkeypatch.setattr(browse, "cloud_drive", lambda folder: None)
    maps = look(r"\\NAS\maps").json()
    assert (maps["parent"], maps["folders"][0]["name"]) == (r"\\NAS", "Rivers")
    assert look(r"\\NAS\maps\Rivers").json()["parent"].rstrip("\\") == r"\\NAS\maps"
    assert look(r"\\NAS\closed").json()["sign_in"] is True


@fixtures.on_windows
def test_explorer_opens_only_places_on_the_network(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(browse, "open_in_explorer", lambda path: opened.append(str(path)))
    for path in (r"\\NAS", r"\\NAS\maps\tool.exe"):  # Explorer would run the program
        assert client.post("/api/browse/explorer", json={"path": path}).status_code == 204
    for path in ("C:\\Windows", r'\\NAS" /select', r"\\?\C:\x", "\\\\", "calc.exe"):
        assert client.post("/api/browse/explorer", json={"path": path}).status_code == 400
    assert [path.rstrip("\\") for path in opened] == [r"\\NAS", r"\\NAS"]


@fixtures.on_windows
def test_folders_on_shares_are_selected_and_never_run() -> None:
    assert explorer(Path(r"\\NAS\GIS\maps")) == r'explorer.exe /select,"\\NAS\GIS\maps"'
    assert explorer(Path(r"D:\maps")) == r'explorer.exe "D:\maps"'
    assert explorer(Path(r"\\NAS\GIS")).startswith(r'explorer.exe "\\NAS\GIS')


def test_places_in_the_catalogue_are_known(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[list[str]] = []

    def known(sources: list[str]) -> list[neighbours.Place]:
        asked.append(sources)
        return []

    monkeypatch.setattr(neighbours, "known", known)
    catalogue: Catalogue = client.app.state.services.catalogue  # type: ignore[attr-defined]
    with catalogue.write() as db:
        db.execute(
            r"""INSERT INTO source (uid, path, name, created_at, paused)
                VALUES ('u', '\\NAS\GIS', 'GIS', '', 1)"""
        )
    client.post("/api/browse", json={"path": "\\\\"})
    assert asked == [[r"\\NAS\GIS"]]
