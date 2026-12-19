"""Runs format libraries in a separate process, so a crash or hang cannot reach the server."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from geodacat.config import Settings


class ExtractionError(Exception):
    """The file could not be read. The message is fit to show to the user."""


def worker_env(settings: Settings) -> dict[str, str]:
    env = dict(os.environ)
    env["GDAL_PAM_PROXY_DIR"] = str(settings.gdal_side_files)
    env["PYTHONUTF8"] = "1"
    return env


def run_worker(settings: Settings, *args: str, timeout: float = 60) -> dict[str, Any]:
    settings.create_folders()
    command = [sys.executable, "-m", "geodacat", *args, "--data-dir", str(settings.data_dir)]
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            timeout=timeout,
            env=worker_env(settings),
            stdin=subprocess.DEVNULL,
            creationflags=flags,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ExtractionError(f"Reading took longer than {timeout:g} seconds.") from error
    output = done.stdout.decode("utf-8", errors="replace").strip()
    # 2 means "finished, and the answer is bad news": the self-check prints its findings either way.
    if done.returncode not in (0, 2) or not output:
        lines = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise ExtractionError(lines[-1] if lines else f"The reader stopped ({done.returncode}).")
    result: dict[str, Any] = json.loads(output.splitlines()[-1])
    return result


def inspect_file(settings: Settings, path: Path, timeout: float = 60) -> dict[str, Any]:
    return run_worker(settings, "inspect", str(path), timeout=timeout)
