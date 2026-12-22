"""Files that a model names, such as its pictures. Runs only in a worker process."""

from pathlib import Path
from typing import Any
from urllib.parse import unquote

from trimesh.resolvers import Resolver

from geodacat.extract.wavefront import beside
from geodacat.paths import extended


class Beside(Resolver):
    """Gives `trimesh` what a model names, by the rules of `beside`. Its own way would follow a
    name to any computer."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def get(self, key: str) -> bytes:
        # glTF writes a space as %20.
        file = beside(self.folder, key) or beside(self.folder, unquote(key))
        if file is None:
            raise FileNotFoundError(key)
        return Path(extended(file)).read_bytes()

    def keys(self) -> list[str]:
        return []

    def namespaced(self, namespace: str) -> "Beside":
        return self  # a name with a folder is a folder more, not another place

    def write(self, name: str, data: Any) -> None:
        raise PermissionError("Nothing is written beside a model.")
