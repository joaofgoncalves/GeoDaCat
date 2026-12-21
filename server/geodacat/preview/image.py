"""What raster and vector previews have in common."""

import io
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Self

from PIL import Image
from shapely.geometry.base import BaseGeometry

from geodacat.geometry import measure
from geodacat.preview.layout import Layout, compose

SIZE = 512  # pixels of the longer side of an ordinary preview
LARGEST = 6000  # more needs too much memory while drawing
BLOCKY = 3  # enlarged this much, pixels are shown as squares instead of a blur

Format = Literal["webp", "png", "jpeg", "tiff"]


class NoPreview(Exception):
    """There is nothing to draw. The message is fit to show to the user."""


@dataclass(frozen=True)
class Output:
    """How the picture should come out. The defaults make an ordinary preview."""

    size: int = SIZE
    format: Format = "webp"
    quality: int = 82
    dpi: int | None = None
    transparent: bool = True
    exact: bool = False  # enlarge small rasters to exactly this size
    layout: Layout | None = None  # title, scale bar and north arrow around the picture
    look: str = ""  # of a point cloud; "" is the usual one, "*" all others at once

    @classmethod
    def from_json(cls, values: dict[str, Any]) -> Self:
        layout = values.get("layout")
        return cls(**{**values, "layout": Layout(**layout) if layout else None})

    @property
    def detail(self) -> int:
        """Drawn this much larger, then reduced, for smooth edges."""
        return 2 if self.size <= 2500 else 1

    @property
    def weight(self) -> float:
        """Lines and points grow with the picture, but more slowly."""
        return math.sqrt(self.size / SIZE)


@dataclass(frozen=True)
class Picture:
    data: bytes
    partial: bool = False
    # Both in the coordinates of the file.
    corners: Sequence[tuple[float, float]] = ()  # clockwise from the top left
    outline: BaseGeometry | None = None  # where there is data, unless that is everywhere
    facts: dict[str, Any] = field(default_factory=dict)  # known only after reading everything
    looks: dict[str, bytes] = field(default_factory=dict)  # when all others were asked for


def fitted(image: Image.Image, output: Output) -> Image.Image:
    longer = max(image.size)
    factor = output.size / longer
    if factor > 1 and not output.exact:
        # A tiny raster becomes larger by whole steps, so that its pixels stay squares.
        factor = output.size // longer if longer < output.size // 2 else 1
    if factor == 1:
        return image
    size = (max(1, round(image.width * factor)), max(1, round(image.height * factor)))
    if factor > 1 and not output.exact:
        return image.resize(size, Image.Resampling.NEAREST)
    return resized(image, size)


def resized(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    factor = max(size) / max(image.size)
    if factor < 1:
        return image.resize(size, Image.Resampling.LANCZOS)
    blocky = factor >= BLOCKY
    return image.resize(size, Image.Resampling.NEAREST if blocky else Image.Resampling.BICUBIC)


def encode(
    image: Image.Image,
    output: Output,
    corners: Sequence[tuple[float, float]] = (),
    crs: str | None = None,
) -> bytes:
    """`corners` and `crs` tell where the picture is. The scale bar and the arrow need them."""
    if output.layout and not output.layout.is_empty:
        ground = measure(corners, image.size, crs)
        image = compose(image, output.size, output.layout, ground, resized)
    else:
        image = fitted(image, output)
    if output.format == "jpeg" or not output.transparent:
        paper = Image.new("RGB", image.size, "white")
        paper.paste(image, mask=image.getchannel("A") if image.mode == "RGBA" else None)
        image = paper
    options: dict[str, Any] = {}
    if output.format in ("jpeg", "webp"):
        options["quality"] = output.quality
    if output.format == "webp":
        options["method"] = 4
    elif output.dpi:  # WebP has no place to note the resolution
        options["dpi"] = (output.dpi, output.dpi)
    if output.format == "jpeg":
        options |= {"optimize": True, "subsampling": 0 if output.quality >= 90 else 2}
    elif output.format == "tiff":
        options["compression"] = "tiff_lzw"
    out = io.BytesIO()
    image.save(out, output.format.upper(), **options)
    return out.getvalue()
