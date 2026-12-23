# GeoDaCat

[![Checks](https://github.com/joaofgoncalves/GeoDaCat/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/joaofgoncalves/GeoDaCat/actions/workflows/check.yml)

A local catalogue for geospatial data on Windows. GeoDaCat scans the folders you choose, records what each dataset is and where on Earth it lies, and lets you find it again by text or on a map. It never changes your data, and your data never leaves your network. Only background maps and the web services that you add come from the internet, and one click replaces the background with a simple built-in map.

![The main window: sources and filters, map, list and details](docs/images/overview-light.png)

**Status:** version 1.0. The [roadmap](docs/plan/ROADMAP.md) shows what was done and what comes next, the [user guide](docs/guide.md) how to use it.

## What it does

**Finds and describes**

- Scans folders on this computer, on external drives and on network shares, and the tables of PostGIS databases, on request or on a schedule. Moved and renamed files keep their entry.
- Lists the layers of web services beside your own data: WMS, WMTS, WFS, OGC API, STAC, ArcGIS servers and map tiles. A directory of more than a thousand services, from Copernicus to national agencies, saves looking for addresses. Layers lie on the map with order, opacity, date and legend.
- Reads rasters, vector data, point clouds, 3D models, drawings, building models and GIS projects ([formats](docs/guide.md#formats)).
- Shows a Sentinel or Landsat product as one entry, with date, cloud cover, tile and orbit.

**Searches**

- By words, by place, by an area drawn on the map or taken from a file, by date to the day with a calendar, and with filters that show how many datasets each choice would leave.
- Tags, projects, your own titles and descriptions, and saved searches keep a collection in order. Every step can be undone.
- An overview shows what the collection is made of, and where space or speed is lost.

**Looks inside**

- Opens images on the map in full detail: band combinations, indices such as NDVI, histogram, values at a click, and two dates side by side.
- Shows vector layers on the map, coloured by a field, with attributes at a click. Measures lengths and areas.
- Opens attribute tables: sort, search, sum up a column, see a row on the map.

**Makes maps**

- Turns chosen datasets into a finished page: fitted at a round scale, in a coordinate system that suits the place, with title, scale bar, scale and north arrow. Layers, colours, page size and positions can be changed, and every change can be undone.
- Colours parcels by use or value, labels features where there is room, and builds a legend from the layer styles. Rasters can show height, relief, differences, land cover or band combinations.
- Compares up to four linked maps on one page. Adds locator and detail maps, coordinate grids, source credits and logos, with sizes for journal figures and slides.
- Adds an offline outline, streets, satellite imagery, relief or a layer of a web service with automatic credits. Checks the page for print and exports PDF, SVG, PNG, JPEG or projected TIFF.
- Imports simple QGIS styles, remembers a dataset's style, saves page templates, adds geographic notes and exports a PDF or ZIP with one page per area.

**Hands on**

- Cuts and converts data into a new file. Saves maps as images with title, scale bar and north arrow.
- Gives layers to QGIS, and lists to Excel, GIS and Earth observation tools. Other programs can search the catalogue over a STAC API.
- Opens to other computers on your network, in the browser, if you switch that on.

![Two dates of one place in short-wave infrared. The burnt area shows in red](docs/images/compare-dark.png)

![A map for a report: layers on the left, the page in the middle, settings on the right](docs/images/map-light.png)

The pictures show invented data.

## Install

There is no release to download yet. Installers will appear under [Releases](https://github.com/joaofgoncalves/GeoDaCat/releases). Until then, you can build one yourself.

## Build it yourself

You need Windows 10 or 11 (64-bit), [pixi](https://pixi.sh) and, for the installer, [Inno Setup 6](https://jrsoftware.org/isinfo.php). pixi fetches everything else.

```powershell
winget install prefix-dev.pixi JRSoftware.InnoSetup
git clone https://github.com/joaofgoncalves/GeoDaCat.git
cd GeoDaCat
pixi run package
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

Faults and wishes are welcome as [issues](https://github.com/joaofgoncalves/GeoDaCat/issues). Please do not attach data or paths that others should not see. To change the code, read [AGENTS.md](AGENTS.md) first: it holds the rules for people and coding agents alike. What GeoDaCat must do is in the [specification](docs/SPEC.md), and the reasons for the main choices are in [docs/adr](docs/adr).

## AI declaration

AI coding agents (Claude Code and Codex) wrote GeoDaCat. A person set the requirements, made the decisions and tried versions by hand; no person has reviewed the code line by line. The full statement is in [aidecl.json](aidecl.json), in the [AI Declaration Format](https://aidecl.org/).

## Licence

The source code is under [Apache-2.0](LICENSE). The Windows installer as a whole is under [GPL-3.0](packaging/GPL-3.0.txt), because it contains a library under the GPL ([why](docs/adr/0007-gpl-code-inside-gdal.md)). Place names come from [GeoNames](https://www.geonames.org) (CC BY 4.0).
