"""Passwords on Linux, with a keyring of our own on a bus of our own, and without one."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from geodacat import secrets

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux only")
ADDRESS = "postgresql://ana@db.example:5432/gis"
SCRIPT = f"""
import json
from geodacat import secrets
address, word = {ADDRESS!r}, "pá$$ 'word' 漢"
said = [secrets.keeper(), secrets.load(address)]
secrets.save(address, word)
said.append(secrets.load(address) == word)
secrets.save(address, "")
said.append(secrets.load(address))
secrets.save(address + "2", "x")
secrets.forget(address)
said += [secrets.load(address), secrets.load(address + "2")]
print(json.dumps(said))
"""


@pytest.fixture
def nobody(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """No bus, so no keyring."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    return tmp_path / "config" / "GeoDaCat" / "passwords.json"


def test_without_a_keyring_a_private_file_keeps_them(nobody: Path) -> None:
    assert secrets.keeper() == "file"
    assert secrets.load(ADDRESS) is None
    secrets.save(ADDRESS, "geheim")
    secrets.save(ADDRESS + "2", "漢")
    assert nobody.stat().st_mode & 0o777 == 0o600
    assert nobody.parent.stat().st_mode & 0o777 == 0o700
    assert secrets.load(ADDRESS) == "geheim"
    secrets.forget(ADDRESS)
    assert secrets.load(ADDRESS) is None and secrets.load(ADDRESS + "2") == "漢"
    secrets.forget(ADDRESS + "2")
    assert list(nobody.parent.iterdir()) == []  # nothing is left behind


def test_a_broken_file_is_no_obstacle(nobody: Path) -> None:
    nobody.parent.mkdir(parents=True)
    nobody.write_text("{broken")
    assert secrets.load(ADDRESS) is None
    secrets.save(ADDRESS, "x")
    assert json.loads(nobody.read_text()) == {ADDRESS: "x"}


@pytest.mark.skipif(
    not (shutil.which("dbus-run-session") and shutil.which("gnome-keyring-daemon")),
    reason="This computer has no keyring to try",
)
@pytest.mark.parametrize("is_open", [True, False])
def test_the_keyring_of_the_desktop(tmp_path: Path, is_open: bool) -> None:
    start = "echo -n key | gnome-keyring-daemon --unlock --components=secrets >/dev/null; "
    command = f'{start if is_open else ""}exec "$0" -c "$1"'
    folders = {n: str(tmp_path / n) for n in ("XDG_CONFIG_HOME", "XDG_DATA_HOME")}
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    environment = {
        k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")
    } | folders | {"XDG_RUNTIME_DIR": str(runtime)}  # fmt: skip
    done = subprocess.run(
        ["dbus-run-session", "--", "sh", "-c", command, sys.executable, SCRIPT],
        env=environment, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert done.stdout, done.stderr
    said = json.loads(done.stdout.splitlines()[-1])
    file = tmp_path / "XDG_CONFIG_HOME" / "GeoDaCat" / "passwords.json"
    assert said == ["keyring" if is_open else "file", None, True, "", None, "x"]
    assert file.exists() != is_open
