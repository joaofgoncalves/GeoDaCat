# 3. Python with GDAL from conda-forge, managed by pixi

**Status:** accepted, 2026-12-19

The server and crawler are Python. GDAL, PROJ, GEOS and later PDAL come from conda-forge and are pinned in `pixi.lock`.

**Why:** widest choice of format libraries, with all drivers sharing one GDAL. PyPI wheels leave out many drivers and bundle separate GDAL copies.

**Consequence:** ECW and MrSID are not included because their libraries are proprietary. They will be read through an installed QGIS.
