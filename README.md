<p align="center">
  <img src="docs/images/banner.png" width="860" alt="GeoDaCat: Geospatial Data Catalogue. Know what spatial data you have, and where on Earth it lies.">
</p>

<p align="center">
  <a href="https://github.com/joaofgoncalves/GeoDaCat/actions/workflows/check.yml"><img src="https://github.com/joaofgoncalves/GeoDaCat/actions/workflows/check.yml/badge.svg?branch=main" alt="Checks"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0b666e" alt="For Windows 10 and 11">
  <img src="https://img.shields.io/badge/Linux-Intel%2FAMD%20%7C%20ARM-0b666e" alt="For Linux on Intel, AMD and ARM">
  <a href="LICENSE"><img src="https://img.shields.io/badge/source-Apache--2.0-0b666e" alt="Source code under Apache-2.0"></a>
  <a href="aidecl.json"><img src="https://img.shields.io/badge/written%20by-AI%20agents-0b666e" alt="Written by AI agents"></a>
</p>

<p align="center">
  <a href="#who-it-is-for">Who it is for</a> ·
  <a href="#what-you-can-do">What you can do</a> ·
  <a href="#what-it-reads">Formats</a> ·
  <a href="#get-it">Get it</a> ·
  <a href="docs/guide.md">User guide</a> ·
  <a href="#contribute">Contribute</a>
</p>

**GeoDaCat, the Geospatial Data Catalogue, keeps track of the maps, satellite images and other spatial data on your computer.** Such data pile up over the years: on several drives, in folders named `final_v2`, in formats that only a few programs open. GeoDaCat looks through the folders you choose, writes down what each dataset is, where on Earth it lies and when it is from, and lets you find it again by words, by date or on a map.

It is free, runs on your own computer with Windows or Linux, and needs no account. It only reads your data and never changes them.

![The main window: sources and filters on the left, the map and the list in the middle, details on the right](docs/images/overview-light.png)

## Who it is for

| You are | GeoDaCat helps you to |
|---|---|
| **A researcher or student** | find the scenes, layers and models of past projects, compare dates, and make the map for a paper or report |
| **In a small office, a municipality or a park** | know what lies on the shared drives, and let colleagues search it in their browser |
| **Working with satellite images or drones** | see hundreds of scenes, orthophotos and point clouds on one map, with date, cloud cover and preview |
| **New to spatial data** | look at files without learning a GIS first, and make a proper map from them |
| **A GIS expert or programmer** | hand layers to QGIS, and ask the catalogue from your own scripts over a STAC API |

It does not replace a GIS: it finds, shows, cuts and maps data, but does not edit or analyse them.

## What you can do

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/images/dates-light.png" alt="A calendar below the search filters. Days that have data carry a dot"><br>
<b>Search by words, place and day.</b> Draw an area, pick a date in the calendar, or filter by theme, format or cloud cover. Each filter shows how many datasets it would leave.
</td>
<td width="50%" valign="top">
<img src="docs/images/services-light.png" alt="The directory of web services, with three land use maps chosen"><br>
<b>Add web services beside your files.</b> A directory of more than a thousand, from Copernicus to national agencies, saves looking for addresses. Tick several and add them together.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/images/compare-dark.png" alt="Two dates of one place in short-wave infrared. The burnt area shows in red"><br>
<b>Look closer and compare.</b> Open images in full detail, choose bands or an index such as NDVI, and put two dates side by side. Here a burnt area shows in red.
</td>
<td width="50%" valign="top">
<img src="docs/images/map-light.png" alt="The map page: layers on the left, the page in the middle, settings on the right"><br>
<b>Make a finished map.</b> Choose the data, and GeoDaCat sets up a page with title, legend, scale bar and north arrow. Export it as PDF, SVG, PNG, JPEG or TIFF.
</td>
</tr>
</table>

<sub>The pictures show invented data.</sub>

**Find and describe**

- Scans folders on this computer, on external drives and on network shares, and the tables of PostGIS databases, when you ask or on a schedule.
- Files that were moved or renamed keep their entry, with its tags and notes. A drive that is unplugged is "offline", and its entries stay.
- Shows a Sentinel or Landsat product as one entry instead of dozens of files.
- Says which files are damaged or lack a coordinate system, and what helps.

**Keep in order**

