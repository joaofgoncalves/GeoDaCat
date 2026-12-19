"""What raster and vector previews have in common."""

import io
from dataclasses import dataclass

from PIL import Image

SIZE = 512  # pixels of the longer side
DETAIL = 2  # drawn this much larger, then reduced, for smooth edges


class NoPreview(Exception):
    """There is nothing to draw. The message is fit to show to the user."""


@dataclass(frozen=True)
class Picture:
    data: bytes
    partial: bool = False


def encode(image: Image.Image, partial: bool = False) -> Picture:
    longer = max(image.size)
    if longer < SIZE // 2:  # show the pixels of a tiny raster as squares instead of a blur
        factor = SIZE // longer
        size = (image.width * factor, image.height * factor)
        image = image.resize(size, Image.Resampling.NEAREST)
    image.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "WEBP", quality=82, method=4)
    return Picture(out.getvalue(), partial)
