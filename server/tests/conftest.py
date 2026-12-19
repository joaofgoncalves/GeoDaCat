from pathlib import Path

import fixtures
import pytest

from geodacat.config import Settings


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
