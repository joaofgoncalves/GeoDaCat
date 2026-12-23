"""Answers other computers, beside the server that answers this one."""

import logging
import socket
import sys
import threading

import uvicorn
from starlette.types import ASGIApp

log = logging.getLogger(__name__)


class Listener:
    """Listens on chosen addresses only, so GeoDaCat stays off every other network."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.addresses: list[str] = []
        self.server: uvicorn.Server | None = None
        self.thread: threading.Thread | None = None

    def start(self, addresses: list[str], port: int) -> None:
        """Raises OSError when the port is taken."""
        self.stop()
        sockets: list[socket.socket] = []
        try:
            for address in addresses:
                sockets.append(sock := socket.socket(socket.AF_INET, socket.SOCK_STREAM))
                if sys.platform == "win32":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((address, port))
                # At once, so that whoever comes before the server has started waits for it instead
                # of being refused.
                sock.listen()
        except OSError:
            for sock in sockets:
                sock.close()
            raise
        config = uvicorn.Config(
            self.app, log_config=None, access_log=False, lifespan="off", proxy_headers=False,
            timeout_graceful_shutdown=2,
        )  # fmt: skip
        self.server = server = uvicorn.Server(config)
        self.thread = threading.Thread(
            target=server.run, kwargs={"sockets": sockets}, name="network", daemon=True
        )
        self.thread.start()
        self.addresses = list(addresses)
        log.info("Other computers can connect to port %s of %s", port, ", ".join(addresses))

    def stop(self) -> None:
        if self.server and self.thread:
            self.server.should_exit = True
            self.thread.join(timeout=5)
            log.info("Other computers can no longer connect")
        self.server = self.thread = None
        self.addresses = []

    @property
    def is_running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()
