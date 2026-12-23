# GeoDaCat specification

What the product is and must do. Decisions and their reasons are in [adr/](adr/), the order of work in [plan/ROADMAP.md](plan/ROADMAP.md). If code and this file disagree, raise it; do not silently change either.

GeoDaCat crawls folders the user chooses, records what each spatial dataset is and where on Earth it lies, and makes everything searchable by text and by map. It never changes the data. One computer with Windows or Linux (the host) keeps the catalogue; other computers on the local network use it through a browser.

Design scale: 100,000 datasets in one catalogue.

## Architecture

```
 HOST PC                                               OTHER PCs
 GeoDaCat.exe  tray, own window, starts the server     browser, or GeoDaCat Client
   └ server    FastAPI: API + web interface  ◄──HTTP── (opens window, reveals folders)
       ├ catalogue.sqlite   local disk, WAL
       ├ thumbs\            WebP files, can be regenerated
       └ crawler workers    separate processes ──reads──► D:\  E:\  \\NAS  \\PC2
```

On Linux the launcher is called `geodacat`, and shows the interface in the browser of the user ([ADR 23](adr/0023-linux.md)).

| Part | Choice | Reason |
|---|---|---|
| Server, crawler | Python 3.13, FastAPI | Best access to GDAL, PDAL, laspy, trimesh, ifcopenshell |
| Formats | GDAL 3.13 and drivers from conda-forge, through its own Python bindings | All needed drivers are there, for each system; PyPI wheels leave many out |
| Catalogue | SQLite: WAL, R\*Tree, FTS5 | One file, nothing to administer. Only the server writes |
| Interface | React, TypeScript, Vite, MapLibre GL, TanStack Table/Virtual, Radix, terra-draw | Same interface for host and network users |
| `GeoDaCat.exe` | Small Go program | Tray, launcher, window (WebView2, [ADR 20](adr/0020-a-window-of-our-own.md)) and `geodacat://` link handler in one file; also the whole client install |
| Packaging | `pixi` lockfile → packed environment → Inno Setup, per user, no admin rights | Avoids PyInstaller's [recurring antivirus false alarms](https://discuss.python.org/t/pyinstaller-false-positive/43171). Builds locally and in CI |

It does not run as a Windows service: services cannot see mapped drives or use the user's NAS sign-in. On Linux a service of the user is prepared but off, for servers without a screen.

On Linux `nfpm` makes a `.deb` and a `.rpm`, and an AppImage needs no rights. All parts but glibc (2.28 or newer) are inside.

### Rules the code must always keep

1. **Never write inside crawled folders.** GDAL can leave `.aux.xml` files and GeoPackage can leave `-wal`/`-shm` files, so open read-only, send GDAL side files to our own folder, and test with a before/after file comparison.
2. **One bad file never stops a scan.** Extraction runs in worker processes with a time limit; a crash marks that file "unreadable" and the scan goes on. Unreadable files are tried again after an update that reads more, or on request.
3. **An unreachable drive is "offline", not "deleted".** If a large share of a source vanishes at once, hold the change and ask.
4. **Cloud-only files** (OneDrive placeholders) are listed but not opened, because opening downloads them.
5. **What the scan found and what the user typed are stored apart.** A rescan never overwrites user edits.
6. **Listen on 127.0.0.1 by default.** Check `Host` and `Origin` on every request, so no website can drive the app.

### Catalogue model

`source` → `folder` → `asset` (what sits on disk: a shapefile with its sidecars, a `.gdb` folder, a `.gpkg`) → `dataset` (one layer, raster, cloud or mesh) → `footprint_part` (WGS84 shape, indexed; split at the antimeridian).

Alongside: `edit` (what users say about a dataset), `tag`, `collection` (a project) with `collection_item`, `saved_search`, `map` with `map_content`, `job`, `scan_run`, `change_batch` with `change_row`, `setting`. Assets and datasets have permanent IDs, so tags and project membership survive moves and repairs. Backups are files, not rows.

### Crawling and staying fresh

