"""Use from other computers. No test opens a port to the real network or asks Windows for rights."""

import re
import socket
import sys
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from threading import Event
from typing import Any

import fixtures
import pytest
import uvicorn
from api_helpers import BASE, GUEST, HOST, wait_for, wait_until_idle
from fastapi import FastAPI
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.api.security import QUESTIONS, SAFE
from geodacat.config import Settings
from geodacat.network import addresses, firewall, shares
from geodacat.network.listener import Listener

NAME = socket.gethostname()


@pytest.fixture
def app(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setattr(firewall, "lets_others_in", lambda port: True)
    monkeypatch.setattr(firewall, "allow", lambda port: pytest.fail("asked Windows for rights"))
    monkeypatch.setattr("geodacat.network.service.own_addresses", lambda: ["127.0.0.2"])
    return create_app(settings)


@pytest.fixture
def host(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, base_url=BASE, client=HOST) as client:
        yield client


@pytest.fixture
def guest(app: FastAPI, host: TestClient) -> TestClient:
    return TestClient(app, base_url="http://192.168.1.20:8737", client=GUEST)


@pytest.fixture
def source(host: TestClient, tmp_path: Path) -> dict[str, Any]:
    fixtures.write_raster(tmp_path / "Dados/sub/a.tif")
    new = host.post("/api/sources", json={"path": str(tmp_path / "Dados")}).json()
    return wait_until_idle(host, new["id"])


def limit(host: TestClient) -> None:
    assert host.patch("/api/network", json={"changes_from_host_only": True}).status_code == 200


def every_route(app: FastAPI) -> list[tuple[str, str]]:
    found = []
    for path, methods in app.openapi()["paths"].items():
        found += [(method.upper(), re.sub(r"\{\w+\}", "1", path)) for method in methods]
    return found


def test_no_change_gets_past_the_switch(
    app: FastAPI, host: TestClient, guest: TestClient, source: dict[str, Any]
) -> None:
    limit(host)
    changes = [(m, p) for m, p in every_route(app) if m not in SAFE and p not in QUESTIONS]
    assert len(changes) > 8
    for method, path in changes:
        answer = guest.request(method, path)
        assert (answer.status_code, method, path) == (403, method, path)
    for path in ("/api/sources", "/api/access", "/api/problems"):
        assert guest.get(path).status_code == 200
    for path in QUESTIONS:
        assert guest.post(path, json={"view": None, "query": {}}).status_code in (200, 422)
    assert guest.post("/api/search", json={}).json()["total"] == 1
    access = guest.get("/api/access").json()
    assert (access["is_host"], access["may_change"]) == (False, False)
    assert host.delete(f"/api/sources/{source['id']}").status_code == 204


def test_some_things_are_never_for_others(
    host: TestClient, guest: TestClient, source: dict[str, Any]
) -> None:
    assert guest.get("/api/access").json()["may_change"] is True
    renamed = guest.patch(f"/api/sources/{source['id']}", json={"name": "Ours"})
    assert renamed.json()["name"] == "Ours"
    item = guest.post("/api/search", json={}).json()["items"][0]
    assert guest.post(f"/api/assets/{item['asset_uid']}/reveal").status_code == 403
    assert guest.post(f"/api/sources/{source['id']}/reveal").status_code == 403
    assert guest.get("/api/network").status_code == 403
    assert guest.patch("/api/network", json={"changes_from_host_only": False}).status_code == 403
    assert host.get("/api/network").json()["on"] is False


@pytest.mark.parametrize(
    ("name", "status"),
    [("192.168.1.20", 200), (NAME, 200), (f"{NAME}.local", 200), ("evil.example", 403),
     (f"{NAME}.evil.example", 403), ("192.168.1.99", 403)],
)  # fmt: skip
def test_only_our_own_names_are_answered_on_the_network(
    app: FastAPI, host: TestClient, guest: TestClient, name: str, status: int
) -> None:
    app.state.services.network.names = addresses.own_names()
    answer = guest.get("/api/health", headers={"host": f"{name}:8737"})
    assert answer.status_code == status


def test_a_website_cannot_use_the_network_address_either(guest: TestClient) -> None:
    for headers in ({"origin": "https://evil.example"}, {"sec-fetch-site": "cross-site"}):
        assert guest.get("/api/sources", headers=headers).status_code == 403


def test_the_host_is_itself_also_through_its_network_address(
    app: FastAPI, host: TestClient
) -> None:
    mine = TestClient(app, base_url="http://192.168.1.20:8737", client=("192.168.1.20", 50000))
    assert mine.get("/api/access").json()["is_host"] is True


def test_others_cannot_send_us_to_servers_on_the_internet(
    host: TestClient, guest: TestClient, source: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("geodacat.api.browse.is_on_private_network", lambda name: name == "NAS")
    for path in (
        r"\\evil.example\share", r"\\?\UNC\evil.example\x", r"\\.\PhysicalDrive0",
        "//evil.example/share", r"\/evil.example\share", r"/\evil.example/share",
    ):  # fmt: skip
        assert "not found on this network" in guest.post("/api/browse", json={"path": path}).text
        added = guest.post("/api/sources", json={"path": path})
        assert "not found on this network" in added.json()["detail"]
    address = f"/api/sources/{source['id']}"  # others open it on their computers
    for path in (r"\\evil.example\share", "//evil.example/share"):
        answer = guest.patch(address, json={"network_path": path})
        assert "not found on this network" in answer.json()["detail"]
    assert guest.patch(address, json={"network_path": r"\\NAS\GIS"}).status_code == 200
    assert host.patch(address, json={"network_path": r"\\far.example\GIS"}).status_code == 200


def free_port(address: str) -> int:
    with socket.socket() as sock:
        sock.bind((address, 0))
        port: int = sock.getsockname()[1]
        return port


def test_the_switch_opens_and_closes_the_second_door(app: FastAPI, host: TestClient) -> None:
    network = app.state.services.network
    network.port = free_port("127.0.0.2")
    address = f"http://127.0.0.2:{network.port}"

    def answers() -> bool:
        try:
            with urllib.request.urlopen(f"{address}/api/health", timeout=2) as answer:
                return bool(answer.status == 200)
        except OSError:
            return False

    assert not answers()
    state = host.patch("/api/network", json={"on": True}).json()
    assert (state["on"], state["running"], state["problem"]) == (True, True, None)
    assert state["addresses"] == [f"http://{NAME}:{network.port}", address]
    wait_for(answers, 5)
    state = host.patch("/api/network", json={"on": False}).json()
    assert (state["on"], state["running"], state["addresses"]) == (False, False, [])
    assert not answers()


def test_network_access_survives_a_restart_and_a_refusal_changes_nothing(
    settings: Settings, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(port: int) -> None:
        raise firewall.NotAllowed("Windows was not allowed to change its firewall.")

    monkeypatch.setattr("geodacat.network.service.own_addresses", list)
    with TestClient(app, base_url=BASE, client=HOST) as client:
        monkeypatch.setattr(firewall, "lets_others_in", lambda port: False)
        monkeypatch.setattr(firewall, "allow", refuse)
        refused = client.patch("/api/network", json={"on": True})
        assert refused.status_code == 409
        assert "stays off" in refused.json()["detail"]
        assert client.get("/api/network").json()["on"] is False
        monkeypatch.setattr(firewall, "lets_others_in", lambda port: True)
        assert client.patch("/api/network", json={"on": True}).json()["on"] is True
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        state = client.get("/api/network").json()
        assert state["on"] is True
        wait_for(lambda: "not connected" in str(client.get("/api/network").json()["problem"]), 5)


def test_a_port_in_use_is_reported(app: FastAPI) -> None:
    with socket.socket() as taken:
        if sys.platform == "win32":
            taken.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        taken.bind(("127.0.0.2", 0))
        listener = Listener(app)
        with pytest.raises(OSError):
            listener.start(["127.0.0.2"], taken.getsockname()[1])
        assert not listener.is_running


def test_nobody_is_refused_once_access_is_on(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    begin, really = Event(), uvicorn.Server.run

    def slowly(self: uvicorn.Server, sockets: list[socket.socket] | None = None) -> None:
        begin.wait(10)
        really(self, sockets)

    monkeypatch.setattr(uvicorn.Server, "run", slowly)
    listener = Listener(app)
    port = free_port("127.0.0.2")
    listener.start(["127.0.0.2"], port)
    try:
        with socket.create_connection(("127.0.0.2", port), timeout=5) as early:
            begin.set()
            early.sendall(f"GET / HTTP/1.1\r\nHost: 127.0.0.2:{port}\r\n\r\n".encode())
            assert early.recv(8) == b"HTTP/1.1"
    finally:
        begin.set()
        listener.stop()


def test_paths_for_other_computers(
    host: TestClient, guest: TestClient, source: dict[str, Any]
) -> None:
    item = guest.post("/api/search", json={}).json()["items"][0]
    place = f"/api/locations/{item['asset_uid']}"
    assert source["network_path"] is None
    assert "not shared" in guest.get(place).json()["detail"]
    address = f"/api/sources/{source['id']}"
    for wrong in (r"D:\GIS", r"\\NAS", "https://NAS/x", r"\\NAS\a|b"):
        assert host.patch(address, json={"network_path": wrong}).status_code == 400
    assert host.patch(address, json={"network_path": "//NAS/GIS/"}).status_code == 200
    assert guest.get(place).json()["path"] == r"\\NAS\GIS\sub\a.tif"
    assert guest.get(f"/api/locations/{source['uid']}").json()["path"] == r"\\NAS\GIS"
    assert (
        guest.get(f"/api/datasets/{item['uid']}").json()["network_path"] == r"\\NAS\GIS\sub\a.tif"
    )
    assert host.patch(address, json={"network_path": ""}).json()["network_path"] is None


@fixtures.on_windows
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (r"D:\GIS", r"\\PC\Maps"),
        (r"d:\gis\Old\x", r"\\PC\Maps\Old\x"),
        (r"D:\GIS\Public\x", r"\\PC\Public\x"),  # the share that is nearest
        (r"D:\GIS2", None),
        (r"E:\Archive", r"\\PC\E\Archive"),
        ("E:\\", r"\\PC\E"),
    ],
)
def test_shared_folders_are_found(path: str, expected: str | None) -> None:
    ours = [("Maps", r"D:\GIS"), ("Public", r"D:\GIS\Public"), ("E", "E:\\")]
    assert shares.through_share(path, ours, "PC") == expected


def test_a_share_is_its_own_network_path() -> None:
    assert shares.network_path(r"\\NAS\GIS\x") == r"\\NAS\GIS\x"


ALLOW = (
    r"v2.32|Action=Allow|Active=TRUE|Dir=In|Protocol=6|Profile=Private|LPort=8737|"
    r"App=C:\p\python.exe|Name=GeoDaCat|"
)


@pytest.mark.parametrize(
    ("rules", "is_open"),
    [
        ([ALLOW], True),
        ([], False),
        ([ALLOW.replace("8737", "80")], False),
        ([ALLOW.replace("Private", "Public")], False),
        ([ALLOW.replace("TRUE", "FALSE")], False),
        ([ALLOW.replace("C:", "D:")], False),
        # What Windows writes when somebody answers its own question with Cancel.
        ([ALLOW, ALLOW.replace("Allow", "Block").replace("LPort=8737|", "")], False),
    ],
)
def test_the_firewall_rule_is_understood(rules: list[str], is_open: bool) -> None:
    parsed = [firewall.parse(rule) for rule in rules]
    assert firewall.is_open(parsed, r"c:\P\python.exe", 8737) == is_open


def test_the_command_for_the_firewall_is_narrow_and_safe() -> None:
    text = firewall.commands(r"C:\Olá & co\python.exe", 8737, r"C:\Windows\System32")
    for part in ("profile=private", "remoteip=localsubnet", "localport=8737", "protocol=TCP"):
        assert part in text
    assert r'program="C:\Olá & co\python.exe"' in text
    for bad in ('C:\\a" & calc.exe', "C:\\%TEMP%\\python.exe"):
        with pytest.raises(firewall.NotAllowed):
            firewall.commands(bad, 8737, r"C:\Windows\System32")


def test_private_addresses() -> None:
    private = ("192.168.1.5", "10.1.2.3", "172.20.0.1", "fe80::1", "fd00::1")
    public = ("8.8.8.8", "172.32.0.1", "100.64.0.1", "169.254.1.1", "2a00::1", "", "NAS")
    assert all(map(addresses.is_private, private))
    assert not any(map(addresses.is_private, public))
