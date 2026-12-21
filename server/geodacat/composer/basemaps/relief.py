"""Terrarium RGB is a signed elevation with a fractional blue channel."""

import numpy as np

from geodacat.composer.prepare import Array
from geodacat.preview.raster import hillshade


def heights(rgb: Array) -> Array:
    result: Array = (
        rgb[0].astype(np.float32) * 256 + rgb[1] - 32768 + rgb[2].astype(np.float32) / 256
    )
    return result


def shade(rgb: Array, pixel: float) -> Array:
    values = heights(rgb)
    sample = values[::4, ::4]
    down, across = np.gradient(sample, max(0.1, pixel) * 4)
    typical = float(np.percentile(np.hypot(down, across), 90))
    factor = min(50, 0.7 / max(0.001, typical))
    out = np.empty_like(values, dtype=np.uint8)
    for start in range(0, len(values), 256):
        a = max(0, start - 1)
        lit = hillshade(values[a : start + 257], max(0.1, pixel), factor)
        out[start : start + 256] = np.clip(lit[start - a : start - a + 256] * 234, 0, 255).astype(
            np.uint8
        )
    return out
