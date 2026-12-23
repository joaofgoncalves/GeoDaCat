from email.message import Message
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from geodacat import updates as module
from geodacat.catalog.database import Catalogue
from geodacat.updates import Updates, is_newer

PLACE = "somebody/geodacat"


def answer(_: str) -> dict[str, Any]:
    return {"tag_name": "v99.1.0", "html_url": f"https://github.com/{PLACE}/releases/v99.1.0"}


def unreachable(_: str) -> dict[str, Any]:
    raise OSError("no internet")


@pytest.mark.parametrize(
    ("version", "than", "newer"),
    [("1.10.0", "1.9.3", True), ("v1.0", "1.0", False), ("1.0.0-rc1", "0.9.0", False),
     ("0.9.0", "0.10.0", False), (None, "0.1", False), ("nonsense", "0.1", False)],
)  # fmt: skip
def test_which_version_is_newer(version: str | None, than: str, newer: bool) -> None:
    assert is_newer(version, than) is newer


def test_looking_for_updates(tmp_path: Path) -> None:
    catalogue = Catalogue(tmp_path)
    updates = Updates(catalogue, PLACE, answer)
    assert not updates.is_due()  # off until somebody wants it
    updates.look_by_itself(True)
    assert updates.is_due()
    updates.look_now()
    assert (updates.state.newest, updates.is_due()) == ("99.1.0", False)
    # What was found is still known after a start, also without internet.
    later = Updates(catalogue, PLACE, unreachable)
    later.look_now()
    assert (later.state.newest, later.state.problem) == ("99.1.0", "GitHub could not be reached.")
    catalogue.close()


def test_only_pages_of_the_project_become_a_link(tmp_path: Path) -> None:
    catalogue = Catalogue(tmp_path)
    updates = Updates(
        catalogue, PLACE, lambda _: {"tag_name": "v99", "html_url": "https://example.org/x"}
    )
    updates.look_now()
    assert (updates.state.newest, updates.state.page) == (None, None)
    catalogue.close()


def test_as_long_as_nothing_was_published(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    status = 404

    def urlopen(*_: Any, **__: Any) -> None:
        raise HTTPError("https://api.github.com", status, "", Message(), None)

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    catalogue = Catalogue(tmp_path)
    updates = Updates(catalogue, PLACE)
    updates.look_now()
    assert (updates.state.newest, updates.state.problem) == (None, None)
    assert updates.state.looked_at
    status = 403  # asked too often
    updates.look_now()
    assert updates.state.problem == "GitHub could not be reached."
    catalogue.close()


def test_nobody_is_asked_before_somebody_wants_it(client: TestClient) -> None:
    found = client.get("/api/updates").json()
    assert (found["possible"], found["look"], found["looked_at"]) == (True, False, None)


def test_without_a_public_place_nobody_is_asked(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    monkeypatch.setattr(module, "REPOSITORY", "")
    client: TestClient = request.getfixturevalue("client")
    found = client.get("/api/updates").json()
    assert (found["possible"], found["look"], found["is_newer"]) == (False, False, False)
    assert client.post("/api/updates/look").status_code == 409


def test_browsers_ask_for_the_start_page_each_time(client: TestClient) -> None:
    assert client.get("/").headers["cache-control"] == "no-cache"