- **Three passes, each visible immediately:** list files → read metadata and footprint → make previews. Items on screen are processed first. Jobs resume after a restart.
- **Per source:** include/exclude patterns, depth, schedule (on request, at start, every N hours, daily, weekly), pause, live progress, error list, history of scans. Later: read speed limit. Schedules run while GeoDaCat runs; a missed scan runs at the next start.
- **Web services** (WMS, WMTS, WFS, OGC API Features, STAC, ArcGIS servers, map tiles) are sources beside folders and databases, and their layers are datasets ([ADR 19](adr/0019-web-services-are-sources.md)). One address is enough: GeoDaCat finds out what it is and lists the layers to choose from. A directory lists more than a thousand services by institution and theme, several of which can be added at once ([ADR 21](adr/0021-directory-of-services.md)). They have a section of their own in the sidebar, with groups, and lie on the map with order, opacity, date and legend.
- **Satellite products** are one entry, whether they are a `.SAFE` or `.SEN3` folder, a ZIP or TAR as downloaded, or band files side by side (Landsat, Sentinel-2, HLS). Their bands become one raster, and masks stay out of the list ([names and bands](../server/geodacat/scenes.py)).
- **Incremental:** every scan lists all files but reopens only those whose size, date or sidecars changed. Folder dates alone are not reliable enough to skip folders.
- **Moves:** files that were moved keep their entry without being opened, and renamed files keep it after reading, also from one source to another. The old place must be empty, so copies are never mistaken for moves ([ADR 11](adr/0011-moves-need-an-empty-old-place.md)).
- **Many files gone at once** (at least 20, and more than 40% of a source): nothing is marked as missing until the user confirms that they were deleted.
- **Drives that come back** are noticed within a minute, network shares within five, and are then scanned again.
- **Cloud drives** (Google Drive and similar) are recognised by the name of the drive. Their files are listed but not opened, unless the user wants that.
- **States:** waiting, current, unreadable, not spatial, cloud-only, missing. Offline belongs to the source.

### Footprints and previews

- **Footprint:** the extent first, refined in the background to the valid-data outline (raster), a hull (vector) or occupied cells (point cloud), then simplified. The interface says which kind it is.
- **No CRS or implausible coordinates:** flagged. The user can choose the CRS, with suggestions that would put the data near its neighbours, or draw its area on the map. Both stay in the catalogue, survive rescans and can be undone.
- **Previews on the map:** the preview of the selected dataset is laid on the map in its place.
- **Previews:** 512 px WebP from overviews or reduced reads, with a cap on bytes read from network drives. Elevation gets hillshade and colour, imagery a percentile stretch, vectors a style by geometry type. Clouds and models share one software renderer, so no graphics card is needed. What is flat and wide is shown from above and lies on the map; everything else is shown from the side. Their place comes from the file or from the files that photogrammetry programs write beside it.

### Looking inside

- **Images in full detail:** a raster opens on the map as tiles that are cut and projected as they are looked at. Bands, indices (NDVI, NDWI, NDMI, NBR), colour scales and contrast can be chosen; terrain is shaded, classes have a legend. Statistics and a histogram come from a reduced version. A click reads all bands at that place, after scale and offset, with the spectrum of satellite scenes. A second raster of the same place can be compared with a movable line. Nothing is stored, and the files are closed 20 seconds after the last look.
- **Vector layers on the map:** the shapes of the view are read from the file as the map moves, thinned to what can be seen (at most 4,000), coloured by a field if wanted, with the attributes of the shape that is clicked.
- **Measuring** of lengths and areas, true on the globe.
- **Coordinates** of the mouse in degrees or minutes; a right-click copies them.
- **Attribute table:** vector layers and tables inside databases open beside the results. Rows are read as they come into view; sorting, text search and a summary of each column work on the whole table. Choosing a row shows its shape on the map. The file is closed again 20 seconds after the last look, so that it can be renamed or deleted.
- **Image export:** one dataset or all results (at most 500, as a ZIP). PNG, JPEG, WebP or TIFF; the size of the longer side in pixels, centimetres or inches, up to 6,000 pixels; resolution, quality and transparent background. A title, a scale bar, a north arrow and the name of the coordinate system can be added around the map, never on it. Scale and true north are measured on the globe at the centre of the map; where the scale differs clearly elsewhere, the image says so. The dialog shows the result as it is put together.
- **Lists:** what the catalogue knows about the results or the selection, with footprints, as GeoPackage, CSV, GeoJSON or a STAC catalogue. Others on the network may save them too.
- Files that are only a table (XLSX, DBF, CSV without coordinates) are not catalogued yet.

