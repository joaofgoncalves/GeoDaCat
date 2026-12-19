# 7. GPL code inside the bundled GDAL

**Status:** proposed, 2026-12-19. The maintainer must decide before the first public installer.

conda-forge's `gdal.dll` needs `spatialite.dll`, which contains `librttopo` (GPL-2.0-or-later) compiled in. Deleting the separate `librttopo.dll` does not remove that code. Our source is not affected; an installer that contains this GDAL is.

**Options**

1. Keep the source under Apache-2.0 and state that the Windows installer as a whole is distributed under GPL-3.0 terms, with links to the source of every bundled library. Apache-2.0 code may be combined this way. No extra work; companies that redistribute the installer must follow the GPL.
2. Build our own GDAL without SpatiaLite. The installer stays free of GPL code; we maintain a GDAL build for every update.
3. Use the GDAL inside the PyPI wheels of rasterio and pyogrio. Less work than option 2, but several promised formats are missing and two GDAL copies are shipped.

**Until decided:** `scripts/third_party.py` stops the build on any GPL-only package except `librttopo`. `lzo` is also GPL, but no bundled file uses it, so packaging leaves it out.
