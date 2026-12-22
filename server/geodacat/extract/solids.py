"""What readers of 3D models hand over. Runs only in a worker process."""

from dataclasses import dataclass, replace
from typing import Any, Self

import numpy as np
from numpy.typing import NDArray

Array = NDArray[Any]


@dataclass(frozen=True)
class Model:
    """Triangles with a colour for each or a picture on them, ready to be drawn. The corners are
    numbers of places, because neighbours share them: a large model would not fit otherwise."""

    places: NDArray[np.float64]  # m, 3
    triangles: NDArray[np.int32]  # n, 3
    colours: NDArray[np.uint8] | None  # n, 3
    uv: NDArray[np.float32] | None = None  # k, 2
    uv_triangles: NDArray[np.int32] | None = None  # n, 3; without it, those of the places
    texture: int | None = None  # number in `textures`

    @classmethod
    def of(cls, corners: Array, colours: Array | None) -> Self:
        """From triangles that share nothing: n, 3, 3."""
        numbers = np.arange(len(corners) * 3, dtype=np.int32).reshape(-1, 3)
        return cls(corners.reshape(-1, 3), numbers, colours)

    def moved(self, places: Array, shift: int = 0) -> "Model":
        """The same with other places, and textures counted from `shift`."""
        texture = None if self.texture is None else self.texture + shift
        return replace(self, places=places, texture=texture)


@dataclass(frozen=True)
class Scene:
    models: list[Model]
    points: NDArray[np.float64]
    point_colours: NDArray[np.uint8] | None
    textures: list[Array]
    vertices: int
    faces: int
    parts: int

    @property
    def bounds(self) -> tuple[Array, Array] | None:
        # Parts of one model often share all their places.
        places = list({id(m.places): m.places for m in self.models if len(m.triangles)}.values())
        if len(self.points):
            places.append(self.points)
        return bounds_of(places)


@dataclass(frozen=True)
class Survey:
    """What the catalogue wants to know about a model, without what only a picture needs."""

    bounds: tuple[Array, Array] | None
    vertices: int
    faces: int
    parts: int
    textures: int

    @classmethod
    def of(cls, scene: Scene, textures: int | None = None) -> Self:
        count = len(scene.textures) if textures is None else textures
        return cls(scene.bounds, scene.vertices, scene.faces, scene.parts, count)


def bounds_of(places: list[Array]) -> tuple[Array, Array] | None:
    """The lowest and the highest of each axis. Numbers that are none do not count."""
    lows, highs = [], []
    for some in places:
        good = some if np.isfinite(some).all() else some[np.isfinite(some).all(axis=1)]
        if len(good):
            lows.append(good.min(axis=0))
            highs.append(good.max(axis=0))
    if not lows:
        return None
    return np.min(lows, axis=0), np.max(highs, axis=0)