### Search

- **Text:** names, path words, fields, metadata, tags. Accents are ignored and parts of words match. `"exact words"`, `-without`, `field:`, `folder:`, `name:` and `about:` narrow it down. Names are split into words and years (`Lisboa_DTM_2019` → lisboa, dtm, 2019).
- **Recognised properties:** theme and date, kept separate from user tags. A date is a day, a month, a year or a period, from the scene, the metadata, the name or the folder. Themes come from words in names, metadata, attributes and folders ([ADR 18](adr/0018-themes-from-evidence.md)). Each says how sure it is and why; doubtful ones are marked in every list. Users add words of their own field, organisation or language, and those win.
- **Previews of point clouds** show every part of the file, however its points are sorted, and close only gaps that come from reading a part. Real gaps such as water stay. Looks: colours, heights, classes, intensity and another side, each when the data has it.
- **Acquisition:** date and time, mission, sensor, processing level, cloud cover, tile and orbit, from the metadata of the product or else from its official name. Other names give a date when they hold exactly one.
- **Worth a look:** large rasters without overviews or compression, empty layers, and files that exist twice.
- **Map:** current view, rectangle, polygon, point with a distance, or "overlaps this dataset". Relations: intersects, within, contains. Place names are found without internet.
- **Ranking:** spatial results sort by how closely the footprint fits the search area. Otherwise world-wide datasets would top every search.
- **Filters with counts:** type, tag, theme, date (days, months, years, of the data or of the last change to the file; with a calendar), mission, cloud cover, processing level, tile, format, shapes, CRS, pixel size, place on the map, state, worth a look, source, project. The address of the page holds the search. Any search can be saved under a name; it then always shows what matches at that moment, with its count.
- **Pictures without a position** (plots, scans, photos saved as TIFF and the like) are recognised, hidden at first, and shown with one click.
- **Many results:** the map draws footprints that are large enough to see and shows counts for the others.

### Organising, repair, backup

- **Several at once:** click, Ctrl, Shift, tick boxes or Ctrl+A select datasets. "All results" is kept as a search, so it works with any number.
- **Projects:** a free tree separate from folders. A dataset can be in several projects; nothing moves on disk. Datasets and projects can be dragged. "Make projects from folders" gives a starting point. A project shows the data of the projects inside it too.
- **Tags:** free words, whatever their capitals. A tag that gets the name of another one is joined with it.
- **Own description:** title, description, theme, date, source, conditions of use and a link. They take the place of what was scanned or recognised, in lists, filters and searches, and are never written into a file. The details show which values are the user's.
- **Undo:** every change of these can be undone, right after it and from the list of recent changes, as long as no later step built on it ([ADR 13](adr/0013-own-data-and-undo.md)).
- **Repair:** a source that lies in another place now (drive letter, NAS, folder name) is compared with that place first. Missing files are looked for in the whole catalogue or in a folder. Each trial sorts its matches into certain, likely and possible, changes nothing, and opens no file. The user decides by group or by file. A single file can be chosen by hand. Repairs can be undone. Removing missing entries is always a separate, deliberate action.
- **Backup:** on demand, by schedule (every day at first) and before every upgrade. Copies are checked after writing, also on a NAS. Those made by the schedule are limited in number, and none is made when nothing has changed. Restoring first makes a copy of the present catalogue. The settings for network access and backups belong to the computer and stay as they are.
- **Erasing everything:** on the host only, after the user has seen what goes, chosen what happens to the backups and typed a word. A backup is made first unless the user says otherwise, and nothing is erased when it fails. An empty catalogue takes the place of the old one in one step. Previews, passwords and what else belongs to it follow, at the next start if need be. Data files and the settings of the computer stay.

