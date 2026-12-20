# GeoDaCat

A local catalogue for geospatial data on Windows. GeoDaCat scans the folders you choose, records what each dataset is and where on Earth it lies, and lets you find it again by text or on a map. It never changes your data, and your data never leaves your network. Only the background map comes from the internet, and one click replaces it with a simple built-in map.

**Status:** early development. version 0.1 was the first one meant for testers. The [roadmap](docs/plan/ROADMAP.md) shows what comes next.

**What works now**

- Use the catalogue from other computers on your network, in the browser, without login. Off until you switch it on.
- Scan folders on this computer, on external drives and on network shares, on request or on a schedule. Moved and renamed files keep their entry.
- Browse previews, metadata and footprints on a map.
- Search by words, by place or by an area drawn on the map, and narrow the results with filters.
- Open the attribute table of vector data: sort it, search in it, sum up a column, and see a row on the map.
- Export previews as PNG, JPEG, WebP or TIFF in the size, resolution and quality you need, with title, scale bar and north arrow.
- Organise: tags, projects, your own titles and descriptions, and saved searches that stay up to date. On one dataset or on thousands at once, and every step can be undone.
- Repair: when files or whole folders were moved, find them again and connect them with their entries. You see first what would change.
- Back up the catalogue by schedule or by hand, and go back to a backup from the interface.
- Point clouds (LAS, LAZ, COPC, E57) and 3D models (OBJ, PLY, STL, glTF, CityJSON, 3D Tiles) beside rasters and vector data, with previews and on the map.
- GIS projects (QGIS, ArcGIS Pro) with the data they use and what is missing, drawings (DXF, DWG) and building models (IFC), and the tables of a PostGIS database. ECW and MrSID are read if QGIS is installed.
- Say where data lies that does not say so itself: choose its coordinate system, with suggestions, or draw its area on the map.

GIS projects, databases and CAD drawings are still to come.

## Build it yourself

You need Windows 10 or 11 (64-bit), [pixi](https://pixi.sh) and, for the installer, [Inno Setup 6](https://jrsoftware.org/isinfo.php). pixi fetches everything else.

```powershell
winget install prefix-dev.pixi JRSoftware.InnoSetup
```

| Command | Result |
|---|---|
| `pixi run dev` | Runs GeoDaCat at http://127.0.0.1:8747 |
| `pixi run python -m geodacat scan FOLDER --data-dir .dev-data` | Catalogues a folder without changing it |
| `pixi run python -m geodacat list --data-dir .dev-data` | Shows what was found |
| `pixi run python scripts/demo_data.py FOLDER` | Makes a small folder of invented data to try it with |
| `pixi run check` | Runs all quick checks |
| `pixi run package` | Builds the installer in `dist\` |
| `pixi run package-test` | Installs, checks and uninstalls it |

## Contribute

Read [AGENTS.md](AGENTS.md) first. It holds the rules for people and coding agents alike. What GeoDaCat must do is in the [specification](docs/SPEC.md), and the reasons for the main choices are in [docs/adr](docs/adr).

## Licence

The source code is under [Apache-2.0](LICENSE). The Windows installer as a whole is under [GPL-3.0](packaging/GPL-3.0.txt), because it contains a library under the GPL ([why](docs/adr/0007-gpl-code-inside-gdal.md)). Place names come from [GeoNames](https://www.geonames.org) (CC BY 4.0).
