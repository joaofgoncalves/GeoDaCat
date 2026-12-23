"""Shows files and folders in the file manager of a Linux desktop."""

import logging
import os
import shutil
import subprocess
import threading
from pathlib import Path

from geodacat import paths
from geodacat.errors import Refused
from geodacat.network import shares_linux

log = logging.getLogger(__name__)
# What our launcher sets for us. Another GIS program that is opened from the file manager would
# look for its coordinate systems in our folders.
OURS = ("GDAL_", "PROJ_", "PYTHON", "GEODACAT_", "FONTCONFIG_", "SSL_CERT_")
PATIENCE = 5.0  # seconds for the file manager to answer


def environment() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if not name.startswith(OURS)}


def has_screen() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def select(path: Path) -> None:
    """Shows a file or folder selected in the folder around it."""
    if not ask_file_manager("ShowItems", path):
        open_address(str(path.parent), path)


def open_folder(folder: Path) -> None:
    if not ask_file_manager("ShowFolders", folder):
        open_address(str(folder), folder)


def show_place(path: str) -> None:
    r"""Shows a file or folder that is named as `\\NAS\GIS\a.tif`. A share that is not connected
    opens in the file manager, which asks for the password. Never the file itself: it could be a
    program."""
    here = shares_linux.local_place(path)
    if here is None:
        parts = path.split("\\")
        around = "\\".join(parts[: max(4, len(parts) - 1)])
        open_address(shares_linux.as_address(around), path)
        return
    if not paths.answers(here) or not Path(here).exists():
        raise Refused(f"This computer cannot open the file. Is the drive on?\n\n{here}")
    select(Path(here))


def ask_file_manager(what: str, path: Path) -> bool:
    """Files of GNOME, Dolphin, Nemo, Caja and Thunar understand this. False when none does."""
    from jeepney import DBusAddress, MessageType, new_method_call
    from jeepney.io.blocking import open_dbus_connection

    if not has_screen():
        return False
    manager = DBusAddress(
        "/org/freedesktop/FileManager1", bus_name="org.freedesktop.FileManager1",
        interface="org.freedesktop.FileManager1",
    )  # fmt: skip
    try:
        with open_dbus_connection(bus="SESSION") as connection:
            call = new_method_call(manager, what, "ass", ([path.as_uri()], ""))
            answer = connection.send_and_get_reply(call, timeout=PATIENCE)
    except (OSError, KeyError, ValueError) as error:  # KeyError: this session has no bus
        log.info("The file manager could not be asked: %r", error)
        return False
    return bool(answer.header.message_type == MessageType.method_return)


def open_address(address: str, what: object) -> None:
    """With the program that the desktop has chosen for it."""
    program = shutil.which("xdg-open")
    if not has_screen() or program is None:
        raise Refused(f"This computer has no desktop that could open it. The place is {what}")
    started = subprocess.Popen(
        [program, address], env=environment(), start_new_session=True, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    threading.Thread(target=started.wait, name="opener", daemon=True).start()
