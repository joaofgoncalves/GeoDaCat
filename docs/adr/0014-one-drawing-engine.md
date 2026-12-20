# 14. One drawing engine for screen and export: Cairo, on the server

**Status:** proposed, 2026-12-20. The drawing test (M15-01) decides.

The pages of the map composer are drawn by Cairo (`pycairo`) in a process of the server. The same functions make the picture on the screen, PNG, PDF and SVG. The browser only arranges what it gets.

**Why not in the browser with MapLibre,** which draws the search map:

- It knows only Web Mercator and the globe. In Portugal a Mercator map is 30 % too large, and shapes of larger areas are wrong. Papers need UTM, national systems and true scales.
- Its canvas ends at some thousand pixels, far below A0 and even below A3 at 600 dpi.
- Its PDF would be a picture: blurred lines, texts that cannot be searched, large files.
- A second drawing for export would never agree with the first in every detail.

**What it costs:** moving the map needs an answer of the server. The last picture moves along until the new one is there.

**Not chosen:** matplotlib (slow, large, made for charts), Skia (not on conda-forge for Windows), the PDF driver of GDAL (not in our build, no text layout), QGIS itself (over 1 GB, and it would have to be installed).
