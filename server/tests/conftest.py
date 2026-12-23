from collections.abc import Iterator
from pathlib import Path

import demo_data
import fixtures
import pytest
from api_helpers import BASE, HOST, Scanned, wait_until_idle
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.config import Settings
from geodacat.crawl.protection import crash_quietly

crash_quietly()  # what a test starts shows no window to whoever works on this computer


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<title>GeoDaCat</title>", encoding="utf-8")
    result = Settings(data_dir=tmp_path / "our data", web_dir=web)
    result.create_folders()
    return result


@pytest.fixture(scope="session")
def data(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[fixtures.Expected]]:
    """The generated folder with every format. Shared by all tests, which must not change it."""
    folder = tmp_path_factory.mktemp("Dados da Região")
    return folder, fixtures.build(folder)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as opened:
        yield opened


@pytest.fixture(scope="session")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("demo") / "Câmara"
    demo_data.build(folder)
    return folder


@pytest.fixture(scope="session")
def scanned(demo: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scanned]:
    ours = tmp_path_factory.mktemp("ours")
    settings = Settings(data_dir=ours, web_dir=ours)
    settings.create_folders()
    before = fixtures.snapshot(demo)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        answer = client.post("/api/sources", json={"path": f'"{demo}"'})
        assert answer.status_code == 201, answer.text
        yield Scanned(client, demo, wait_until_idle(client, answer.json()["id"]))
    assert fixtures.snapshot(demo) == before
