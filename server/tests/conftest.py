from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from geodacat.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<title>GeoDaCat</title>", encoding="utf-8")
    result = Settings(data_dir=tmp_path / "our data", web_dir=web)
    result.create_folders()
    return result


@pytest.fixture
def data_folder(tmp_path: Path) -> Path:
    """Stands for a folder of the user. Nothing may change in it."""
    folder = tmp_path / "Dados da Região"
    folder.mkdir()
    with rasterio.open(
        folder / "elevação.tif", "w", driver="GTiff", width=20, height=10, count=1,
        dtype="float32", crs="EPSG:3763", transform=from_origin(-87000, -100000, 50, 50),
    ) as out:  # fmt: skip
        out.write(np.arange(200, dtype="float32").reshape(1, 10, 20))
    (folder / "corrupt.tif").write_bytes(b"II*\x00" + b"\xff" * 200)
    return folder
