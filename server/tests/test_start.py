"""What every process of ours does first."""

import json
import subprocess
import sys
from pathlib import Path

from fixtures import on_windows

ASKED = """
import json, sys
asked = []
sys.addaudithook(lambda name, _: asked.append(name) if name in WATCHED else None)
import geodacat, shapely, platform
answers = [platform.system(), platform.machine(), platform.version(), platform.release()]
print(json.dumps([asked, answers]))
"""


@on_windows
def test_which_system_this_is_can_be_told_without_asking_windows() -> None:
    """The question of Python 3.13 crashes on a busy computer (`geodacat/__init__.py`)."""
    code = f"WATCHED = ('_wmi.exec_query', 'subprocess.Popen'){ASKED}"
    done = subprocess.run((sys.executable, "-c", code), capture_output=True, check=True)
    asked, (system, machine, version, release) = json.loads(done.stdout)
    assert asked == []
    assert system == "Windows" and machine in ("AMD64", "ARM64")
    assert version.count(".") == 2 and int(version.rsplit(".", 1)[1]) > 10_000
    assert release  # "11", or "2025Server"


@on_windows
def test_a_crash_shows_no_window_in_what_the_server_starts(tmp_path: Path) -> None:
    """Windows would keep the crashed process alive until somebody closes that window."""
    child = "import ctypes; print(ctypes.windll.kernel32.GetErrorMode() & 0x8003)"
    code = (
        "import subprocess, sys; from geodacat.__main__ import main; "
        "from unittest import mock; import geodacat.serve; "
        "mock.patch('geodacat.serve.serve').start(); "
        f"main(['serve', '--data-dir', {str(tmp_path)!r}]); "
        f"subprocess.run((sys.executable, '-c', {child!r}))"
    )
    # The tests themselves are quiet too, and would hand that on.
    new_mode = getattr(subprocess, "CREATE_DEFAULT_ERROR_MODE", 0)  # only Windows has it
    done = subprocess.run(
        (sys.executable, "-c", code), capture_output=True, check=True, creationflags=new_mode
    )
    assert int(done.stdout) == 0x8003
