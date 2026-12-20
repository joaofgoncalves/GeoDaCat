"""Switches network access on and off, and keeps up with changing addresses."""

import logging
from threading import Event, Lock, Thread

from pydantic import BaseModel
from starlette.types import ASGIApp

from geodacat.catalog.database import Catalogue
from geodacat.network import firewall
from geodacat.network.addresses import own_addresses, own_names
from geodacat.network.listener import Listener

log = logging.getLogger(__name__)
KEY = "network"
WATCH = 20.0  # seconds between looks at the addresses; a laptop changes them when it moves


class NetworkSettings(BaseModel):
    on: bool = False
    changes_from_host_only: bool = False


class Network:
    def __init__(self, app: ASGIApp, port: int) -> None:
        self.listener = Listener(app)
        self.port = port
        self.settings = NetworkSettings()
        self.problem: str | None = None
        self.names: frozenset[str] = frozenset()
        self.catalogue: Catalogue | None = None
        self.changing = Lock()
        self.stopping = Event()
        self.thread = Thread(target=self._watch, name="addresses", daemon=True)

    def start(self, catalogue: Catalogue) -> None:
        self.catalogue = catalogue
        with catalogue.read() as db:
            row = db.execute("SELECT value FROM setting WHERE key = ?", (KEY,)).fetchone()
        if row:
            self.settings = NetworkSettings.model_validate_json(row[0])
        self.thread.start()  # looks at once

    def stop(self) -> None:
        self.stopping.set()
        with self.changing:
            self.listener.stop()

    def switch(self, on: bool) -> None:
        """Raises firewall.NotAllowed when Windows may not let others in; nothing changes then."""
        if on and not firewall.lets_others_in(self.port):
            # Before listening, or Windows asks a question of its own that is harder to answer.
            firewall.allow(self.port)
        self._save(self.settings.model_copy(update={"on": on}))
        self.follow_addresses()

    def limit_changes(self, to_host: bool) -> None:
        self._save(self.settings.model_copy(update={"changes_from_host_only": to_host}))

    def _save(self, settings: NetworkSettings) -> None:
        assert self.catalogue
        with self.catalogue.write() as db:
            db.execute(
                "INSERT OR REPLACE INTO setting VALUES (?, ?)", (KEY, settings.model_dump_json())
            )
        self.settings = settings

    def follow_addresses(self) -> None:
        """Listens where it should, and nowhere else."""
        with self.changing:
            if self.stopping.is_set():
                return
            wanted = own_addresses() if self.settings.on else []
            self.problem = None
            if wanted == self.listener.addresses and self.listener.is_running == bool(wanted):
                pass
            elif wanted:
                self.names = own_names()
                try:
                    self.listener.start(wanted, self.port)
                except OSError as error:
                    self.problem = f"Port {self.port} is used by another program."
                    log.error("Cannot listen on port %s: %s", self.port, error)
            else:
                self.listener.stop()
            if self.settings.on and not wanted:
                self.problem = "This computer is not connected to a private network."

    def _watch(self) -> None:
        while True:
            try:
                self.follow_addresses()
            except Exception:
                log.exception("Following the network addresses failed")
            if self.stopping.wait(WATCH):
                return
