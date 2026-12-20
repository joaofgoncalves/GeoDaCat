"""Shows a raster on the map in full detail: tiles, statistics and single values.

Runs only in a worker process, which keeps the raster open between questions.
"""

import io
import math
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from osgeo import gdal
from PIL import Image
from pyproj import Transformer

from geodacat.preview.image import NoPreview, Output
from geodacat.preview.raster import (
    CATEGORIES,
    CLASSES,
    HINTS,
    LAND,
    LOCAL_LIMIT,
    VALUES,
    Array,
    choose_bands,
    choose_window,
    hillshade,
    is_elevation,
    ramp,
    read,
    read_mask,
)  # fmt: skip

TILE = 256
WORLD = 20037508.342789244  # half the width of the web map, in metres
MERCATOR = "EPSG:3857"
MOST_READ = 8  # times the width of a tile; more would take seconds without overviews
SAMPLE = Output(size=400)
BINS = 64
SAMPLES = 40  # small versions that are remembered, under a megabyte each
WARPED = 6  # ways to look that stay open
RADAR_FLOOR = 1e-6

RAMPS: dict[str, tuple[tuple[float, tuple[int, int, int]], ...]] = {
    "values": VALUES,
    "grey": ((0.0, (0, 0, 0)), (1.0, (255, 255, 255))),
    "land": LAND,
    "heat": ((0.0, (12, 8, 38)), (0.25, (92, 18, 110)), (0.5, (188, 55, 84)),
             (0.75, (249, 142, 9)), (1.0, (252, 255, 164))),
    "health": ((0.0, (165, 0, 38)), (0.25, (244, 109, 67)), (0.5, (254, 224, 139)),
               (0.75, (102, 189, 99)), (1.0, (0, 104, 55))),
    "water": ((0.0, (140, 81, 10)), (0.3, (223, 194, 125)), (0.5, (240, 240, 235)),
              (0.75, (90, 170, 200)), (1.0, (8, 64, 129))),
}  # fmt: skip

# Combinations by the colours they need. The first that fits is shown at first.
COMBINATIONS = (
    ("natural", ("red", "green", "blue")),
    ("infrared", ("nir", "red", "green")),
    ("shortwave", ("swir22", "nir", "red")),
    ("agriculture", ("swir16", "nir", "blue")),
)
# Normalised differences: (a - b) / (a + b). The range is the same for every scene, so that two
# dates can be compared.
INDICES = (
    ("ndvi", ("nir", "red"), "health", (-0.1, 0.9)),
    ("ndwi", ("green", "nir"), "water", (-0.8, 0.8)),
    ("ndmi", ("nir", "swir16"), "water", (-0.4, 0.6)),
    ("nbr", ("nir", "swir22"), "health", (-0.4, 0.8)),
)
ALIKE = {"nir": ("nir", "nir08"), "swir16": ("swir16",), "swir22": ("swir22",)}
SENSE = {
    "Red": "red", "Green": "green", "Blue": "blue", "NIR": "nir", "Coastal": "coastal",
    "Pan": "pan",
}  # fmt: skip
SCL = (
    "No data", "Defective", "Dark or shadow", "Cloud shadow", "Vegetation", "Not vegetated",
    "Water", "Unclassified", "Cloud, medium", "Cloud, high", "Thin cirrus", "Snow or ice",
)  # fmt: skip


@dataclass(frozen=True)
class Style:
    """How to turn bands into colours. One band, three, or two for an index."""

    bands: tuple[int, ...]
    ranges: tuple[tuple[float, float], ...] = ()
    ramp: str = "values"
    index: bool = False
    mode: Literal["plain", "log", "classes", "relief"] = "plain"


