"""Proves that the bundled libraries work wherever the program is installed."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from geodacat.programs import QUIET

# GDAL driver names the product promises to read. Those outside this list are a bonus.
RASTER_DRIVERS = (
    "GTiff", "COG", "JP2OpenJPEG", "netCDF", "HDF5", "HDF4", "GRIB", "VRT", "AAIGrid", "AIG",
    "MBTiles", "GPKG", "HFA", "ENVI", "SRTMHGT",
)  # fmt: skip
VECTOR_DRIVERS = (
    "GPKG", "ESRI Shapefile", "OpenFileGDB", "GeoJSON", "FlatGeobuf", "Parquet", "LIBKML", "GML",
    "GPX", "CSV", "PMTiles", "DXF", "MapInfo File",
)  # fmt: skip


def sqlite_features() -> dict[str, bool]:
    statements = {
        "rtree": "CREATE VIRTUAL TABLE a USING rtree(id, x0, x1, y0, y1)",
        "fts5": "CREATE VIRTUAL TABLE b USING fts5(t, tokenize='unicode61 remove_diacritics 2')",
        "trigram": "CREATE VIRTUAL TABLE c USING fts5(t, tokenize='trigram remove_diacritics 1')",
    }
    found = {}
    with sqlite3.connect(":memory:") as db:
        for name, statement in statements.items():
            try:
                db.execute(statement)
                found[name] = True
            except sqlite3.OperationalError:
                found[name] = False
    return found


def read_sample_raster() -> bool:
    """Writes a small GeoTIFF near Lisbon in Portugal's national grid and locates it.

    A real reader process does the reading, so this also tests the start of such a process.
    """
    from osgeo import gdal, osr

    from geodacat.crawl.readers import ReaderProcess
    from geodacat.libraries import use_own_files

    use_own_files()
    with tempfile.TemporaryDirectory(prefix="geodacat-") as folder:
        path = Path(folder) / "elevação.tif"
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(3763)
        ds = gdal.GetDriverByName("GTiff").Create(str(path), 20, 10, 1, gdal.GDT_Float32)
        ds.SetSpatialRef(srs)
        ds.SetGeoTransform((-87000, 50, 0, -100000, 0, -50))
        ds = None
        reader = ReaderProcess()
        answer = reader.read(path, "GeoTIFF")
        reader.close()
    if answer.status != "read":
        raise RuntimeError(f"The test raster could not be read: {answer.problem}")
    shape = answer.datasets[0].shape()
    if shape is None or answer.datasets[0].crs_code != "EPSG:3763":
        return False
    west, south, east, north = shape.bounds
    # Wrong coordinates mean that PROJ did not find its data files.
    return bool(-9.3 < west < east < -9.0 and 38.6 < south < north < 38.9)


def draw_sample_page() -> bool:
    """A small page, to see that Cairo is there and finds the fonts (ADR 14)."""
    from geodacat.composer import draw

    def page(sheet: draw.Sheet) -> None:
        sheet.fill((10, 10, 10, 10), "#ff0000")
        sheet.text(10, 30, "Elevação", draw.Lettering())

    picture = next(draw.strips(page, 40, 40, 96))
    is_red = picture[57, 57].tolist() == [255, 0, 0, 255]
    return is_red and (b"SegoeUI" if sys.platform == "win32" else b"Selawik") in draw.pdf(
        page, 40, 40
    )


def run() -> dict[str, Any]:
    import shapely
    from osgeo import gdal

    from geodacat.extract.reader import set_up_gdal

    set_up_gdal()
    drivers = [gdal.GetDriver(i) for i in range(gdal.GetDriverCount())]
    raster = {d.ShortName for d in drivers if d.GetMetadataItem("DCAP_RASTER")}
    vector = {d.ShortName for d in drivers if d.GetMetadataItem("DCAP_VECTOR")}
    features = sqlite_features()
    missing = sorted((set(RASTER_DRIVERS) - raster) | (set(VECTOR_DRIVERS) - vector))
    sample_ok = read_sample_raster()
    page_ok = draw_sample_page()
    return {
        "ok": not missing and all(features.values()) and sample_ok and page_ok,
        "python": sys.version.split()[0],
        "gdal": gdal.__version__,
        "geos": shapely.geos_version_string,
        "sqlite": sqlite3.sqlite_version,
        "sqlite_features": features,
        "raster_formats": len(raster),
        "vector_formats": len(vector),
        "missing_drivers": missing,
        "sample_raster_ok": sample_ok,
        "sample_page_ok": page_ok,
    }


class SelfCheckError(Exception):
    """The check itself could not run. The message is fit to show to the user."""


def run_in_own_process(timeout: float = 60) -> dict[str, Any]:
    """For the server, which never loads the format libraries itself."""
    try:
        done = subprocess.run(
            [sys.executable, "-m", "geodacat", "selfcheck"],
            capture_output=True,
            timeout=timeout,
            env={**os.environ, "PYTHONUTF8": "1"},
            stdin=subprocess.DEVNULL,
            creationflags=QUIET,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise SelfCheckError(f"It took longer than {timeout:g} seconds.") from error
    output = done.stdout.decode("utf-8", errors="replace").strip()
    if not output:
        lines = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise SelfCheckError(lines[-1] if lines else f"It stopped ({done.returncode}).")
    result: dict[str, Any] = json.loads(output.splitlines()[-1])
    return result
