"""An invented island for people who want to try GeoDaCat without data of their own."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from geodacat.errors import Refused

NAME = "Example island"
TIME = 180.0


def make(home: Path) -> Path:
    """The folder with the island. It is made once, in a process of its own (see `__main__`),
    and appears when it is complete."""
    folder, unfinished = home / NAME, home / f"{NAME}.part"
    if folder.is_dir():
        return folder
    shutil.rmtree(unfinished, ignore_errors=True)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        subprocess.run(
            [sys.executable, "-m", "geodacat.example", str(unfinished)],
            env={**os.environ, "PYTHONUTF8": "1"}, creationflags=flags, timeout=TIME, check=True,
            stdin=subprocess.DEVNULL, capture_output=True,
        )  # fmt: skip
        unfinished.rename(folder)
    except (OSError, subprocess.SubprocessError) as error:
        shutil.rmtree(unfinished, ignore_errors=True)
        raise Refused(
            "The example could not be made. Is there enough space on the disk?"
        ) from error
    return folder