### Updates

- Off until switched on. Then GeoDaCat asks GitHub once a day for the newest version and shows it in the status bar. The question says nothing about the user or the catalogue. Nothing is downloaded by itself.
- An open window that belongs to an older version offers to load the new one.

### Handing on data

- **Copies:** datasets or whole results (at most 200) as new files: cut to the search area, to the view of the map or not at all; as cloud-optimised GeoTIFF, GeoPackage, GeoJSON, Shapefile, FlatGeobuf or CSV; in any EPSG system and pixel size; or the files as they are. Without another system or size, the pixels stay exactly the same. The copy is written into GeoDaCat's own temporary folder by a reader process, offered as a download, and deleted after an hour. Only on the host.
- **QGIS:** a layer definition file (`.qlr`) opens datasets from where they lie.
- **STAC API** at `/stac`, read-only: a collection per source, an item per dataset with a place, search by area, date, source and id ([STAC API 1.0](https://github.com/radiantearth/stac-api-spec)).
- **Search area from a file:** one outline around all shapes of a GeoJSON, KML, GPX, GeoPackage, FlatGeobuf, GML or zipped shapefile. The file is read by a protected process and deleted at once.

### Map composer

Built in M15 to M20 ([roadmap](plan/ROADMAP.md), [design](agents/map-composer.md)).

- **Purpose:** a finished map from datasets of the catalogue, by people who may not know GIS programs. Figures for papers and reports come first.
- **Layers:** rasters, vector layers, database tables, DXF and footprints of datasets, drawn in the order of a list that can be rearranged, each with its own transparency. Formats that can only be described (DWG, IFC) or that are not flat (point clouds, models) take part with their footprint.
- **Styles:** GeoDaCat chooses a fitting one by the kind of data. Rasters: stretched, in steps, by classes, as a combination of bands, as an index or as relief, with ramps made for sequential, diverging, cyclic or categorical data. Vectors: one symbol, categories or steps, with lines, fills, patterns, point shapes and labels.
- **Page:** A5 to A0, Letter, Tabloid, 16:9, square, common widths of journal figures or an own size. Title, text, legend, scale bar, scale, north arrow, sources, logo and coordinate grid are placed freely, snap to each other, and keep their corner when the size changes. Up to four maps, and insets at given positions.
- **Map:** any coordinate system; a scale that can be chosen, typed or changed evenly, true at the centre; zoom and fit to a layer. Moving and zooming follow the hand at once, the sharp picture comes after. The area of an enlarged inset can be moved and resized on the main map.
- **Basemaps:** streets, light grey, dark, satellite, relief, and an outline without internet, from services that allow printing ([ADR 16](adr/0016-basemaps-for-print.md)). Picture layers of web services can be backgrounds too.
- **Export:** PDF and SVG with sharp lines and text; PNG, TIFF and JPEG in a chosen resolution. Problems are listed before. Screen and file come from the same drawing code ([ADR 14](adr/0014-one-drawing-engine.md)).
- **Maps are saved** in the catalogue by themselves ([ADR 15](adr/0015-maps-are-documents.md)). Others on the network may make and export them, unless changes are limited to this computer; then they may look at saved maps and export them.

### Opening data

- **On the host:** "Open folder" shows the file selected in Explorer.
- **On other PCs:** they see the network path of each file. GeoDaCat finds it by itself for shares, mapped drives and shared folders; the user can correct it in the options of a source. With GeoDaCat Client installed the button opens Explorer; without it, "Copy path". On Linux, GeoDaCat itself opens such links, in the file manager.
- **Safety:** the link carries only the name of the computer and an id. The client asks the user before it trusts a computer, then asks that computer for the path, and opens only network paths on the private network ([ADR 12](adr/0012-use-from-other-computers.md)).

### Use from other computers

- Off until switched on, at the computer GeoDaCat runs on. The dialog shows the address for the browser, and warns about what would keep others out: the firewall, a network that Windows treats as public, folders that are not shared.
- No login. One switch, "Allow changes only from this computer", leaves others searching, looking and exporting.
- The client's setup program can be downloaded from the catalogue itself.

### Formats

| Level | What you get | Formats |
|---|---|---|
| Full | Metadata, footprint, preview | GeoPackage, Shapefile, File Geodatabase, GeoJSON, FlatGeobuf, GeoParquet, KML/KMZ, GML, GPX, CSV with coordinates, GeoTIFF/COG, JPEG 2000, NetCDF, HDF, GRIB, VRT, ASCII/Esri grids, Sentinel-1 GRD, Sentinel-2, Landsat and HLS products, MBTiles, PMTiles, LAS/LAZ/COPC, OBJ, PLY, STL, glTF, 3D Tiles, CityJSON, DXF, tables of a PostGIS database |
| Partial | Whatever can be read | Sentinel-1 SLC and Sentinel-3 products (description, place, quicklook), DWG (version and embedded picture), E57, IFC (contents, and the site location if present), QGZ/QGS and APRX/MAPX/LYRX (layers used, and whether each is catalogued), MXD (paths only) |
| Through QGIS | Full, if QGIS is installed | ECW and MrSID. QGIS for Windows ships both plugins; GeoDaCat calls its GDAL as a separate program |

Metadata sidecars (ISO 19115/19139, FGDC, Esri XML, QGIS `.qmd`) are read and shown in readable form, with the original available.

### Interface

Structure follows ArcGIS Pro's panels and GeoLibre's thin command bar: sources, projects and filters on the left, map above a results table (or gallery), details on the right, status bar below. Sources are listed by name or with full paths, sorted by name, size, last scan or age, and grouped by drive if wanted. The choice also applies to the folders in the results and is remembered.

- **Space:** every panel closes in its own direction. The two at the sides close to a strip of icons (Ctrl+B and Ctrl+I), which leads to each section; map and list close up and down to a bar. A button on the map and on the list gives it all the space, and a second click puts the others back. Dragging an edge closes a panel too. Sections, filters, the preview and the parts of the details fold, and compact rows show more of the list. A wide list shows more columns. All of this is remembered by the browser.
- **Dark look:** as an alternative, also for the map. Chosen by the user, or after the setting of the computer. Both looks are checked for contrast.
- **Overview:** number, room on disk, types, sources, years, themes, formats, missions, coordinate systems and pixel sizes of the results, and what is worth a look. Layers of one file count its size once.
- **Look:** white panels on cool light grey, hairline dividers, 13 px IBM Plex Sans bundled with the app, one accent colour for actions. Few sizes for text, controls and corners, all named at the top of `theme.css`.
- **Own window:** on Windows the program has a window of its own, in which name, search and window buttons share one bar. In a browser, also on other computers, the same page has its icon and leaves the window buttons to the browser.
- **Few buttons:** one large button for what is done most, icons with short names for the usual, a menu for the rest. One **Add** button for folders, databases, web services and the example. What one sets once is in **Settings**.
- **First start:** a page with three ways to begin: a folder, a web service, or an invented island that needs no data.
- **Data type colour:** each type has one fixed colour, used the same way in icons, footprints, filters and the table, always with an icon or label too.
- **Interaction:** hovering a row highlights its footprint and the reverse. `Ctrl+K` goes to the search box. Multi-select works everywhere, with keyboard support throughout.
- **Basemaps:** [OpenFreeMap](https://openfreemap.org/) by default (no key, commercial use allowed), satellite pictures, night lights and relief that are free for any use, picture layers of the user's web services, and a bundled low-detail world map for offline use. All are chosen from small pictures on the map.
- **Language:** English, with all text kept in one place for translation.
