# 14. One drawing engine for screen and export: Cairo, on the server

**Status:** accepted, 2026-12-20, after the drawing test (M15-01)

The pages of the map composer are drawn by Cairo (`pycairo`) in a process of the server. The same functions make the picture on the screen, PNG, PDF and SVG (`composer/draw.py`). The browser only arranges what it gets.

**Why not in the browser with MapLibre,** which draws the search map:

- It knows only Web Mercator and the globe. In Portugal a Mercator map is 30 % too large, and shapes of larger areas are wrong. Papers need UTM, national systems and true scales.
- Its canvas ends at some thousand pixels, far below A0 and even below A3 at 600 dpi.
- Its PDF would be a picture: blurred lines, texts that cannot be searched, large files.
- A second drawing for export would never agree with the first in every detail.

**What it costs:** moving the map needs an answer of the server. The last picture moves along until the new one is there.

## What the test showed

| Question | Result |
|---|---|
| True lengths | 10 km are 100 mm at 1 : 100,000 in UTM, Web Mercator (41° and 60° north), Lambert and degrees: within 0.02 mm in the PDF, 0.2 mm in the PNG. In Web Mercator and Lambert, east–west and north–south differ by up to 1 %; their average is true |
| PDF | Texts, lines and the darkening relief stay sharp objects. Fonts are embedded, texts can be searched |
| Letters | Latin, Greek, Cyrillic and Chinese. A font that lacks letters is replaced by one that has them. Joined scripts such as Arabic and Hindi are not drawn correctly |
| Time, drawing only | A5 at 300 dpi 0.1 s, A0 at 300 dpi 1.6 s, 100,000 areas on A4 2.6 s and as a PDF 3.5 s |
| Memory, drawing only | A0 at 300 dpi 330 MB, in strips of 1,024 rows |
| Rights | Works in a process with low integrity (ADR 9) |
| Packaging | The installer grows by 0.3 MB. GLib and the fonts that conda-forge adds are left out, because GeoDaCat uses the fonts of Windows |
| Licence | Cairo and pycairo are LGPL-2.1, pixman and fontconfig MIT. The check passes |

**What the test did not show:** printed paper, other PDF readers than one, and large rasters from real files. Preparing the raster of the test page at 600 dpi took 1.2 GB, because it was done in one piece with large numbers. Card M15-03 has to do this in strips as well.

**Rules**

- Drawing runs in the server process. It opens only files that our readers prepared, never user data (ADR 9).
- Only `composer/draw.py` imports `cairo`. Everything else speaks in millimetres, points and `#rrggbb`.
- Fonts are those that every Windows has. Offer at most five: Segoe UI, Arial, Calibri, Times New Roman, Georgia.
- Tests look at single pixels and at the commands in a PDF, not at whole pictures, which change with every version of a library. Look at `scripts/demo_page.py` yourself after a change.

**Not chosen:** matplotlib (slow, large, made for charts), Skia (not on conda-forge), the PDF driver of GDAL (not in our build, no text layout), QGIS itself (over 1 GB, and it would have to be installed).
