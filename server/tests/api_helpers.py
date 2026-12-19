"""Shared by the API tests."""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

BASE = "http://127.0.0.1:8737"


def wait_for(check: Callable[[], Any], seconds: float = 30) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.05)
    raise AssertionError("This took too long.")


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

    def item(self, name: str) -> dict[str, Any]:
        items = self.get("datasets", text=name)["items"]
        found: dict[str, Any] = next(i for i in items if i["name"] == name)
        return found
