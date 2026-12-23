"""Passwords in the keyring of the desktop (GNOME, KDE and others speak the same language).

A computer without a desktop has no keyring. There they go into a file that only the user can
read, as programs such as ssh and psql do. The interface says so before somebody saves one.
"""

import json
import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from contextlib import closing, suppress
from pathlib import Path

import secretstorage
from secretstorage.exceptions import (
    LockedException,
    PromptDismissedException,
    SecretStorageException,
)

from geodacat.errors import Refused

assert sys.platform == "linux"

log = logging.getLogger(__name__)
DEFAULT = "/org/freedesktop/secrets/aliases/default"
PATIENCE = 60.0  # seconds for somebody to type the password of the keyring
PAUSE = 600.0  # seconds without asking again, after somebody has said no
lock = threading.RLock()
quiet_until = 0.0


class NoKeyring(Exception):
    """This computer has none that could be used."""


class Closed(NoKeyring):
    """There is one, but nobody has opened it."""


def attributes(address: str) -> dict[str, str]:
    return {"application": "GeoDaCat", "address": address}


def connect() -> "secretstorage.DBusConnection":
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    if "DBUS_SESSION_BUS_ADDRESS" not in os.environ and (runtime / "bus").exists():
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime / 'bus'}"
    return secretstorage.dbus_init()


def has_screen() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def patiently[T](do: Callable[["secretstorage.DBusConnection"], T]) -> T:
    """The keyring may ask the user to open it. Nobody waits for that for ever."""
    global quiet_until
    if time.monotonic() < quiet_until:
        raise Closed
    results: list[T] = []
    problems: list[Exception] = []

    def work() -> None:
        try:
            with closing(connect()) as connection:
                if not secretstorage.check_service_availability(connection):
                    raise NoKeyring
                # Without a screen nobody can be asked for its password.
                if not has_screen() and is_closed(connection):
                    raise NoKeyring
                results.append(do(connection))
        except (LockedException, PromptDismissedException) as error:
            problems.append(Closed(str(error)))
        except (NoKeyring, SecretStorageException, OSError, KeyError) as error:
            problems.append(error if isinstance(error, NoKeyring) else NoKeyring(str(error)))

    thread = threading.Thread(target=work, name="keyring", daemon=True)
    thread.start()
    thread.join(PATIENCE)
    if results:
        return results[0]
    if thread.is_alive() or (problems and isinstance(problems[0], Closed)):
        quiet_until = time.monotonic() + PAUSE
        log.warning("The keyring stays closed")
        raise Closed
    raise problems[0]


def is_closed(connection: "secretstorage.DBusConnection") -> bool:
    try:
        collection = secretstorage.Collection(connection, DEFAULT)
        return bool(collection.is_locked())
    except (SecretStorageException, OSError):
        return True  # it would have to be made first


def opened(thing: "secretstorage.Collection | secretstorage.Item") -> None:
    if thing.is_locked() and thing.unlock():  # true when the user said no
        raise Closed


def save(address: str, password: str) -> None:
    def do(connection: "secretstorage.DBusConnection") -> bool:
        collection = secretstorage.get_default_collection(connection)
        opened(collection)
        collection.create_item(
            f"GeoDaCat: {address}", attributes(address), password.encode(), replace=True
        )
        return True

    global quiet_until
    quiet_until = 0.0  # somebody is there and wants it now
    try:
        patiently(do)
    except Closed as error:
        # Never into the file instead: that is not what the interface has said.
        raise Refused(
            "The password was not saved, because the keyring of your desktop is locked. "
            "Unlock it, then try again."
        ) from error
    except NoKeyring:
        change_file({address: password})
    else:
        change_file({address: None})  # a copy from before there was a keyring


def load(address: str) -> str | None:
    def do(connection: "secretstorage.DBusConnection") -> str | None:
        for item in secretstorage.search_items(connection, attributes(address)):
            opened(item)
            return bytes(item.get_secret()).decode()
        return None

    with suppress(NoKeyring):
        if (found := patiently(do)) is not None:
            return found
    return read_file().get(address)


def forget(address: str) -> None:
    def do(connection: "secretstorage.DBusConnection") -> bool:
        for item in secretstorage.search_items(connection, attributes(address)):
            opened(item)
            item.delete()
        return True

    with suppress(NoKeyring):
        patiently(do)
    change_file({address: None})


def keeper() -> str:
    try:
        patiently(lambda connection: True)
    except Closed:
        pass
    except NoKeyring:
        return "file"
    return "keyring"


def file_of_passwords() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    return (base if base.is_absolute() else Path.home() / ".config") / "GeoDaCat" / "passwords.json"


def read_file() -> dict[str, str]:
    try:
        found = json.loads(file_of_passwords().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def change_file(changes: dict[str, str | None]) -> None:
    """Writes the file only when something in it changes, and removes it with the last one."""
    file = file_of_passwords()
    with lock:
        before = read_file()
        after = {k: v for k, v in {**before, **changes}.items() if v is not None}
        if after == before:
            return
        if not after:
            file.unlink(missing_ok=True)
            return
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        new = file.with_suffix(".new")
        new.unlink(missing_ok=True)
        # Nobody else can read it, not even for the moment until its rights are set.
        number = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(number, "w", encoding="utf-8") as out:
            json.dump(after, out, ensure_ascii=False, indent=1)
            out.flush()
            os.fsync(out.fileno())
        new.replace(file)
