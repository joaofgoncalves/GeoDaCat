"""Where GeoDaCat keeps its own files, and how the server listens."""

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PORT = 8737
PORT_ATTEMPTS = 20


def default_data_dir() -> Path:
    override = os.environ.get("GEODACAT_DATA_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "GeoDaCat"


def default_web_dir() -> Path:
    """The built web interface: next to `server/` when installed, `web/dist` in the repository."""
    override = os.environ.get("GEODACAT_WEB_DIR")
    if override:
        return Path(override)
    root = Path(__file__).resolve().parents[2]
    built = root / "web" / "dist"
    return built if built.is_dir() else root / "web"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    web_dir: Path
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def gdal_side_files(self) -> Path:
        """GDAL writes its `.aux.xml` files here instead of next to the user's data."""
        return self.data_dir / "gdal-side-files"

    def create_folders(self) -> None:
        for folder in (self.data_dir, self.log_dir, self.gdal_side_files):
            folder.mkdir(parents=True, exist_ok=True)
