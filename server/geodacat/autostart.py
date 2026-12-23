"""Starting GeoDaCat when the user signs in to a Linux desktop. On Windows the installer asks."""

import logging
import os
import re
import sys
from pathlib import Path

from geodacat.errors import Refused

log = logging.getLogger(__name__)
LAUNCHER = "GEODACAT_LAUNCHER"  # the Linux launcher says here how it is started again


def launcher() -> str | None:
    """None when somebody else has started us, such as a developer, and on Windows."""
    return os.environ.get(LAUNCHER) or None if sys.platform != "win32" else None


def entry() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    return (base if base.is_absolute() else Path.home() / ".config") / "autostart/geodacat.desktop"


def quoted(program: str) -> str:
    """As the standard for desktop entries wants it, which knows two ways of escaping at once."""
    inside = re.sub(r'(["`$\\])', r"\\\1", program).replace("\\", "\\\\").replace("%", "%%")
    return f'"{inside}"'


def text_for(program: str) -> str:
    return (
        "[Desktop Entry]\nType=Application\nName=GeoDaCat\nIcon=geodacat\nTerminal=false\n"
        f"Exec={quoted(program)} --background\nX-GNOME-Autostart-enabled=true\n"
    )


def is_on() -> bool | None:
    """None when it is not for us to say."""
    if launcher() is None:
        return None
    try:
        text = entry().read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    # The settings of a desktop switch it off in these ways.
    off = r"^(Hidden\s*=\s*true|X-GNOME-Autostart-enabled\s*=\s*false)\s*$"
    return re.search(off, text, re.M | re.I) is None


def switch(on: bool) -> None:
    program = launcher()
    if program is None:
        raise Refused("GeoDaCat was not started by its own program.")
    try:
        if on:
            entry().parent.mkdir(parents=True, exist_ok=True)
            entry().write_text(text_for(program), encoding="utf-8")
        else:
            entry().unlink(missing_ok=True)
    except OSError as error:
        raise Refused(f"{entry()} cannot be changed: {error.strerror}.") from error


def keep_current() -> None:
    """An AppImage may have been moved or renamed since."""
    program = launcher()
    if program and is_on() and quoted(program) not in entry().read_text(encoding="utf-8"):
        log.info("GeoDaCat starts from another place now: %s", program)
        switch(True)
