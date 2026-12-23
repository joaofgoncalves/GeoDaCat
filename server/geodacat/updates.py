"""Asks GitHub whether there is a newer version. Only when somebody wants that.

GeoDaCat promises that nothing leaves the network, so this is off until it is switched on. The
question carries no name, no id and nothing about the catalogue.
"""

import json
import logging
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from threading import Event, Lock, Thread
from typing import Any

from pydantic import BaseModel

from geodacat import __version__
from geodacat.catalog.database import Catalogue
from geodacat.ids import now
from geodacat.place import Closed

log = logging.getLogger(__name__)
# "owner/name" of the public repository. When it is empty, nobody is asked.
REPOSITORY = "joaofgoncalves/GeoDaCat"
KEY = "updates"
EVERY = timedelta(days=1)
WATCH = 600.0  # seconds between looks at the clock
TIMEOUT = 10.0
LARGEST = 1_000_000  # bytes of an answer


class UpdateState(BaseModel):
    look: bool = False  # by itself, once a day
    newest: str | None = None
    page: str | None = None  # where to get it
    looked_at: str | None = None
    problem: str | None = None


def numbers(version: str) -> tuple[int, ...]:
    """`v1.10.2` is newer than `1.9`. Trial versions such as `1.0.0-rc1` count as none."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version.strip())
    return tuple(int(part) for part in match[1].split(".")) if match else ()


def is_newer(version: str | None, than: str = __version__) -> bool:
    return version is not None and numbers(version) > numbers(than)


def ask_github(repository: str) -> dict[str, Any] | None:
    """The newest published version, or nothing when none was published yet."""
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "GeoDaCat"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            found: dict[str, Any] = json.loads(answer.read(LARGEST))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    return found


class Updates:
    def __init__(
        self,
        catalogue: Catalogue,
        repository: str | None = None,
        ask: Callable[[str], dict[str, Any] | None] = ask_github,
    ) -> None:
        self.catalogue, self.ask = catalogue, ask
        self.repository = REPOSITORY if repository is None else repository
        self.working = Lock()
        self.stopping = Event()
        self.thread = Thread(target=self._watch, name="updates", daemon=True)
        with catalogue.read() as db:
            row = db.execute("SELECT value FROM setting WHERE key = ?", (KEY,)).fetchone()
        self.state = UpdateState.model_validate_json(row[0]) if row else UpdateState()

    @property
    def possible(self) -> bool:
        return bool(self.repository)

    def start(self) -> None:
        if self.possible:
            self.thread.start()

    def stop(self) -> None:
        self.stopping.set()

    def look_by_itself(self, on: bool) -> None:
        self._save(self.state.model_copy(update={"look": on}))

    def look_now(self) -> None:
        with self.working:
            found: dict[str, Any] = {"looked_at": now(), "problem": None}
            try:
                answer = self.ask(self.repository)
                if answer is None:
                    found |= {"newest": None, "page": None}
                else:
                    version, page = str(answer["tag_name"]), str(answer["html_url"])
                    # It becomes a link in the interface.
                    ours = page.startswith(f"https://github.com/{self.repository}/")
                    if numbers(version) and ours:
                        found |= {"newest": version.removeprefix("v"), "page": page}
            except (OSError, ValueError, KeyError, TypeError) as error:
                log.info("No answer about updates: %s", error)
                found["problem"] = "GitHub could not be reached."
            self._save(self.state.model_copy(update=found))

    def is_due(self) -> bool:
        if not (self.possible and self.state.look):
            return False
        last = self.state.looked_at
        return last is None or datetime.now(UTC) - datetime.fromisoformat(last) >= EVERY

    def _watch(self) -> None:
        while not self.stopping.wait(5.0 if self.state.looked_at is None else WATCH):
            if self.is_due():
                with suppress(Closed):  # the catalogue is on the move, so later
                    self.look_now()

    def _save(self, state: UpdateState) -> None:
        self.state = state
        with self.catalogue.write() as db:
            db.execute(
                "INSERT OR REPLACE INTO setting VALUES (?, ?)", (KEY, state.model_dump_json())
            )
