from pathlib import Path
from typing import Any

import pytest
from api_helpers import GUEST, wait_until_idle
from fastapi.testclient import TestClient

from geodacat import example
from geodacat.config import Settings
from geodacat.errors import Refused


def test_the_island_shows_what_geodacat_can_do(client: TestClient, settings: Settings) -> None:
    source = client.post("/api/sources/example").json()
    assert source["name"] == example.NAME
    source = wait_until_idle(client, source["id"])
    assert source["unreadable"] == source["pictures"] == 0
    found: dict[str, Any] = client.post("/api/search", json={"query": {}, "limit": 60}).json()
    items = {item["name"]: item for item in found["items"]}
    assert len(items) == source["datasets"] == 12
    assert {item["kind"] for item in items.values()} == {"raster", "vector", "pointcloud"}
    for item in items.values():
        west, south, east, north = client.get(f"/api/datasets/{item['uid']}").json()["bounds"]
        assert -45.2 < west < east < -44.8 and 30.9 < south < north < 31.1, item["name"]
        assert item["preview"] == "ready", item["name"]

    # Asking again gives the same one. Its files are part of nobody's data, so they may stay.
    folder = settings.data_dir / example.NAME
    made = (folder / "Island.gpkg").stat().st_mtime_ns
    assert client.post("/api/sources/example").json()["id"] == source["id"]
    assert (folder / "Island.gpkg").stat().st_mtime_ns == made
    assert not list(settings.data_dir.glob("*.part"))


def test_only_the_host_makes_the_island(client: TestClient) -> None:
    guest = TestClient(client.app, base_url=str(client.base_url), client=GUEST)
    assert guest.post("/api/sources/example").status_code in (403, 421)


def test_a_failure_leaves_nothing_behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.executable", str(tmp_path / "missing.exe"))
    with pytest.raises(Refused):
        example.make(tmp_path)
    assert not list(tmp_path.iterdir())
