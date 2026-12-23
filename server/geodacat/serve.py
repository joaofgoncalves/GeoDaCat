"""Starts the server and tells the launcher when it is ready."""

import json
import logging
import os
import socket
import sys
import threading
from logging.handlers import RotatingFileHandler
from typing import Any

import uvicorn

from geodacat import __version__, autostart
from geodacat.api.app import create_app
from geodacat.api.security import Rules
from geodacat.config import PORT_ATTEMPTS, Settings
from geodacat.network.people import is_own_user


def bind_first_free_port(host: str, port: int, attempts: int = PORT_ATTEMPTS) -> socket.socket:
    last_error: OSError | None = None
    for candidate in range(port, port + attempts):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32":
            # Without this, Windows lets a second program take over a port that is in use.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Without this, Linux keeps a port for a minute after its last visitor has gone, and
            # a restart would end up at another address. Only `listen` tells whether it is free.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, candidate))
            if sys.platform != "win32":
                sock.listen(2048)  # what uvicorn asks for
            return sock
        except OSError as error:
            sock.close()
            last_error = error
    raise OSError(f"No free port from {port} to {port + attempts - 1}.") from last_error


def log_to_file(settings: Settings) -> None:
    handler = RotatingFileHandler(
        settings.log_dir / "server.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


class AnnouncingServer(uvicorn.Server):
    """Prints one JSON line once requests can be answered. The launcher waits for it."""

    def __init__(self, config: uvicorn.Config, url: str) -> None:
        super().__init__(config)
        self.url = url

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            ready: dict[str, Any] = {"event": "ready", "url": self.url, "version": __version__}
            print(json.dumps(ready), flush=True)


def stop_when_parent_closes_stdin(server: uvicorn.Server) -> None:
    """The launcher holds our input open. When it quits or crashes, we stop too."""

    def wait() -> None:
        # os.read, not sys.stdin: a blocked sys.stdin would hold a lock Python needs to exit.
        while os.read(0, 1024):
            pass
        server.should_exit = True

    threading.Thread(target=wait, name="watch-launcher", daemon=True).start()


def serve(settings: Settings, exit_with_parent: bool = False, rules: Rules | None = None) -> None:
    settings.create_folders()
    log_to_file(settings)
    autostart.keep_current()
    rules = rules or Rules()
    rules.is_own_user = is_own_user
    sock = bind_first_free_port(settings.host, settings.port)
    url = f"http://{settings.host}:{sock.getsockname()[1]}"
    config = uvicorn.Config(
        create_app(settings, rules),
        log_config=None,
        access_log=False,
        proxy_headers=False,
        timeout_graceful_shutdown=5,
    )
    server = AnnouncingServer(config, url)
    if exit_with_parent:
        stop_when_parent_closes_stdin(server)
    server.run(sockets=[sock])


def serve_with_reload(settings: Settings) -> None:
    os.environ["GEODACAT_DATA_DIR"] = str(settings.data_dir.resolve())
    os.environ["GEODACAT_PORT"] = str(settings.port)
    uvicorn.run(
        "geodacat.api.app:create_dev_app", factory=True, reload=True,
        reload_dirs=["server/geodacat"], host=settings.host, port=settings.port,
    )  # fmt: skip
