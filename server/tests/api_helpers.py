"""Shared by the API tests."""

import time
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi.testclient import TestClient

from geodacat.crawl.readers import ReaderProcess

BASE = "http://127.0.0.1:8737"
HOST = ("127.0.0.1", 50000)  # who asks: somebody on the computer of the server
GUEST = ("192.168.1.50", 50000)  # somebody on another computer


def wait_for(check: Callable[[], Any], seconds: float = 120) -> Any:
    """Waits long, because that costs nothing when all is well and computers can be busy."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.05)
    raise AssertionError("This took too long.")


def in_turn(reader: ReaderProcess) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """For what asks from several threads. A reader serves one at a time, or answers get mixed."""
    turn = Lock()

    def ask(task: dict[str, Any]) -> dict[str, Any]:
        with turn:
            return reader.ask(task)

    return ask


def wait_until_idle(client: TestClient, source: int) -> dict[str, Any]:
    def idle() -> dict[str, Any] | None:
        found = next(s for s in client.get("/api/sources").json() if s["id"] == source)
        done = found["activity"] == "idle" and found["last_scan"]["finished_at"]
        return found if done else None

    result: dict[str, Any] = wait_for(idle)
    return result


class Scanned:
    """A server that has catalogued the demo folder. Shared, so tests must not change it."""

    def __init__(self, client: TestClient, folder: Path, source: dict[str, Any]) -> None:
        self.client, self.folder, self.source = client, folder, source

    def get(self, address: str, **params: Any) -> Any:
        answer = self.client.get(f"/api/{address}", params=params)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def search(self, sort: str = "name", **options: Any) -> dict[str, Any]:
        """Keywords of a request stay beside the query, everything else goes into it."""
        beside = ("descending", "offset", "limit", "facets")
        body = {key: options.pop(key) for key in beside if key in options}
        answer = self.client.post("/api/search", json={**body, "sort": sort, "query": options})
        assert answer.status_code == 200, answer.text
        found: dict[str, Any] = answer.json()
        return found

    def map(self, view: list[float] | None, **query: Any) -> dict[str, Any]:
        answer = self.client.post("/api/search/map", json={"view": view, "query": query})
        assert answer.status_code == 200, answer.text
        found: dict[str, Any] = answer.json()
        return found

    def item(self, name: str) -> dict[str, Any]:
        items = self.search(text=f'"{name}"', pictures=True)["items"]
        found: dict[str, Any] = next(i for i in items if i["name"] == name)
        return found
