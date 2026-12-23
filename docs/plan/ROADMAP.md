# Roadmap

Task cards for the active milestone are in this folder (`M0.md`, `M1.md`, …).

Each milestone ends with a working installer. ✓ marks those that are done.

| | Content | Done when |
|---|---|---|
| **M0 Skeleton** ✓ | Repo, AGENTS.md, SPEC, ADRs, `pixi`, CI, minimal server and page, `GeoDaCat.exe`, installer, uninstall | Installs without admin rights on a clean Windows machine, into a path with spaces and accents; opens a window; reads a test GeoTIFF; uninstalls cleanly |
| **M1 Catalogue core** ✓ | Schema and migrations, file listing and grouping, worker pool, vector and raster extractors, job queue, command line | Fixture folder is catalogued correctly; corrupt and hanging files are contained; the before/after comparison finds no change |
| **M2 Interface** ✓ | Panels, source management with progress, table and gallery, details, metadata, previews, open folder | A new user adds a folder and opens a dataset's location without help |
| **M3 Search** ✓ | Map, footprints, drawing tools, text, filters, ranking | Combined text and map search meets the speed target on 100,000 synthetic datasets |
| **M4 Staying fresh → v0.1** ✓ | Incremental scan, schedules, states, move detection, offline handling, automatic backup before upgrades | Add, edit, move, delete and unplug all give the right state. **First release for testers** |
| **M5 Network → v0.2** (built; the test with a second computer is open) | Network switch with firewall rule (private networks only), network paths, client installer, "changes only from this computer" | A second PC searches and opens a NAS folder in Explorer |
| **M6 Organise → v0.3** ✓ | Projects, tags, editable metadata, smart collections, repair, backup and restore | 1,000 moved files are repaired in one action and undone; restore gives back the same catalogue |
| **M7 3D → v0.4** ✓ | Point clouds, meshes, 3D Tiles, manual placement | Each format has metadata and preview; unplaced items can be placed |
| **M8 Projects, databases, CAD → v0.5** ✓ | QGZ, APRX, PostGIS (passwords in Windows Credential Manager), DXF, DWG, IFC, ECW/MrSID through QGIS | A project lists its datasets and flags missing ones |
| **M9 → v0.9** ✓ | Speed and accessibility pass, lists as GeoPackage/CSV/GeoJSON/STAC, update notice, signing, user guide | All targets met. **1.0 follows when** outside testers have no blocking issues and the installer is signed |
| **M10 → v0.10** ✓ | Satellite scenes: one entry per product, found by date, mission, clouds and tile ([assessment](../assessment.md)) | A folder of Sentinel and Landsat products shows one entry each, sorted by clouds |
| **M11 → v0.11** ✓ | Looking inside images: bands, full detail on the map, values, histogram, comparison | A burnt area is found by choosing bands and comparing two dates |
| **M12 → v0.12** ✓ | Handing on data: clip, convert, QGIS, STAC API, search areas from files | Data of a study area arrives in QGIS without searching for a file |
| **M13 → v0.13** ✓ | Overview of the collection, dark interface, design | The overview shows where space is lost; both looks pass the accessibility check |
| **M14 → v0.14** ✓ | Vector layers on the map, measuring | A parcel is clicked and tells its attributes |
| **M15 First map → v0.15** ✓ | [Map composer](../agents/map-composer.md): drawing engine, document, window; order, scale, pages, title, scale bar, north arrow; PNG and PDF | Someone new makes an A4 map of three datasets without help; 10 km measure right on the PDF |
| **M16 Styles and legend → v0.16** ✓ | Colour ramps, raster and vector styles, labels, suggestions, legend | Elevation, land cover, NDVI and differences look right without any setting |
| **M17 The page → v0.17** ✓ | Templates, positions, text, logo, sources, grid, insets, two to four maps, journal sizes | A before/after figure 175 mm wide; A4 to A3 needs no repair |
| **M18 Basemaps and export → v0.18** ✓ | Streets, satellite, relief; TIFF, JPEG, SVG, clipboard; check before export; up to A0 | A4 at 600 dpi and A0 at 300 dpi within the memory target; credits always present |
| **M19 Extras → v0.19** ✓ | QGIS styles, map series, notes on the map, own templates | One PDF with a page per area |
| **M20 Polish → v0.20** ✓ | Speed, accessibility, guide, trial with people new to GIS | Targets met, no blocking findings |
| **M21 Before 1.0 → v0.21** ✓ | Point cloud previews without gaps and in several looks; themes with reasons and own words | A cloud stored in blocks is shown whole; a network of weather stations is not transport |
| **M22 → v1.0** ✓ | Maps in projects; review of the whole program | Nothing that a review finds stands in the way |
| **[M23](M23.md) → v1.0.1** ✓ | Web services as sources; backgrounds to choose from; insets and zoom that follow the hand | A WMS is added with one address, lies on the map and in a printed one; an inset is moved without waiting |
| **[M24](M24.md) → v1.0.4** ✓ | A window of its own; calmer details; one Add button; settings in one place; icon; first start | One bar at the top, our icon in the taskbar, and somebody new finds a way to begin without help |
| **[M25](M25.md) → v1.0.5** ✓ | Tags in bulk, themes in the settings, problems that can be dismissed, models without a place out of the way, faster 3D, a setting for indexing, browsing the network | A folder full of models for printing does not get in the way, and a NAS is added without typing a path |
| **[M26](M26.md) → v1.0.6** ✓ | Search by day with a calendar, a directory of web services with DGT and Copernicus complete, ArcGIS servers | Somebody who knows no address has land cover, aerial photos and boundaries of Portugal on the map in two minutes |
| **[M27](M27.md) → v1.1.0** ✓ | GeoDaCat for Linux: deb, rpm and AppImage for Intel/AMD and ARM, tried on twelve systems | Somebody with Ubuntu installs one file and finds their data as on Windows |
| **[M28](M28.md) → v1.1.1** ✓ | Settings show where the catalogue lies, how large it is and whether it is sound, and move it to another folder without risk | Somebody with a full system drive moves the catalogue to another one, and nothing is missing |

**After 1.0:** crawler agents, macOS, named accounts.

**Targets to confirm by measurement in M1–M3:** first page of search results under 300 ms for 95% of searches; unchanged rescan of 100,000 local files under 60 s; under 300 MB of memory when idle; installer under 250 MB.

**Main risks, tested first in M0:** whether the packed environment runs from any folder; installer size; antivirus reaction to an unsigned installer. Windows will probably show a SmartScreen warning until releases are signed. [SignPath Foundation](https://signpath.org/terms) signs open-source projects for free; apply after v0.1.

## Verification

- **Each change:** `pixi run check`. Extractors are compared with expected results for generated fixtures, including non-Latin names, paths over 260 characters, missing CRS, antimeridian, empty and corrupt files.
- **Always:** the before/after comparison of crawled folders.
- **Interface:** the agent runs each milestone's main task in a browser; Playwright repeats it in CI.
- **Scale:** generated catalogue of 100,000 datasets, timed against the targets.
- **Installer:** CI installs, starts, scans, upgrades and uninstalls on a fresh Windows runner. Also check by hand on a second PC before each release.
- **Real data:** before v0.1, a read-only scan of a real folder chosen by the maintainer.
