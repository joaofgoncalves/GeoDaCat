"""Proves that the bundled libraries work wherever the program is installed."""

import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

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


def read_sample_raster() -> dict[str, Any]:
    """Writes a small GeoTIFF in Portuguese national coordinates and reads it back."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin

    from geodacat.extract.raster import read_raster

    with tempfile.TemporaryDirectory(prefix="geodacat-") as folder:
        path = Path(folder) / "elevação.tif"
        with rasterio.open(
            path, "w", driver="GTiff", width=20, height=10, count=1, dtype="float32",
            crs="EPSG:3763", transform=from_origin(-87000, -100000, 50, 50),
        ) as out:  # fmt: skip
            out.write(np.arange(200, dtype="float32").reshape(1, 10, 20))
        return read_raster(path)


def run() -> dict[str, Any]:
    import pyogrio
    import rasterio
    import shapely

    with rasterio.Env() as env:
        raster = set(env.drivers())
    vector = set(pyogrio.list_drivers())
    features = sqlite_features()
    sample = read_sample_raster()
    west, south, east, north = sample["bounds_wgs84"] or (0, 0, 0, 0)
    missing = sorted({d for d in RASTER_DRIVERS if d not in raster}
                     | {d for d in VECTOR_DRIVERS if d not in vector})  # fmt: skip
    # The sample lies near Lisbon. Wrong coordinates mean that PROJ did not find its data files.
    sample_ok = -9.3 < west < east < -9.0 and 38.6 < south < north < 38.9
    return {
        "ok": not missing and all(features.values()) and sample_ok,
        "python": sys.version.split()[0],
        "gdal": rasterio.__gdal_version__,
        "geos": shapely.geos_version_string,
        "sqlite": sqlite3.sqlite_version,
        "sqlite_features": features,
        "raster_formats": len(raster),
        "vector_formats": len(vector),
        "missing_drivers": missing,
        "sample_raster_ok": sample_ok,
    }
