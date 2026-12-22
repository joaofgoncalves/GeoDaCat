"""An invented island for people who want to try GeoDaCat without data of their own."""

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from geodacat.errors import Refused

NAME = "Example island"
TIME = 180.0
log = logging.getLogger(__name__)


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
        said = (getattr(error, "stderr", None) or b"").decode("utf-8", errors="replace")
        log.error("The example could not be made: %r\n%s", error, said.strip())
        shutil.rmtree(unfinished, ignore_errors=True)
        raise Refused(
            "The example could not be made. The file server.log says why. "
            "The guide names its folder, under “Privacy and problems”."
        ) from error
    return folder
