import pytest
from api_helpers import BASE, HOST
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.config import Settings


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), base_url=BASE, client=HOST)


@pytest.mark.parametrize("host", ["127.0.0.1:8737", "localhost:8737", "[::1]:8737", "LOCALHOST"])
def test_own_addresses_are_answered(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"host": host}).status_code == 200


@pytest.mark.parametrize(
    "host", ["evil.example:8737", "127.0.0.1.evil.example", "evil.example@x", "", "[bad"]
)
def test_foreign_host_names_are_refused(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"host": host}).status_code == 403


@pytest.mark.parametrize("origin", ["https://evil.example", "http://localhost:3000", "null"])
def test_requests_from_other_websites_are_refused(client: TestClient, origin: str) -> None:
    assert client.get("/api/health", headers={"origin": origin}).status_code == 403


def test_own_page_is_accepted(client: TestClient) -> None:
    headers = {"origin": BASE, "sec-fetch-site": "same-origin"}
    assert client.get("/api/health", headers=headers).status_code == 200


def test_embedded_api_requests_are_refused_but_links_to_the_app_work(client: TestClient) -> None:
    cross = {"sec-fetch-site": "cross-site"}
    assert client.get("/api/health", headers=cross).status_code == 403
    assert client.get("/", headers=cross).status_code == 200
