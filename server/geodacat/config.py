"""Where GeoDaCat keeps its own files, and how the server listens."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from geodacat import place
from geodacat.paths import make_private

DEFAULT_PORT = 8737
PORT_ATTEMPTS = 20


def default_data_dir() -> Path:
    override = os.environ.get("GEODACAT_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", ""))
        if not base.is_absolute():  # the standard says to take it for missing
            base = Path.home() / ".local" / "share"
    return base / "GeoDaCat"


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
    data_dir: Path  # the folder of GeoDaCat. The catalogue may lie elsewhere (ADR 24)
    web_dir: Path
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def catalogue_dir(self) -> Path:
        return place.folder_of(self.data_dir)

    @property
    def thumbs(self) -> Path:
        return self.catalogue_dir / "thumbs"

    def create_folders(self) -> None:
        for folder in (self.data_dir, self.log_dir):
            make_private(folder)
