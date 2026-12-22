"""Reads STL files that are written as text. Runs only in a worker process."""

from pathlib import Path

import numpy as np

from geodacat.extract.blocks import Block, Lines, Unusual, blocks_of
from geodacat.extract.solids import Model, Scene
from geodacat.paths import extended


def is_text(path: Path) -> bool:
    """Files of numbers may begin with `solid` too, but have no such words soon after it."""
    with Path(extended(path)).open("rb") as file:
        start = file.read(4096)
    return start.lstrip()[:5].lower() == b"solid" and b"vertex" in start.lower()


def scene(path: Path) -> Scene:
    """Raises Unusual when another reader should try."""
    found = []
    parts = 0
    for data in blocks_of(path):
        for word in (b"vertex", b"VERTEX"):
            data = data.replace(word, b"v     ")
        block = Block.of(data)
        parts += data.count(b"endsolid") + data.count(b"ENDSOLID")
        wanted = (block.first == ord("v")) & block.is_apart
        if wanted.any():
            values, width = Lines.of(block, wanted).floats()
            if (width != 3).any():
                raise Unusual("A corner does not have three values.")
            found.append(values.reshape(-1, 3))
    places = np.concatenate(found) if found else np.zeros((0, 3))
    if len(places) % 3:
        raise Unusual("A triangle does not have three corners.")
    faces = len(places) // 3
    models = [Model.of(places.reshape(-1, 3, 3), None)] if faces else []
    return Scene(models, np.zeros((0, 3)), None, [], len(places), faces, max(1, parts))
