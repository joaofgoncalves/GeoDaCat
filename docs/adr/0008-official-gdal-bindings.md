# 8. GDAL's official Python bindings instead of rasterio and pyogrio

**Status:** accepted, 2026-12-19

Extractors use `osgeo.gdal`, `ogr` and `osr`. `pyproj` and `shapely` stay for coordinates and shapes, also in the server process, which never loads GDAL.

**Why**

- Opening a GeoPackage, SpatiaLite or MBTiles file in WAL mode, which QGIS uses, creates `-wal` and `-shm` files beside the data. That breaks the first rule in `AGENTS.md`. The bindings give access to GDAL's virtual files, so `extract/reader.py` can open such a file through a view with a corrected header. GDAL's own `IMMUTABLE` option covers GeoPackage only and fails on long paths.
- One open call reads files that hold both rasters and vectors.
- One library less for each half of GDAL, and a smaller installer.

**Consequence:** the bindings keep C objects alive behind Python names. Extractors must return plain data only, and drop datasets before returning.
