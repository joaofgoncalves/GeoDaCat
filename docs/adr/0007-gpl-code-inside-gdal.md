# 7. The source is Apache-2.0, the installer is GPL-3.0

**Status:** accepted by the maintainer, 2026-12-19

conda-forge's `gdal.dll` needs `spatialite.dll`, which contains `librttopo` (GPL-2.0-or-later) compiled in. Deleting the separate `librttopo.dll` does not remove that code. Our source is not affected; an installer that contains this GDAL is.

**Decision:** our source code stays under Apache-2.0. The Windows installer as a whole is distributed under GPL-3.0. Apache-2.0 code may be combined this way.

**What follows from it**

- The setup program shows `packaging/INSTALLER-LICENCE.txt` and the text of the GPL. Both are installed, with `LICENSE` and all texts of other authors in `licenses\`.
- Whoever gets the installer must be able to get the source of every part. `scripts/third_party.py` writes their addresses to `licenses\SOURCES.txt`.
- The same script stops the build on any part that may not be combined with GPL-3.0, such as GPL-2.0-only, AGPL or MPL-1.1. Microsoft's runtime files are system libraries in the sense of the GPL.
- `libspatialite` and `freexl` are labelled MPL-1.1 by conda-forge. Their source files offer MPL-1.1, GPL-2.0-or-later or LGPL-2.1-or-later, so we use the GPL.
- `lzo` is GPL too, but no bundled file uses it, so packaging leaves it out.
- New dependencies of our own source must still be compatible with Apache-2.0, so that the source can be used without the GPL.

**Not chosen:** our own GDAL build without SpatiaLite (a build to maintain with every update), and the GDAL inside the PyPI wheels (several promised formats are missing, and two copies would be shipped).
