"""Turn prepared physical band values into page colours in bounded strips."""

from typing import Any

import numpy as np
from numpy.typing import NDArray

from geodacat.composer.colours import stops_for
from geodacat.composer.model import RasterStyle
from geodacat.preview.raster import hillshade, ramp
from geodacat.preview.view import difference

Array = NDArray[Any]


def position(style: RasterStyle, values: Array) -> Array:
    low, high = style.ranges[0]
    middle = style.middle
    if middle is None:
        x = np.clip((values - low) / (high - low), 0, 1)
    else:
        x = np.interp(values, [low, middle, high], [0, 0.5, 1])
    if style.mode == "steps":
        x = np.minimum(np.floor(x * style.steps), style.steps - 1) / (style.steps - 1)
    return 1 - x if style.reverse else x


def colour(style: RasterStyle, values: Array) -> Array:
    if style.classes and style.mode in ("stretched", "steps"):
        stops = sorted(style.classes, key=lambda s: s.value)
        keys = np.array([s.value for s in stops])
        table = np.array([list(bytes.fromhex(s.colour[1:])) for s in stops])
        if style.reverse:
            table = table[::-1]
        if style.mode == "steps":
            return np.asarray(
                table[np.searchsorted(keys, values).clip(0, len(keys) - 1)], dtype=np.uint8
            )
        return np.stack([np.interp(values, keys, col) for col in table.T], axis=-1).astype(np.uint8)
    return ramp(position(style, values), stops_for(style.ramp)).astype(np.uint8)


def rgba(style: RasterStyle, data: Array, metres: float) -> Array:
    bands = data[:-1]
    seen = (data[-1] > 0) & np.isfinite(bands).all(axis=0)
    value = bands[0]
    if style.mode == "classes":
        classes = sorted(style.classes, key=lambda s: s.value)
        keys = np.array([s.value for s in classes] + [np.inf])
        table = np.array(
            [(*bytes.fromhex(s.colour[1:]), 255 if s.visible else 0) for s in classes]
            + [(150, 150, 150, 255)],
            dtype=np.uint8,
        )
        at = np.searchsorted(keys, np.where(seen, value, np.inf))
        pixels: Array = table[np.where(keys[at] == value, at, len(classes))]
        pixels[~seen, 3] = 0
        return pixels
    if style.mode == "rgb":
        rgb = np.dstack(
            [
                np.clip((v - lo) / (hi - lo), 0, 1) * 255
                for v, (lo, hi) in zip(bands, style.ranges, strict=True)
            ]
        )
    else:
        if style.mode == "index":
            value = difference(bands[0], bands[1])
            seen &= np.isfinite(value)
        rgb = colour(style, np.where(seen, value, 0))
        if style.mode == "relief":
            if style.sun:
                sun = style.sun
                azimuth, angle = np.deg2rad([sun.azimuth % 360, sun.angle])
                heights = np.where(seen, value, np.nan)
                down, across = (
                    np.gradient(heights, metres)
                    if min(value.shape) > 1
                    else (np.zeros_like(value), np.zeros_like(value))
                )
                east = across * sun.factor
                south = down * sun.factor
                light = np.sin(angle) + np.cos(angle) * (
                    south * np.cos(azimuth) - east * np.sin(azimuth)
                )
                grey = 255 * np.nan_to_num(np.clip(light / np.sqrt(1 + east**2 + south**2), 0, 1))
                return np.dstack((grey, grey, grey, seen * 255)).astype(np.uint8)
            # Use the same exaggeration on both sides of every strip boundary.
            shade = hillshade(np.where(seen, value, np.nan), metres, factor=6)
            rgb = (rgb * shade[..., None]).clip(0, 255)
    return np.dstack((np.nan_to_num(rgb), seen * 255)).astype(np.uint8)
