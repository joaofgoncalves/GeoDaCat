from fastapi.testclient import TestClient

from geodacat import __version__
from geodacat.api.app import create_app
from geodacat.config import Settings


def test_health_page_and_unknown_addresses(settings: Settings) -> None:
    client = TestClient(create_app(settings), base_url="http://127.0.0.1:8737")
    assert client.get("/api/health").json()["version"] == __version__
    assert "GeoDaCat" in client.get("/").text
    assert client.get("/api/nothing-here").status_code == 404


def test_system_report_comes_from_a_worker(settings: Settings) -> None:
    client = TestClient(create_app(settings), base_url="http://127.0.0.1:8737")
    report = client.get("/api/system").json()
    assert report["ok"] is True, report
