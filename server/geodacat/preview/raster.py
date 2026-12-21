"""Draws a small picture of a raster. Runs only in a worker process."""

import math
import re
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from osgeo import gdal
from PIL import Image

from geodacat.preview import outline
from geodacat.preview.image import NoPreview, Output, Picture, encode

# How much may be read for one picture. Over a network, patience is shorter.
LOCAL_LIMIT = 400_000_000
NETWORK_LIMIT = 80_000_000
LEAST = 160  # pixels; a coarser overall view says less than a sharp part
CLASSES = 40  # up to this many different whole numbers look like categories

ELEVATION = re.compile(
    r"(?<![a-z])(dem|dtm|dsm|mdt|mds|mde|dgm|dom|mnt|mns|elev\w*|altitud\w*|height|heights|"
    r"topo|relevo|srtm\w*|aster\w*|bathy\w*|batimetria)(?![a-z])",
    re.IGNORECASE,
)
# Where a scene says how it wants to be drawn: LOOK=radar, CLOUDS=34.5 (per cent).
HINTS = "GEODACAT"
HEIGHT_FORMATS = {"SRTMHGT", "DTED", "USGSDEM"}
LAND = ((0.00, (38, 92, 78)), (0.18, (110, 148, 92)), (0.40, (205, 196, 134)),
        (0.65, (176, 132, 90)), (0.85, (150, 118, 108)), (1.00, (246, 246, 248)))  # fmt: skip
VALUES = ((0.00, (45, 32, 92)), (0.25, (48, 92, 140)), (0.50, (42, 148, 138)),
          (0.75, (126, 200, 86)), (1.00, (250, 232, 60)))  # fmt: skip
CATEGORIES = (
    (79, 121, 167), (242, 142, 43), (89, 161, 79), (225, 87, 89), (118, 183, 178), (237, 201, 72),
    (176, 122, 161), (156, 117, 95), (255, 157, 167), (186, 176, 172),
)  # fmt: skip

Array = NDArray[Any]


@dataclass(frozen=True)
class Window:
    x: int
    y: int
    width: int
    height: int
    out_width: int
    out_height: int
    partial: bool = False


def draw(
    ds: Any, name: str, output: Output, on_network: bool = False, crs: str | None = None
) -> Picture:
    if ds.RasterCount == 0 or ds.RasterXSize == 0 or ds.RasterYSize == 0:
        raise NoPreview("The raster has no bands.")
    bands = choose_bands(ds)
    window = choose_window(ds, len(bands), output, NETWORK_LIMIT if on_network else LOCAL_LIMIT)
    layers = [read(ds.GetRasterBand(b), window) for b in bands]
    visible = np.all([np.isfinite(layer) for layer in layers], axis=0)
    visible &= read_mask(ds.GetRasterBand(bands[0]), window)
    if not visible.any():
        raise NoPreview("The raster holds no values.")
    band = ds.GetRasterBand(bands[0])
    if len(bands) == 3:
        # White for the brightest ground, not for the clouds, or the ground would be black.
        high = max(50.0, 98 - float(ds.GetMetadataItem("CLOUDS", HINTS) or 0))
        colours = np.dstack([stretch(layer, visible, high) for layer in layers])
    elif band.GetColorTable() is not None:
        colours = palette(band.GetColorTable(), layers[0], visible)
    else:
        colours = single_band(ds, band, layers[0], visible, name, window)
    alpha = np.where(visible, 255, 0).astype(np.uint8)
    image = Image.fromarray(np.dstack([colours, alpha]), "RGBA")
    image = square_pixels(image, ds)
    transform = ds.GetGeoTransform(can_return_null=True)
    if not transform:
        return Picture(encode(image, output), window.partial)

    def to_map(points: Array) -> Array:
        """From pixels of the picture to coordinates of the file."""
        column = window.x + points[:, 0] * window.width / window.out_width
        row = window.y + points[:, 1] * window.height / window.out_height
        x = transform[0] + column * transform[1] + row * transform[2]
        y = transform[3] + column * transform[4] + row * transform[5]
        return np.column_stack([x, y])

    wide, high = window.out_width, window.out_height
    found = to_map(np.array([(0, 0), (wide, 0), (wide, high), (0, high)], dtype=float))
    corners = [(float(x), float(y)) for x, y in found]
    return Picture(
        encode(image, output, corners, crs),
        window.partial,
        corners,
        None if window.partial else outline.of_raster(visible, to_map),
    )


