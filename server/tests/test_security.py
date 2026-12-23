from collections.abc import Iterator

import pytest
from api_helpers import BASE, HOST
from fastapi.testclient import TestClient

from geodacat.api import security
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


def test_no_page_shows_this_one_inside_itself_and_foreign_scripts_do_not_run(
    client: TestClient,
) -> None:
    evil = {"origin": "https://evil.example"}
    for answer in (
        client.get("/"), client.get("/api/health"), client.get("/api/nothing-here"),
        client.get("/api/health", headers=evil),
    ):  # fmt: skip
        assert answer.headers["x-frame-options"] == "DENY"
        assert answer.headers["x-content-type-options"] == "nosniff"
        policy = answer.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in policy and "script-src 'self';" in policy


def test_nobody_opens_a_folder_by_a_link(client: TestClient) -> None:
    """Windows would sign in to that server. Images and links are GET, and tell no origin."""
    place = r"\\evil.example\x"
    for address in ("/api/browse", "/api/repair/files"):
        answer = client.get(address, params={"path": place, "folder": place})
        assert answer.status_code == 404


def test_a_request_may_not_be_endless(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "LARGEST_BODY", 1000)
    assert client.post("/api/search", json={}).status_code != 413
    large = b'{"query": {"text": "' + b"x" * 2000 + b'"}}'
    assert client.post("/api/search", content=large).status_code == 413

    def pieces() -> Iterator[bytes]:  # without saying how much it will be
        yield from (large[i : i + 100] for i in range(0, len(large), 100))

    cut_off = client.post("/api/search", content=pieces())
    assert cut_off.status_code == 400 and "body" in cut_off.text
    assert client.post("/api/search", json={}, headers={"content-length": "x"}).status_code == 413