- Tags, projects, themes, your own titles and descriptions, and saved searches. A new scan never overwrites what you wrote, and every step can be undone.
- An overview shows what the collection is made of, and where space or speed is lost.
- The settings say where the catalogue lies and how large it is, check it for faults, and [move it safely](docs/guide.md#moving-the-catalogue) to another folder or drive.

**Look inside**

- Values at a click, histogram, attribute tables with search and sums, lengths and areas.
- Point clouds and 3D models with a preview, coloured by height or class.

**Make maps**

- Up to four linked maps on a page, locator and detail maps, coordinate grids, notes, logos, and one page for each area of a layer.
- Backgrounds with streets, satellite images or relief, with their credits printed. Sizes for journals and slides, simple QGIS styles, and a check before printing.

**Hand on**

- Cut and convert data into a new file, send layers to QGIS, and lists to Excel, GIS and Earth observation tools.
- Let other computers on your network search in their browser, if you switch that on.

The [user guide](docs/guide.md) explains all of this. In the program, <kbd>F1</kbd> opens it.

## What it reads

| Kind | Formats |
|---|---|
| **Images and grids** | GeoTIFF, JPEG 2000, NetCDF, HDF, GRIB, Erdas Imagine, ASCII and Esri grids, SRTM, DTED, and photos with a position |
| **Satellite products** | Sentinel-1, -2, -3 and -5P, Landsat and HLS, as folders or as downloaded archives |
| **Vector data** | GeoPackage, shapefile, file geodatabase, GeoJSON, FlatGeobuf, GeoParquet, KML, GML, GPX, CSV, MapInfo, SpatiaLite |
| **Point clouds and 3D** | LAS, LAZ, COPC, E57, PLY, OBJ, STL, glTF, CityJSON, 3D Tiles |
| **Drawings and buildings** | DXF; DWG and IFC in part |
| **Projects** | QGIS and ArcGIS projects, with the data they use |
| **Databases and services** | PostGIS; WMS, WMTS, WFS, OGC API Features, STAC, ArcGIS servers, map tiles |

On Windows, ECW and MrSID are read when QGIS is installed. The guide has the [full list](docs/guide.md#formats) and says what is shown of each.

## What you can rely on

- **Your data stay as they are.** Folders are only read. Files are opened by separate processes that have no right to write: on Windows on local drives, on Linux anywhere.
- **Your data stay with you.** There is no cloud, no account and no tracking. The internet is asked only for background maps, for web services that you add, and for a newer version if you wish. Servers of background maps learn which area you look at; a simple map that is built in needs none of them.
- **One bad file never stops a scan.** It is marked, and the scan goes on.
- **It stays quick.** A search among 100,000 datasets takes about a quarter of a second.

```mermaid
flowchart LR
    A["Folders, drives,<br>network shares"] --> R
    B["PostGIS"] --> R
    C["Web services"] --> R
    R["Readers"] --> K[("Catalogue<br>on your computer")]
    K --> W["GeoDaCat window"]
    K --> N["Browsers on your network<br>(if you allow it)"]
    K --> Q["QGIS, scripts<br>(STAC API)"]
```

## Get it

Download the newest version from the [Releases](https://github.com/joaofgoncalves/GeoDaCat/releases/latest), which has these files:

| System | File |
|---|---|
| **Windows** 10 or 11 (64-bit) | A setup program. It needs no administrator rights |
| **Ubuntu, Debian** and relatives | `.deb` |
| **Fedora, Red Hat, openSUSE** and relatives | `.rpm` |
| **Other Linux systems** from about 2020 on | `.AppImage`, one file that runs without being installed |

For Linux there is each for Intel/AMD and for ARM. The guide says [how to install them](docs/guide.md#geodacat-on-linux). The files are not signed yet, so Windows may warn about an unknown publisher.

You can also build it yourself:

<details>
<summary><b>Build it on Windows</b></summary>

In PowerShell:

```powershell
winget install Git.Git
winget install prefix-dev.pixi
winget install JRSoftware.InnoSetup
```

Then in a new PowerShell window, which knows these programs:

```powershell
git clone https://github.com/joaofgoncalves/GeoDaCat.git
cd GeoDaCat
pixi run package
```

[pixi](https://pixi.sh) fetches everything else. The installer is then in `dist\`.

</details>

<details>
<summary><b>Build it on Linux</b></summary>

You need git and [pixi](https://pixi.sh), which fetches everything else:

```sh
git clone https://github.com/joaofgoncalves/GeoDaCat.git
cd GeoDaCat
pixi run package
```

The packages are then in `dist/`.

</details>

Without data of your own, start with the example that the first page offers.

<details>
<summary><b>Commands for developers</b></summary>

| Command | Result |
|---|---|
| `pixi run dev` | Runs GeoDaCat at http://127.0.0.1:8747 |
| `pixi run python scripts/demo_data.py FOLDER` | Makes a small folder of invented data to try it with |
| `pixi run python -m geodacat scan FOLDER --data-dir .dev-data` | Catalogues a folder without changing it |
| `pixi run python -m geodacat list --data-dir .dev-data` | Shows what was found |
| `pixi run check` | Runs all quick checks |
| `pixi run check-full` | Adds the tests in a browser |
| `pixi run package` | Builds the installer, or on Linux the packages |
| `pixi run package-test` | Tries what was built |

The server is written in Python (FastAPI, GDAL, SQLite), the interface in TypeScript (React, MapLibre), and the window and launcher in Go.

</details>

## Read more

| Document | For |
|---|---|
| [User guide](docs/guide.md) | Everything the program does, step by step |
| [Specification](docs/SPEC.md) | What it must do, and how the parts fit together |
| [Roadmap](docs/plan/ROADMAP.md) | What was done, and ideas for later |
| [Decisions](docs/adr) | Why it is built this way |
| [Security](SECURITY.md) | What it protects, and how to report a weakness |

## Contribute

Faults and wishes are welcome as [issues](https://github.com/joaofgoncalves/GeoDaCat/issues). Please attach no data or paths that others should not see. A web service that is missing in the directory is a good first contribution: it is one entry in a [text file](server/geodacat/online/directory).

To change the code, read [AGENTS.md](AGENTS.md) first. It holds the rules for people and coding agents alike.

## Made with AI

AI coding agents (Claude Code and Codex) wrote GeoDaCat. A person set the requirements, made the decisions and tried versions by hand; no person has reviewed the code line by line. The full statement is in [aidecl.json](aidecl.json), in the [AI Declaration Format](https://aidecl.org/).

## Licence

The source code is under [Apache-2.0](LICENSE). The Windows installer and the Linux packages as a whole are under [GPL-3.0](packaging/GPL-3.0.txt), because they contain a library under the GPL ([why](docs/adr/0007-gpl-code-inside-gdal.md)). Place names come from [GeoNames](https://www.geonames.org) (CC BY 4.0). Background maps and web services have terms of their own, which the program shows.