def choose_bands(ds: Any) -> list[int]:
    count = ds.RasterCount
    if ds.GetRasterBand(1).GetColorTable() is not None or count < 3:
        return [1]
    meaning = {ds.GetRasterBand(i + 1).GetColorInterpretation(): i + 1 for i in range(count)}
    wanted = (gdal.GCI_RedBand, gdal.GCI_GreenBand, gdal.GCI_BlueBand)
    if all(colour in meaning for colour in wanted):
        return [meaning[colour] for colour in wanted]
    if count == 3 or ds.GetRasterBand(1).DataType == gdal.GDT_Byte:
        return [1, 2, 3]
    # Satellite scenes usually store blue, green, red, near infrared. Long series are not images.
    return [3, 2, 1] if count <= 16 else [1]


def choose_window(ds: Any, bands: int, output: Output, limit: int) -> Window:
    """The whole raster if that is affordable, otherwise its centre."""
    width, height = ds.RasterXSize, ds.RasterYSize
    size = output.size
    for factor in sorted({output.detail, 1, 0.5}, reverse=True):
        scale = min(1.0, size * factor / max(width, height))
        out = max(1, round(width * scale)), max(1, round(height * scale))
        if max(out) < min(LEAST, max(width, height)):
            break
        if cost(ds, bands, (0, 0, width, height), out) <= limit:
            return Window(0, 0, width, height, *out)
    side = size * output.detail
    w, h = min(width, side), min(height, side)
    return Window((width - w) // 2, (height - h) // 2, w, h, w, h, partial=True)


def cost(ds: Any, bands: int, area: tuple[int, int, int, int], out: tuple[int, int]) -> float:
    """Bytes GDAL must unpack, because it always reads whole blocks."""
    band = ds.GetRasterBand(1)
    width, height = area[2], area[3]
    level = band
    for i in range(band.GetOverviewCount()):
        overview = band.GetOverview(i)
        if overview is not None and overview.XSize >= out[0] and overview.XSize < level.XSize:
            level = overview
    width = max(1, round(width * level.XSize / band.XSize))
    height = max(1, round(height * level.YSize / band.YSize))
    block_x, block_y = level.GetBlockSize()
    across = min(math.ceil(width / block_x), out[0])
    down = min(math.ceil(height / block_y), out[1])
    size = max(1, gdal.GetDataTypeSizeBits(band.DataType) // 8)
    return float(across * down * block_x * block_y * size * bands)


def read(band: Any, w: Window) -> Array:
    data = band.ReadAsArray(w.x, w.y, w.width, w.height, w.out_width, w.out_height)
    if data is None:
        raise RuntimeError("The pixels could not be read.")
    if np.iscomplexobj(data):
        data = np.abs(data)
    return np.asarray(data, dtype=np.float32)  # exact enough to look at, and half the memory


def read_mask(band: Any, w: Window) -> Array:
    mask = band.GetMaskBand().ReadAsArray(w.x, w.y, w.width, w.height, w.out_width, w.out_height)
    return np.asarray(mask) > 0


def span(values: Array, low: float = 2, high: float = 98) -> tuple[float, float]:
    first, last = np.percentile(values, (low, high))
    if last <= first:
        first, last = float(values.min()), float(values.max())
    return float(first), float(last)


def scaled(layer: Array, visible: Array, high: float = 98) -> Array:
    first, last = span(layer[visible], high=high)
    with np.errstate(invalid="ignore", over="ignore"):
        result = (layer - first) / (last - first) if last > first else np.full_like(layer, 0.5)
    return np.clip(np.nan_to_num(result), 0, 1)


def stretch(layer: Array, visible: Array, high: float = 98) -> Array:
    values = layer[visible]
    if values.min() >= 0 and 100 < values.max() <= 255:
        return np.nan_to_num(layer).clip(0, 255).astype(np.uint8)  # already an ordinary picture
    return np.asarray(scaled(layer, visible, high) * 255, dtype=np.uint8)


def ramp(values: Array, stops: tuple[tuple[float, tuple[int, int, int]], ...]) -> Array:
    at = [position for position, _ in stops]
    return np.dstack([np.interp(values, at, [colour[i] for _, colour in stops]) for i in range(3)])


def palette(table: Any, layer: Array, visible: Array) -> Array:
    count = table.GetCount()
    colours = np.array([table.GetColorEntry(i)[:3] for i in range(count)] or [(0, 0, 0)])
    index = np.where(visible, np.nan_to_num(layer), 0).clip(0, max(0, count - 1)).astype(int)
    return np.asarray(colours[index], dtype=np.uint8)


def single_band(
    ds: Any, band: Any, layer: Array, visible: Array, name: str, window: Window
) -> Array:
    if ds.GetMetadataItem("LOOK", HINTS) == "radar":
        # Echoes differ by powers of ten.
        grey = scaled(np.log10(np.maximum(layer, 1)), visible) * 255
        return np.asarray(np.dstack([grey, grey, grey]), dtype=np.uint8)
    if is_elevation(ds, band, name):
        shade = hillshade(np.where(visible, layer, np.nan), pixel_in_metres(ds, window))
        return np.asarray((ramp(scaled(layer, visible), LAND) * shade[..., None]).clip(0, 255),
                          dtype=np.uint8)  # fmt: skip
    if np.equal(np.mod(layer[visible], 1), 0).all():
        found = np.unique(layer[visible])
        if 2 < len(found) <= CLASSES:
            order = np.searchsorted(found, np.where(visible, layer, found[0]))
            return np.asarray(np.array(CATEGORIES)[order % len(CATEGORIES)], dtype=np.uint8)
    if band.DataType == gdal.GDT_Byte:
        grey = stretch(layer, visible)
        return np.dstack([grey, grey, grey])
    return np.asarray(ramp(scaled(layer, visible), VALUES), dtype=np.uint8)


def is_elevation(ds: Any, band: Any, name: str) -> bool:
    if ds.GetDriver().ShortName in HEIGHT_FORMATS:
        return True
    if band.DataType == gdal.GDT_Byte:
        return False
    words = re.sub(r"[_\-.\s\d]+", " ", f"{name} {band.GetDescription() or ''}")
    return bool(ELEVATION.search(words))


def pixel_in_metres(ds: Any, window: Window) -> float:
    transform = ds.GetGeoTransform(can_return_null=True)
    size = abs(transform[1]) if transform else 1.0
    srs = ds.GetSpatialRef()
    if srs is not None and srs.IsGeographic():
        size *= 111_000
    return max(size * window.width / window.out_width, 1e-6)


def hillshade(heights: Array, pixel: float, factor: float | None = None) -> Array:
    """Light from the north-west. Flat areas stay at 1, so the colours keep their meaning."""
    if min(heights.shape) < 2:
        return np.ones_like(heights)
    down, across = np.gradient(heights, pixel)
    if factor is None:
        # At small scale real slopes look flat. Exaggerate until the typical slope is visible.
        steep = np.hypot(across, down)
        typical = float(np.nanpercentile(steep, 90)) if np.isfinite(steep).any() else 0.0
        if typical <= 0:
            return np.ones_like(heights)
        factor = min(0.7 / typical, 50.0)
    light = 1 + (across * factor + down * factor) * 0.45
    return np.asarray(np.nan_to_num(light, nan=1.0).clip(0.45, 1.35))


def square_pixels(image: Image.Image, ds: Any) -> Image.Image:
    """A degree of longitude is shorter than one of latitude away from the equator."""
    transform = ds.GetGeoTransform(can_return_null=True)
    if not transform or not transform[1] or not transform[5]:
        return image
    ratio = abs(transform[1] / transform[5])
    srs = ds.GetSpatialRef()
    if srs is not None and srs.IsGeographic():
        middle = transform[3] + transform[5] * ds.RasterYSize / 2
        ratio *= max(0.2, math.cos(math.radians(max(-85.0, min(85.0, middle)))))
    if 0.98 < ratio < 1.02 or not 0.05 < ratio < 20:
        return image
    width, height = image.size
    size = (max(1, round(width * ratio)), height) if ratio < 1 else (
        width, max(1, round(height / ratio)))  # fmt: skip
    return image.resize(size, Image.Resampling.LANCZOS)
