# 16. Basemaps for print are drawn here, from services that allow it

**Status:** accepted, 2026-12-20

| Basemap | Source | Terms, as read on 2026-12-20, those of pictures on 2026-12-22 | Credit |
|---|---|---|---|
| Streets, light grey, dark | [OpenFreeMap](https://openfreemap.org/tos/) vector tiles, drawn by the composer | Commercial use allowed. A download may hold at most 3,000 tiles and 50 MB, with at most 4 requests at a time and a User-Agent of its own | OpenFreeMap © OpenMapTiles, data from OpenStreetMap |
| Satellite | [Mapterhorn](https://mapterhorn.com/faq/) imagery: Sentinel-2, and Blue Marble for small scales and the sea. To zoom 13 (about 10 m) | Read on 2026-12-22: commercial use and keeping copies are allowed, no licence of its own, credit is wished | © Mapterhorn, contains modified Copernicus Sentinel data · NASA Earth Observatory |
| Satellite 2016 | [EOX Sentinel-2 cloudless](https://cloudless.eox.at) 2016, WMTS layer `s2cloudless_3857` | CC BY 4.0. The years from 2018 on are CC BY-NC-SA and need a paid licence for commercial use | EOxCloudless https://cloudless.eox.at by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016 & 2017) |
| Blue Marble; At night | [NASA GIBS](https://science.data.nasa.gov/about/license), to zoom 8 | Free (CC0), credit is wished | NASA Earth Observatory, NASA GIBS |
| Relief | [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) on AWS, shaded by the composer | Free, with credits | The [list of its sources](https://github.com/tilezen/joerd/blob/master/docs/attribution.md), shortened on the page and complete in the export notes |
| Outline, without internet | Natural Earth | Public domain | Natural Earth |

**Why vector tiles drawn by us:** they stay sharp in print, fit the projection of the map, and can be as quiet as a background should be. Ready-made picture tiles have none of this: their texts are made for screens and would be 1 mm high on paper.

**Not used:** the picture tiles of openstreetmap.org. Their [policy](https://operations.osmfoundation.org/policies/tiles/) forbids bulk downloading and offline use, and an A4 page at 300 dpi needs hundreds of tiles. The picture services of Google, Bing and Esri were left out as well; as far as known, they need a contract for this (not checked in detail).

**Rules**

- Only the server process fetches tiles. Reader processes have no internet (`reader.NETWORK_DRIVERS`), and that stays so.
- One module holds all addresses, limits and credits, so that a change of terms needs one change. Read the terms again before each release.
- At most 4 requests at a time and 3,000 tiles for an export. Beyond that, a coarser zoom is used.
- Tiles are kept in a cache of at most 500 MB in GeoDaCat's data folder, at least 7 days and as long as the service says.
- The User-Agent is `GeoDaCat/VERSION`. It never names a person or a computer. The public address of the project stays out of it, because it holds the name of a person's account (2026-12-23).
- The services learn which area is looked at, and nothing else. The composer asks the first time an online basemap is chosen. The browser remembers the answer, which can be withdrawn next to the background (since 0.20; before, every tab asked again).
- Credits are put on the page by themselves. They can be moved and made smaller, down to 5 points. Taking them away gives a warning in the check before export.

- The map of the catalogue offers the same backgrounds. It gets the addresses from `GET /api/basemaps`, so that they still stand in one module only, and loads the tiles itself.

**How the pictures were chosen (2026-12-22):** compared by eye at places with coast, rain forest, desert, high mountains and ice. EOX 2017, used until 1.0.0, is white with clouds over large parts of the Congo basin and India. Mapterhorn was the best everywhere. ESA WorldCover 2021 (CC BY 4.0) has holes on snow and pale ice, so it is only an example of a web service. Maps that were saved with "satellite" show the new picture.

**Own services** (WMS, WMTS, map tiles) can be backgrounds since 1.0.1: any picture layer of a web service ([ADR 19](0019-web-services-are-sources.md)) can lie under the data, as background of the catalogue and as the lowest layer of a finished map. Their terms are the business of who adds them. GeoDaCat shows the terms and the credit that the service states.
