import json
import os
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

from geodacat.serve import bind_first_free_port


def test_a_busy_port_is_skipped() -> None:
    with bind_first_free_port("127.0.0.1", 28737) as first:
        taken = first.getsockname()[1]
        with bind_first_free_port("127.0.0.1", taken) as second:
            assert second.getsockname()[1] > taken


def test_server_starts_on_a_new_computer_and_stops_with_its_parent(tmp_path: Path) -> None:
    temporary = tmp_path / "temporary"  # as empty as it is before the first start
    temporary.mkdir()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "geodacat", "serve", "--exit-with-parent",
         "--port", str(port), "--data-dir", str(tmp_path / "dados é")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        env={**os.environ, "TEMP": str(temporary), "TMP": str(temporary)},
    )  # fmt: skip
    try:
        assert server.stdout and server.stdin
        ready = json.loads(server.stdout.readline())
        with urllib.request.urlopen(f"{ready['url']}/api/health", timeout=60) as answer:
            assert json.load(answer)["name"] == "GeoDaCat"
        server.stdin.close()
        assert server.wait(timeout=60) == 0
    finally:
        server.kill()
        server.wait()
