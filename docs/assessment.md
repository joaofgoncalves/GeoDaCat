# What professional programs offer that GeoDaCat did not

Written in December 2026, after version 0.9, and completed while it was carried out. It compares GeoDaCat with programs that people in remote sensing and GIS use to find, look at and hand on data:

- **Earth observation archives:** [Copernicus Browser](https://documentation.dataspace.copernicus.eu/Applications/Browser.html), USGS EarthExplorer, Planet Explorer, STAC Browser
- **Remote sensing programs:** ESA SNAP, ENVI, ERDAS Imagine, Catalyst
- **GIS:** [ArcGIS Pro](https://pro.arcgis.com/en/pro-app/latest/help/data/imagery/mosaic-layer.htm) (catalogue, mosaic datasets), [QGIS](https://www.lutraconsulting.co.uk/blogs/stac-in-qgis) (browser, STAC)
- **Catalogues:** GeoNetwork, Voyager

Programs without a link are compared from general knowledge, not from a fresh look at their documentation.

## The gaps, by value

| Gap | Who has it | Why it matters | Decision |
|---|---|---|---|
| A satellite scene is one thing, not 60 files | all remote sensing programs | A Sentinel-2 folder filled the list with single bands and masks | **M10** |
| Date and time of acquisition, mission, sensor, processing level, cloud cover, tile | all archives, mosaic datasets | The first questions asked about a scene. GeoDaCat knew only a year | **M10** |
| Choosing bands: natural colour, infrared, indices | all | One fixed picture cannot show vegetation, water and burnt areas | **M11** |
| Looking at the raster itself, up to single pixels, on the map | all | The preview has 512 pixels, a scene 10,980 | **M11** |
| Values under the mouse, histogram, statistics | SNAP, ENVI, QGIS, Copernicus Browser | Tells data from damaged or empty data | **M11** |
| Comparing two datasets | Copernicus Browser, ENVI, ERDAS | Before and after a fire, old and new orthophoto | **M11** |
| Clip, convert and reproject on export | ArcGIS, QGIS, all archives | "Give me the part of my study area" is the usual next step | **M12** |
| Opening results in QGIS without searching for the files again | ArcGIS catalogue | A catalogue should hand over, not only point | **M12** |
| Other programs ask the catalogue (STAC API) | GeoNetwork, all archives | QGIS and Python can search it directly | **M12** |
| Search area from a file, coordinates or a grid tile | all archives | Study areas exist as files, scenes as tile names | **M12** |
| Vector layers as they are: shapes on the map, coloured by a field, attributes at a click; measuring | every GIS | A preview cannot answer "which parcel is this?" | **M14** |
| Overview of the whole collection, and what needs care | Voyager, ArcGIS Data Reviewer | Copies, missing pyramids and missing coordinate systems cost space and time | **M13** |
| Coordinates under the mouse, scale | every GIS | Expected by anybody who reads maps | **M11** |
| Dark interface | ENVI, SNAP, ERDAS, Planet | Images are judged better against a dark frame | **M13** |

## Looked at and left out

| Feature | Reason |
|---|---|
| Processing (indices as files, classification, mosaics) | Belongs in QGIS, SNAP or Python. GeoDaCat finds data and hands it over |
| Downloading new scenes from archives | Would end the promise that nothing leaves the network, and needs accounts |
| Time-lapse videos | Copernicus Browser does this well with complete archives |
| Editing metadata in the files | GeoDaCat never writes into scanned folders |
| Permissions and workflows as in GeoNetwork | Decided in ADR 5 |
