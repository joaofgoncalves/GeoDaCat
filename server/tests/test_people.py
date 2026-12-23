"""On Linux several people may be at one computer at the same time."""

import os
import socket
import sys
from pathlib import Path

import pytest
from api_helpers import BASE, GUEST, HOST
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.api.security import Rules
from geodacat.config import Settings
from geodacat.network import people

LINE = (
    "   7: 0100007F:C3A1 0100007F:2221 {state} 00000000:00000000 00:00000000 00000000 {user:5}"
    "        0 {socket} 1 0000000000000000 20 4 30 10 -1\n"
)
CLIENT, SERVER = ("127.0.0.1", 0xC3A1), ("127.0.0.1", 8737)


@pytest.fixture
def table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    first = tmp_path / "tcp"
    first.write_text("  sl  local_address rem_address\n")
    monkeypatch.setattr(people, "TABLES", (first, tmp_path / "tcp6"))
    return first


def test_the_user_behind_a_connection(table: Path) -> None:
    assert people.user_behind(CLIENT, SERVER) is None
    table.write_text(LINE.format(state="01", user=1001, socket=4711))
    assert people.user_behind(CLIENT, SERVER) == 1001
    assert people.user_behind(SERVER, CLIENT) is None  # the other end is ourselves
    # Whoever has closed it is shown as 0, which would be the administrator.
    table.write_text(LINE.format(state="05", user=0, socket=0))
    assert people.user_behind(CLIENT, SERVER) is None


def test_the_other_way_of_writing_an_address(table: Path) -> None:
    mapped = LINE.replace("0100007F", f"{people.MAPPED}0100007F")
    table.with_name("tcp6").write_text(mapped.format(state="01", user=1001, socket=1))
    assert people.user_behind(CLIENT, SERVER) == 1001


@pytest.mark.skipif(sys.platform != "linux", reason="Linux only")
def test_own_connections_are_recognised(monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform == "win32":
        return  # the type check needs to be told
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(server.getsockname()) as client:
            ends = client.getsockname(), server.getsockname()
            assert people.user_behind(*ends) == os.getuid()
            assert people.is_own_user(*ends)
            with monkeypatch.context() as other:
                other.setattr("os.getuid", lambda: 4242)
                assert not people.is_own_user(*ends)
        assert not people.is_own_user(*ends)  # it is closed


def test_somebody_else_at_this_computer_is_refused(settings: Settings) -> None:
    app = create_app(settings, Rules(is_own_user=lambda client, server: False))
    stranger = TestClient(app, base_url=BASE, client=HOST)
    for answer in (stranger.get("/"), stranger.get("/api/health"), stranger.get("/api/sources")):
        assert answer.status_code == 403 and "somebody else" in answer.text


def test_through_the_network_they_are_visitors(settings: Settings) -> None:
    """When it is open for others anyway, they see what everybody sees."""
    app = create_app(settings, Rules(is_own_user=lambda client, server: False))
    guest = TestClient(app, base_url="http://192.168.1.5:8737", client=("192.168.1.5", 50000))
    assert guest.get("/api/access").json()["is_host"] is False
    assert TestClient(app, base_url=BASE, client=GUEST).get("/api/health").status_code == 200
