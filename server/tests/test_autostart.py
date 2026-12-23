"""Starting with the desktop, and quitting in the interface."""

import json
import shlex
import sys
from pathlib import Path

import pytest
from api_helpers import BASE, GUEST
from fastapi.testclient import TestClient

from geodacat import autostart

only_linux = pytest.mark.skipif(sys.platform != "linux", reason="Linux only")


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv(autostart.LAUNCHER, "/home/ana/My $apps/100% GeoDaCat.AppImage")
    return tmp_path / "config/autostart/geodacat.desktop"


def test_without_the_launcher_there_is_nothing_to_offer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(autostart.LAUNCHER, raising=False)
    here = client.get("/api/program").json()
    assert (here["can_quit"], here["starts_at_sign_in"]) == (False, None)
    assert here["keeper"] in ("windows", "keyring", "file")
    assert client.post("/api/program/quit").status_code == 409
    assert client.patch("/api/program", json={"starts_at_sign_in": True}).status_code == 400


@only_linux
def test_starting_at_sign_in(client: TestClient, launched: Path) -> None:
    assert client.get("/api/program").json()["starts_at_sign_in"] is False
    switched = client.patch("/api/program", json={"starts_at_sign_in": True}).json()
    assert switched["starts_at_sign_in"] is True
    line = next(x for x in launched.read_text().splitlines() if x.startswith("Exec="))
    # The file is unescaped once as a file and once as a command.
    line = line.removeprefix("Exec=").replace("\\\\", "\\")
    command = shlex.split(line.replace("\\$", "$").replace("%%", "%"))
    assert command == ["/home/ana/My $apps/100% GeoDaCat.AppImage", "--background"]
    launched.write_text(launched.read_text() + "Hidden=true\n")  # by the settings of the desktop
    assert autostart.is_on() is False
    client.patch("/api/program", json={"starts_at_sign_in": False})
    assert not launched.exists()


@only_linux
def test_an_appimage_that_was_moved_still_starts(
    launched: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    autostart.keep_current()
    assert not launched.exists()  # nobody wanted it
    autostart.switch(True)
    monkeypatch.setenv(autostart.LAUNCHER, "/opt/new.AppImage")
    autostart.keep_current()
    assert '"/opt/new.AppImage" --background' in launched.read_text()


@only_linux
def test_quitting_is_for_the_host_only(
    client: TestClient, launched: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    guest = TestClient(client.app, base_url=BASE, client=GUEST)
    assert guest.post("/api/program/quit").status_code == 403
    assert guest.get("/api/program").status_code == 403
    assert capsys.readouterr().out == ""
    assert client.post("/api/program/quit").status_code == 202
    assert json.loads(capsys.readouterr().out) == {"event": "quit"}