@dataclass
class View:
    ds: Any
    name: str
    crs: str | None
    meanings: list[str | None] = field(default_factory=list)
    warped: dict[tuple[Any, ...], Any] = field(default_factory=dict)
    sampled: dict[tuple[int, ...], tuple[list[Array], Array]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        ds = self.ds
        if ds.RasterCount == 0 or not self.crs:
            raise NoPreview("GeoDaCat does not know where this raster lies.")
        if ds.GetGeoTransform(can_return_null=True) is None and ds.GetGCPCount() == 0:
            raise NoPreview("This raster has no coordinates of its own.")
        if not self.meanings:
            self.meanings = [meaning(ds.GetRasterBand(i + 1)) for i in range(ds.RasterCount)]

    # ---------- what there is ----------

    def describe(self) -> dict[str, Any]:
        base = self.on_map((1,))
        x, across, _, y, _, down = base.GetGeoTransform()
        width, height = base.RasterXSize, base.RasterYSize
        to_globe = Transformer.from_crs(MERCATOR, "EPSG:4326", always_xy=True)
        west, south = to_globe.transform(x, y + height * down)
        east, north = to_globe.transform(x + width * across, y)
        band = base.GetRasterBand(1)
        smallest = band.GetOverviewCount() and band.GetOverview(band.GetOverviewCount() - 1).XSize
        reach = MOST_READ * (width / smallest if smallest else 1)
        zoom = math.log2(2 * WORLD / TILE / across)  # where a pixel of the map is one of the file
        return {
            "bands": [self.about_band(i) for i in range(1, self.ds.RasterCount + 1)][:500],
            "looks": self.looks(),
            "ramps": {name: [[at, list(colour)] for at, colour in r] for name, r in RAMPS.items()},
            "bounds": [west, south, east, north],
            "min_zoom": max(0, math.ceil(zoom - math.log2(reach))),
            "max_zoom": min(24, max(0, math.ceil(zoom))),
        }

    def about_band(self, number: int) -> dict[str, Any]:
        band = self.ds.GetRasterBand(number)
        return {
            "number": number,
            "name": band.GetDescription() or None,
            "meaning": self.meanings[number - 1],
            "unit": band.GetUnitType() or None,
            "wavelength": float(band.GetMetadataItem("MICROMETRES", HINTS) or 0) or None,
        }

    def find(self, wanted: str) -> int | None:
        for name in ALIKE.get(wanted, (wanted,)):
            if name in self.meanings:
                return self.meanings.index(name) + 1
        return None

    def looks(self) -> list[dict[str, Any]]:
        """Ways to look at this raster that make sense, the usual one first."""
        found: list[dict[str, Any]] = []
        single = self.ds.RasterCount < 3 or self.ds.GetRasterBand(1).GetColorTable() is not None
        for name, wanted in COMBINATIONS:
            bands = [self.find(one) for one in wanted]
            if not single and all(bands):
                found.append({"id": name, "bands": bands})
        if not found:
            usual = choose_bands(self.ds)
            found.append({"id": "bands" if len(usual) == 3 else "band", "bands": usual,
                          **({} if len(usual) == 3 else self.single(usual[0]))})  # fmt: skip
        for name, pair, colours, usual_range in INDICES:
            bands = [self.find(one) for one in pair]
            if all(bands):
                found.append({"id": name, "bands": bands, "index": True, "ramp": colours,
                              "range": list(usual_range)})  # fmt: skip
        if "classes" in self.meanings:
            number = self.meanings.index("classes") + 1
            found.append({"id": "classes", "bands": [number], "mode": "classes"})
        return found

    def single(self, number: int) -> dict[str, Any]:
        """How one band alone is best shown."""
        band = self.ds.GetRasterBand(number)
        if self.ds.GetMetadataItem("LOOK", HINTS) == "radar":
            return {"mode": "log", "ramp": "grey"}
        if band.GetColorTable() is not None or self.classes(number):
            return {"mode": "classes"}
        if is_elevation(self.ds, band, self.name):
            return {"mode": "relief", "ramp": "land"}
        return {"ramp": "grey" if band.DataType == gdal.GDT_Byte else "values"}

    # ---------- numbers ----------

    def physical(self, number: int, raw: Array) -> Array:
        band = self.ds.GetRasterBand(number)
        scale, offset = band.GetScale(), band.GetOffset()
        if scale in (None, 1.0) and offset in (None, 0.0):
            return raw
        return np.asarray(raw * (scale or 1.0) + (offset or 0.0), dtype=np.float32)

    def sample(self, bands: tuple[int, ...]) -> tuple[list[Array], Array]:
        """The whole raster, small, or its centre when that would take too long."""
        if bands not in self.sampled:
            if len(self.sampled) >= SAMPLES:
                self.sampled.clear()
            window = choose_window(self.ds, len(bands), SAMPLE, LOCAL_LIMIT)
            raw = [read(self.ds.GetRasterBand(b), window) for b in bands]
            seen = np.all([np.isfinite(layer) for layer in raw], axis=0)
            for b in bands:
                seen &= read_mask(self.ds.GetRasterBand(b), window)
            self.sampled[bands] = ([self.physical(b, r) for b, r in zip(bands, raw, strict=True)],
                                   seen)  # fmt: skip
        return self.sampled[bands]

    def channels(self, style: Style, layers: list[Array]) -> list[Array]:
        if style.index:
            return [difference(layers[0], layers[1])]
        if style.mode == "log":
            return [np.asarray(20 * np.log10(np.maximum(layers[0], RADAR_FLOOR)))]
        return layers

    def statistics(self, style: Style) -> dict[str, Any]:
        if style.mode == "classes":
            return {"channels": [], "classes": self.legend(style.bands[0])}
        layers, seen = self.sample(style.bands)
        found = []
        for layer in self.channels(style, layers):
            values = layer[seen & np.isfinite(layer)]
            if len(values) == 0:
                raise NoPreview("The raster holds no values.")
            low, high = np.percentile(values, (2, 98))
            first, last = np.percentile(values, (0.2, 99.8))
            if last <= first:
                first, last = float(values.min()), float(values.max()) or 1.0
            if high <= low:
                low, high = first, last
            if style.index:
                first, last = max(-1.0, first), min(1.0, last)
            counts, _ = np.histogram(values, BINS, (float(first), max(float(last), first + 1e-9)))
            found.append(
                {
                    "low": rounded(low), "high": rounded(high),
                    "first": rounded(first), "last": rounded(last),
                    "min": rounded(values.min()), "max": rounded(values.max()),
                    "mean": rounded(values.mean(dtype=np.float64)),
                    "deviation": rounded(values.std(dtype=np.float64)),
                    "counts": counts.tolist(),
                }
            )  # fmt: skip
        return {"channels": found, "classes": [], "covered": float(seen.mean())}

    def classes(self, number: int) -> list[float]:
        """The different values, when they are few and whole, as in a land cover map."""
        (layer,), seen = self.sample((number,))
        values = layer[seen]
        if len(values) == 0 or not np.equal(np.mod(values, 1), 0).all():
            return []
        found = np.unique(values)
        table = self.ds.GetRasterBand(number).GetColorTable()
        few = 2 < len(found) <= CLASSES or (table is not None and len(found) <= 256)
        return [float(v) for v in found] if few else []

    def colours_of(self, number: int, classes: list[float]) -> list[tuple[int, int, int]]:
        table = self.ds.GetRasterBand(number).GetColorTable()
        if table is not None:
            return [tuple(table.GetColorEntry(int(v))[:3]) for v in classes]
        return [CATEGORIES[i % len(CATEGORIES)] for i in range(len(classes))]

    def legend(self, number: int) -> list[dict[str, Any]]:
        classes = self.classes(number)
        (layer,), seen = self.sample((number,))
        band = self.ds.GetRasterBand(number)
        names = list(band.GetCategoryNames() or [])
        if self.meanings[number - 1] == "classes":
            names = list(SCL)
        total = max(1, int(seen.sum()))
        return [
            {
                "value": value,
                "name": (names[int(value)] or None) if 0 <= value < len(names) else None,
                "colour": list(colour),
                "share": float((layer[seen] == value).sum() / total),
            }
            for value, colour in zip(classes, self.colours_of(number, classes), strict=True)
        ]  # fmt: skip

    # ---------- pixels ----------

    def on_map(self, bands: tuple[int, ...], smooth: bool = True) -> Any:
        """The raster in the projection of web maps, computed as it is looked at."""
        key = (bands, smooth)
        if key not in self.warped:
            if len(self.warped) >= WARPED:
                self.warped.pop(next(iter(self.warped)))
            self.warped[key] = gdal.Warp(
                "", self.ds, format="VRT", srcSRS=self.crs, dstSRS=MERCATOR, dstAlpha=True,
                srcBands=list(bands), dstBands=list(range(1, len(bands) + 1)),
                resampleAlg="bilinear" if smooth else "near",
            )  # fmt: skip
        return self.warped[key]

    def tile(self, z: int, x: int, y: int, style: Style) -> bytes | None:
        """One square of the web map, or None where the raster does not reach."""
        size = 2 * WORLD / 2**z
        west, north = -WORLD + x * size, WORLD - y * size
        raster = self.on_map(style.bands, smooth=style.mode != "classes")
        x0, across, _, y0, _, down = raster.GetGeoTransform()
        margin = 1 if style.mode == "relief" else 0  # slopes need their neighbours
        pixels = TILE + 2 * margin
        step = size / TILE
        # Where this square lies, in pixels of the raster.
        left = (west - margin * step - x0) / across
        top = (north + margin * step - y0) / down
        wide, high = pixels * step / across, -pixels * step / down
        data = cut(raster, left, top, wide, high, pixels)
        if data is None:
            return None
        seen = data[-1] > 0
        if not seen.any():
            return None
        layers = [
            self.physical(b, np.asarray(np.abs(raw) if np.iscomplexobj(raw) else raw, np.float32))
            for b, raw in zip(style.bands, data[:-1], strict=True)
        ]
        colours, seen = self.paint(style, layers, seen, step)
        inside = slice(margin, margin + TILE)
        rgba = np.dstack([colours, np.where(seen, 255, 0)]).astype(np.uint8)[inside, inside]
        out = io.BytesIO()
        Image.fromarray(rgba, "RGBA").save(out, "WEBP", quality=88, method=1)
        return out.getvalue()

    def paint(
        self, style: Style, layers: list[Array], seen: Array, step: float
    ) -> tuple[Array, Array]:
        if style.mode == "classes":
            classes = np.asarray(self.classes(style.bands[0]))
            table = np.asarray([*self.colours_of(style.bands[0], list(classes)), (150, 150, 150)])
            at = np.searchsorted(classes, layers[0]).clip(0, len(classes) - 1)
            known = classes[at] == layers[0] if len(classes) else np.zeros_like(seen)
            return table[np.where(known, at, len(classes))], seen
        values = self.channels(style, layers)
        seen = seen & np.all([np.isfinite(v) for v in values], axis=0)
        scaled = [
            np.nan_to_num((v - low) / (high - low if high > low else 1.0)).clip(0, 1)
            for v, (low, high) in zip(values, style.ranges, strict=True)
        ]
        if len(scaled) == 3:
            return np.dstack(scaled) * 255, seen
        colours = ramp(scaled[0], RAMPS.get(style.ramp, VALUES))
        if style.mode == "relief":
            shade = hillshade(np.where(seen, values[0], np.nan), step)
            colours = (colours * shade[..., None]).clip(0, 255)
        return colours, seen

    def values(self, lon: float, lat: float) -> dict[str, Any]:
        """What the file itself holds at a place, not what is shown."""
        point = Transformer.from_crs("EPSG:4326", self.crs, always_xy=True).transform(lon, lat)
        if self.ds.GetGeoTransform(can_return_null=True) is None:
            return {"inside": False}
        column, row = pixel_at(self.ds, *point)
        if not (0 <= column < self.ds.RasterXSize and 0 <= row < self.ds.RasterYSize):
            return {"inside": False}
        count = min(self.ds.RasterCount, 500)
        raw = self.ds.ReadAsArray(column, row, 1, 1, band_list=list(range(1, count + 1)))
        numbers = np.abs(np.asarray(raw).reshape(count)).astype(np.float64) if np.iscomplexobj(
            raw) else np.asarray(raw).reshape(count).astype(np.float64)  # fmt: skip
        found = []
        for i, number in enumerate(numbers, 1):
            band = self.ds.GetRasterBand(i)
            nothing = band.GetNoDataValue()
            empty = not np.isfinite(number) or (nothing is not None and number == nothing)
            scale, offset = band.GetScale() or 1.0, band.GetOffset() or 0.0
            found.append(
                {
                    "raw": None if empty else rounded(number),
                    "value": None if empty else rounded(number * scale + offset),
                }
            )
        return {"inside": True, "column": column, "row": row, "x": rounded(point[0]),
                "y": rounded(point[1]), "bands": found}  # fmt: skip


def meaning(band: Any) -> str | None:
    if known := band.GetMetadataItem("MEANING", HINTS):
        return str(known)
    return SENSE.get(gdal.GetColorInterpretationName(band.GetColorInterpretation()))


def rounded(value: float) -> float:
    return float(f"{float(value):.6g}")


def difference(a: Array, b: Array) -> Array:
    with np.errstate(divide="ignore", invalid="ignore"):
        found = (a - b) / (a + b)
    # Dark pixels can be slightly negative after the correction, which makes nonsense of it.
    return np.asarray(np.where(np.abs(found) <= 1, found, np.nan), dtype=np.float32)


def pixel_at(ds: Any, x: float, y: float) -> tuple[int, int]:
    inverse = gdal.InvGeoTransform(ds.GetGeoTransform())
    column, row = gdal.ApplyGeoTransform(inverse, x, y)
    return math.floor(column), math.floor(row)


def cut(raster: Any, left: float, top: float, wide: float, high: float, size: int) -> Any | None:
    """A window that may reach over the edges. What lies outside stays 0, also in the mask."""
    width, height = raster.RasterXSize, raster.RasterYSize
    x0, y0 = max(0.0, left), max(0.0, top)
    x1, y1 = min(float(width), left + wide), min(float(height), top + high)
    if x1 - x0 < 1e-6 or y1 - y0 < 1e-6:
        return None
    # The part of the tile that the raster covers, in pixels of the tile.
    column, row = round((x0 - left) / wide * size), round((y0 - top) / high * size)
    columns = max(1, min(size - column, round((x1 - x0) / wide * size)))
    rows = max(1, min(size - row, round((y1 - y0) / high * size)))
    if column >= size or row >= size:
        return None
    # With fractions of pixels, so that neighbouring tiles fit together.
    part = raster.ReadAsArray(x0, y0, x1 - x0, y1 - y0, buf_xsize=columns, buf_ysize=rows)
    if part is None:
        raise RuntimeError("The pixels could not be read.")
    data = np.zeros((raster.RasterCount, size, size), dtype=part.dtype)
    data[:, row : row + rows, column : column + columns] = part
    return data
