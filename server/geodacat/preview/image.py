"""What raster and vector previews have in common."""

import io
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image
from shapely.geometry.base import BaseGeometry

SIZE = 512  # pixels of the longer side
DETAIL = 2  # drawn this much larger, then reduced, for smooth edges


class NoPreview(Exception):
    """There is nothing to draw. The message is fit to show to the user."""


@dataclass(frozen=True)
class Picture:
    data: bytes
    partial: bool = False
    # Both in the coordinates of the file.
    corners: Sequence[tuple[float, float]] = ()  # clockwise from the top left
    outline: BaseGeometry | None = None  # where there is data, unless that is everywhere


def encode(image: Image.Image, size: int) -> bytes:
    longer = max(image.size)
    if longer < size // 2:  # show the pixels of a tiny raster as squares instead of a blur
        factor = size // longer
        larger = (image.width * factor, image.height * factor)
        image = image.resize(larger, Image.Resampling.NEAREST)
    image.thumbnail((size, size), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "WEBP", quality=82, method=4)
    return out.getvalue()
