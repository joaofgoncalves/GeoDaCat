"""Join the tiles before shading, then reproject the whole mosaic in a reader."""

import io
import math
from pathlib import Path

import numpy as np
from osgeo import gdal, osr
from PIL import Image

from geodacat.composer import prepare
from geodacat.composer.basemaps import fetch, relief
from geodacat.composer.basemaps.decode import content


def raster(folder: Path, order: prepare.Order, out: str, terrain: bool, side: int = 256) -> None:
    tiles = {tuple(map(int, f.stem.split("_"))): f for f in folder.glob("*.tile")}
    z, x0, y0 = map(min, zip(*tiles, strict=True))
    _, x1, y1 = map(max, zip(*tiles, strict=True))
    width, height = (x1 + 1 - x0) * side, (y1 + 1 - y0) * side
    if width * height > 256 * 256 * 256:
        raise ValueError("Too many tiles")
    pixel = 2 * fetch.EDGE / (side * (1 << z))
    source = gdal.GetDriverByName("MEM").Create("", width, height, 3, gdal.GDT_Byte)
    ref = osr.SpatialReference()
    ref.ImportFromEPSG(3857)
    source.SetSpatialRef(ref)
    source.SetGeoTransform(
        (x0 * side * pixel - fetch.EDGE, pixel, 0, fetch.EDGE - y0 * side * pixel, 0, -pixel)
    )
    for (_, x, y), file in tiles.items():
        with Image.open(io.BytesIO(content(file)), formats=["PNG", "JPEG", "WEBP"]) as image:
            if image.size != (side, side):
                raise ValueError("Unexpected tile size")
            values = np.asarray(image.convert("RGB"))
            for i in range(3):
                source.GetRasterBand(i + 1).WriteArray(
                    values[:, :, i], (x - x0) * side, (y - y0) * side
                )
    if terrain:
        shaded = relief.shade(
            source.ReadAsArray(), pixel * math.cos(math.radians(order.frame.centre[1]))
        )
        for i in range(3):
            source.GetRasterBand(i + 1).WriteArray(shaded)
    columns, rows = order.size()
    ratio = min(1, math.sqrt(8_000_000 / (columns * rows)), 8192 / max(columns, rows))
    made = gdal.Warp(
        "",
        source,
        format="MEM",
        dstSRS=order.frame.crs,
        outputBounds=order.frame.bounds,
        width=max(1, round(columns * ratio)),
        height=max(1, round(rows * ratio)),
        dstAlpha=True,
        resampleAlg="bilinear",
    )
    np.save(out, np.ascontiguousarray(made.ReadAsArray().transpose(1, 2, 0)))
