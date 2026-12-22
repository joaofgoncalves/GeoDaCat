# The map composer

The design behind milestones M15 to M20. Read this before you take one of their cards. What the product must do is in the [specification](../SPEC.md#map-composer), what is settled in ADR [14](../adr/0014-one-drawing-engine.md), [15](../adr/0015-maps-are-documents.md) and [16](../adr/0016-basemaps-for-print.md).

## Who it is for

Someone who found data in GeoDaCat and needs a figure for a paper or report, and who may never have opened a GIS. Papers and reports come first: A5 to A4, exact millimetres, 300 to 600 dpi, sharp PDF. Posters, slides and technical maps work too, but lose when there is a conflict.

Four rules decide most questions:

1. **The page is never empty.** A new map starts from a template, with the layers ordered, coloured and fitted. Every later step improves something that already looks right.
2. **No modes.** Dragging inside the map moves the map. Dragging an element moves the element. There is no "move content" tool as in QGIS and ArcGIS Pro.
3. **Four to six main settings for each thing.** The rest is under "More". If a setting needs an explanation, look for a better default first.
4. **What you see is what you export.** Screen and file come from the same drawing code (ADR 14). Never draw a page element a second time in the browser.

Words in the interface: *map*, *layer*, *page*, *legend*, *inset*, *steps* (graduated), *categories*, *blend*. Avoid: frame, layout, symbology, renderer, denominator, graticule, choropleth.

## The window

```
┌ ‹ Maps ─ Flood risk Minho ───────── Undo Redo ── Saved ── [Export] ┐
│ LAYERS   [+] │                              │ ROADS               │
│ ≡ ☑ Roads    │   ┌──────────────────────┐   │ Colour by  one ▾    │
│ ≡ ☑ Parcels  │   │ Title                │   │ Colour     ■        │
│ ≡ ☑ DTM 2019 │   │ ┌───────────┬──────┐ │   │ Width      ─●── 0.4 │
│   Basemap ▾  │   │ │           │Inset │ │   │ Line       ──── ▾   │
│              │   │ │   map     ├──────┤ │   │ Transparency ●──    │
│ ON THE PAGE  │   │ │           │Legend│ │   │ ▸ Labels            │
│ Title        │   │ └───────────┴──────┘ │   │ ▸ More              │
│ Legend  [+]  │   │ scale   N    sources │   │                     │
│ Page A4 ▾    │   └──────────────────────┘   │                     │
└──── Map ▾  − ──●── +  1 : 25 000 ▾  Fit ────────────────────────────┘
```

- **It takes the place of the three columns** in the same window. The toolbar has a switch "Data | Maps". The address `#map=UID` opens a map and `#maps` the list, so Back and Reload work (`state/address.ts`). The code is in `web/src/composer/`: `Composer.tsx` (list), `MapEditor.tsx`, `PageView.tsx`, `Settings.tsx`, the pure `document.ts` and `history.ts`, and `queries.ts` for the server.
- **Left:** layers, top first as they are drawn; below them what stands on the page; then the page itself. A click selects, and the settings on the right follow. Panels close as in the rest of the program (`shell/layout.tsx`).
- **Middle:** the page at true proportions on grey, with its margin as a thin line. The wheel over a map zooms that map around the pointer.
- **Moving a map** (`composer/page/`): the server sends a net of places with each picture (`Frame.places`), 13 × 13, reaching one map beyond each side. `ground.ts` lays the last picture where its places are now, so it stays under the hand in every projection. `steering.ts` holds the movement; only its end changes the document. `DetailArea.tsx` is the area of an inset on its map, for the mouse; the printed line is still drawn by the server.
- **Right:** settings of what is selected. Nothing selected shows the page.
- **Keyboard:** arrow keys move the selected element by 1 mm, with Shift by 10 mm. `Ctrl+Z`, `Ctrl+Y`, `Ctrl+D` (duplicate), `Delete`. Layers move with `Alt` and the arrow keys. Every drag needs a keyboard way, because the accessibility check asks for it.
- **The interface has a dark look, the page has not.** The page is always shown as it will be printed.

## The document

One JSON document per map, defined by the Pydantic models in `server/geodacat/composer/model.py`. That file is the truth; this is how it looks today:

```jsonc
{
  "version": 1,
  "page": {"width": 297, "height": 210, "margin": 10, "background": "#ffffff"},
  "font": "Segoe UI",
  "layers": [                            // the first is drawn last, on top
    {
      "id": "l1", "kind": "vector", "dataset": "UID", "name": "Roads",
      "visible": true, "opacity": 1, "blend": "normal", "in_legend": true,
      "style": {                         // one look for each kind of shape
        "line": {"colour": "#7a3b12", "width": 0.4, "dash": "solid", "casing": null},
        "point": {"size": 2, "fill": "#2f66cf", "outline": null},
        "area": {"fill": "#c9dcef", "outline": {"colour": "#2f66cf", "width": 0.2}}
      }
    },
    {"id": "l2", "kind": "raster", "dataset": "UID", "name": "Elevation"},
    {"id": "l3", "kind": "footprints", "datasets": ["UID", "UID"], "style": {"fill": null}}
  ],
  "frames": [
    {
      "id": "main",
      "box": {"anchor": "top-left", "dx": 0, "dy": 14, "width": 200, "height": 160},
      "crs": null,                       // null: chosen automatically
      "centre": [-8.42, 41.55],          // longitude, latitude, so that it survives another system
      "scale": 25000,
      "border": {"colour": "#1b2530", "width": 0.3}
    }
  ],
  "elements": [
    {"id": "e1", "kind": "title", "text": "Flood risk", "size": 16, "box": {"anchor": "top-left"}},
    {"id": "e2", "kind": "scale_bar", "frame": "main", "box": {"anchor": "bottom-left"}},
    {"id": "e3", "kind": "scale", "frame": "main", "box": {"anchor": "bottom"}},
    {"id": "e4", "kind": "north_arrow", "frame": "main", "box": {"anchor": "bottom-right"}}
  ]
}
```

Lengths on the page are millimetres, sizes of text are points, colours are `#rrggbb`, opacity runs from 0 to 1. The TypeScript types come from the models with `pixi run contract`.

**The document holds only what the program can draw.** Each later ability brings its fields along, always with a default: styles of rasters, categories, steps and labels with M16; role (`detail`, `locator`), `linked_to`, hidden layers and grid of a map with M17; basemap layers with M18; notes with M19. `version` rises only when older documents have to be changed. Then write a step in `UPGRADES` and keep a document of every released version as a test (`test_model.py`).

- **Map constraints** follow the idea of [separate frame constraints in ArcGIS Pro](https://pro.arcgis.com/en/pro-app/2.9/help/layouts/customizing-your-map-extent.htm). Keep zoom and centre independent, so a user can pan at a fixed print scale or zoom about a fixed point. Linked panels share these constraints. Position and size protect a box during layout edits. Layer locks protect edits and stacking. Keep all four choices visible in the relevant settings, without requiring a navigation mode.
- **When resizing the page**, preserve ground coverage across the shorter side of the main map unless zoom is locked. Other linked views follow the first. Keep type and symbols at their print sizes by default.
- **The name of a page size** is not stored, because it follows from the sides. The interface looks it up.
- **Positions hang on an anchor:** one of nine points of the area inside the margins, plus an offset towards the middle of the page. From the middle itself, offsets lead right and down. `null` as width or height means "as large as the content". While something is dragged, the nearest anchor is chosen on release. So a legend at the bottom right stays there when A4 becomes A3.
- **A new page size keeps all sizes in millimetres** and stretches only the main map, or all maps in equal parts when there are several. Offer "Enlarge everything" (text and lines grow along) as a button, not as the default.
- **Unknown datasets:** `GET /api/maps/UID` says for every dataset whether it is `ready`, `offline`, `missing` or `gone`. The layer stays with its name and style in each case, and the composer offers "Choose replacement".

## From document to page

```
 document ─► frames: centre, scale, system ─► view of each frame
                                                  │
   per layer and frame, in a reader process       ▼
   raster: warp, style ─► RGBA pixels        "prepared" file in the folder of the readers
   vector: select, project, clip, thin ─► shapes in mm of the frame
                                                  │
   in the server, from our own files only        ▼
   map body ─► picture   elements ─► SVG    page ─► PDF, SVG, strips of pixels
```

**Prepare** (`composer/prepare.py`, runs in a reader process, so ADR 9 and the time limits hold):

- `Order` says what a map wants of a layer: its `Frame`, the resolution, a part of the frame (for strips of large exports) and whether it is a draft.
- Rasters go through `View.pixels` in `preview/view.py`: warped straight from the file into the pixels of the page, in strips of 512 rows, and coloured as the image view does (`View.colour`). They are written as a NumPy file of rows, columns and four channels. The tiles of the image view still go through the warped VRT that `View.on_map` keeps.
- Vectors are read in batches through GDAL's Arrow interface (curves one by one), projected, clipped to the frame with 2 mm to spare, and thinned to 0.1 mm for drafts and 0.02 mm for exports. `prepare.arrays` stores them as coordinates in millimetres from the top left corner of the frame; `paint.Shapes` reads them back. Classes and labels come with M16.
- **Footprints** are made by `Layers.footprints` from the catalogue, without a reader.
- `composer/service.py` (`Layers`, in `Services.layers`) owns three readers, as `crawl/looking.py` does, and keeps results up to 1 GB in a folder of its own among those of the readers. The key holds the dataset with its signature, the frame, the resolution, the part and the draft. When styles come (M16), only what changes the reading belongs into it, never colours or widths.
- Drafts stop after 2 seconds or 100,000 shapes and say so. Exports read everything.

**Draw** (`composer/draw.py`): the only file that knows Cairo. It gets prepared layers and lengths in millimetres and never opens user data, so it runs in the server process itself; a process of its own would add a copy of every picture and gain little. A page is a function that draws on a `Sheet`; `strips`, `png`, `pdf` and `svg` call it. `pixi run python scripts/demo_page.py build/page` draws a page with everything that is hard, for looking at after each change here. `composer/frames.py` knows where a map lies: `Frame(crs, centre, scale, width, height)` with `bounds` for reading and `to_page` for drawing.

**Page and elements** (`composer/pages.py`, `composer/elements.py`): `pages.layout(document, systems)` turns the document into a `Frame` for every map (with its system chosen if the user did not), a `Placed` box for maps and elements, and a `Drawn` for every element: its size and a function that draws it at 0, 0. `pages.draw_page` draws the whole page from these; `pages.draw_frame` one map with its layers and border.

**Addresses** (all `POST`, all in `QUESTIONS`, because they change nothing):

| Address | Gets | Answers |
|---|---|---|
| `/api/maps/draw/page` | the document | where every map and element lies, and an SVG of each element |
| `/api/maps/draw/frame` | the document, a map, its width in pixels, a channel and number | the map as WebP, its system and name, scale, north, problems by layer, layers shown in part |
| `/api/maps/fit` | the document, a map, some layers | centre and round scale that show them all |
| `/api/maps/export` | a saved map, format, resolution, title, author | the number of the export; then `GET /api/maps/exports/UID` and `.../file` |

The composer window lays the SVGs and the picture of each map over the page at the places given; it draws nothing itself.

**Answer quickly:** a frame request carries a number. When a newer one for the same frame is waiting, the older one is dropped before it starts (`Layers.prepare(..., still_wanted=...)`). The browser moves and scales the last picture until the new one is there.

**Limits:** at most 200 million pixels on a page, 30 layers, 6 frames. PDF pictures at most 300 dpi unless the user wants more; lines and text are not affected.

## The coordinate system of a map

Automatic (`frames.automatic`), in this order: the system of the top layer that is projected in metres and made for the centre of the map; the UTM zone for maps up to 6 degrees wide; a Lambert equal-area projection around the centre up to 70 degrees; Equal Earth for the world. The user sees its name (`frames.name_of`) with "Change", which offers these and the search for EPSG codes. A map with a system of its own keeps it.

**Scale** is true at the centre of the frame, measured on the ellipsoid (`geometry.ground_size`). Where it differs by more than 2 % at the edges, the scale bar says "at the centre", as `preview/layout.py` already does.

## Colours and defaults

`composer/colours.py` holds the ramps as data: name, family, colours, source, licence, whether it is safe for colour blindness. Families: sequential, diverging, cyclic, categorical.

| Source | Licence | Use |
|---|---|---|
| [ColorBrewer](https://colorbrewer2.org) | Apache-style | Sequential, diverging, categorical. Needs its credit line in `licenses` |
| [Crameri's scientific colour maps](https://www.fabiocrameri.ch/colourmaps/) | MIT | batlow, oslo, lapaz, vik, roma, bukavu, romaO |
| viridis, magma, cividis | CC0 | Sequential |
| Okabe-Ito | published for free use | Categorical, up to 8 |

`composer/suggest.py` chooses the first look from what the catalogue knows (`preview/raster.is_elevation`, `catalog/themes.py`, units, band meanings, name, value range):

| Data | First look |
|---|---|
| Elevation | Land colours with relief |
| Slope | Sequential, light to dark, from 0 |
| Aspect | Cyclic, 0 to 360 |
| Satellite scene | Natural colours; otherwise the first of `View.looks()` |
| NDVI and other indices | Their usual ramp and fixed range |
| Difference, change, anomaly; or values on both sides of 0 with a name that suggests it | Diverging, centred on 0 |
| Temperature | Sequential from blue to red without green |
| Precipitation, water depth | Sequential, white to blue |
| Colour table in the file | That table |
| Few whole numbers | Categories; official colours for CORINE and ESA WorldCover when all values fit |
| Anything else | viridis |
| Points, lines, areas | One colour each from a fixed row, never the same twice in a map; areas with light fill and darker outline |

Draw order: points, lines, areas, rasters, basemap. A relief layer above another raster blends with "multiply".

Steps: equal, quantiles, natural breaks (Fisher-Jenks on at most 5,000 values), round numbers. Standard is natural breaks with 5 steps; at most 9. Categories: the 12 most frequent values, the rest as "Other" in grey.

## Labels

One field per layer. Points: right above, then the other corners. Lines: along the middle, one per line. Areas: at `representative_point`, only when the text fits the area or the area is the largest of its kind. Larger things first. A label that would cover another one is left out, and the settings say how many were. No manual placing at first.

## Basemaps

See [ADR 16](../adr/0016-basemaps-for-print.md) for services, terms and credits. They are fetched by the server process, because readers have no internet. Streets, grey and dark are three style tables for the same vector tiles (OpenMapTiles schema): water, green areas, buildings, roads by class, borders, place names. Keep them quiet: a basemap must never be louder than the data.

Layers of web services are drawn from pictures or shapes that the server process fetched before ([ADR 19](../adr/0019-web-services-are-sources.md)). Their date and look are part of the style of the layer, and their legend can be put on the page as a picture.

## What others do

| | QGIS layouts | ArcGIS Pro | GeoDaCat |
|---|---|---|---|
| Map view and page | Two windows | Two views | One page |
| Moving the content | Separate tool | "Activate" the frame | Drag |
| Legend | Built by hand or automatic | Automatic, then converted | Always automatic; entries can be renamed, hidden and ordered |
| Styles | Hundreds of options | Hundreds of options | One symbol, categories, steps |
| Series | Atlas with expressions | Map series | One field, one page per value |
| Faulty output | Seen on paper | Seen on paper | Check before export |

The licences in the table above and this comparison come from general knowledge; confirm the licences when the colours are added (M16-01). GeoLibre's feature list names a print layout with map series and an automatic legend; its code was not studied.

## Pitfalls known from earlier milestones

- GDAL takes axes in the order of the authority unless told otherwise. Use `OAMS_TRADITIONAL_GIS_ORDER`, or `always_xy=True` in pyproj.
- Class rasters need the nearest pixel, everything else bilinear or average. Look at `handing.nearest`.
- A warped raster needs its mask: pixels outside must be transparent, not 0.
- Formats without a spatial index (GeoJSON, CSV) are read from the start for every view. The cache of prepared layers matters most for them.
- Files stay locked in Explorer while they are open. `Lookers.close_later` closes them after 20 seconds.
- Exports need a folder per process, or a second GeoDaCat deletes them (`orders.FOLDER`).
- A dialog or panel over MapLibre needs a higher specificity in CSS than MapLibre's own rules.
- Cairo leaves out a dash of length 0 unless the whole pattern is dots. So the dots between dashes are square (`draw.DASHES`).
- Cairo multiplies colours by the opacity and wants blue first. `draw.surface_of` does both; never hand it a NumPy array directly.
- Fading out half of the outermost pixels is what Cairo does with a stretched picture. `Sheet.picture` prevents it for pixels; a PDF stores the picture as it is.
- `Sheet.picture` puts photos and relief into PDF and SVG as JPEG with a mask for the holes. Pictures of few colours stay exact, or the classes of a map would get wrong colours at their edges.
- Never use `set_mime_data` of pycairo. It touches the surface again when the PDF is finished, when that is gone, and the program ends without a word in about one of three exports. `draw.attach_jpeg` does it right, and `test_a_photo_in_a_file_outlives_its_picture` provokes the fault.
- A browser test that waits forever may mean that the server has crashed. The `trace.zip` in `web/test-results` shows it: requests with status -1. Replay the map from there in one process with `faulthandler.enable()`.
- `feature.items()` and `GetField(name)` of GDAL walk through all fields. With street tiles that made 23 s out of 2. Look up `GetFieldIndex` once per layer.
- In the window, give `onChange` a map made from the `doc` that came with it. The editor merges it when the map changed meanwhile. Call it in `mutationFn` or in the options of `mutate`, not in the `onSuccess` of `useMutation`, which belongs to a later version.
- Two parts of the settings beside each other must not share a `key`. React then keeps old copies of them, one more with each drawing.
- Turn hinting off wherever texts are measured (`draw.options`), or a text has another width on the screen than in print.
- Web Mercator and equal-area systems stretch one direction more than the other, by up to 1 % in Europe. A scale is then true on average of both (`Frame.unit`). Tests have to measure both ways.
- Cairo knows only single letters: no joined scripts such as Arabic or Hindi. Choose a font that has the letters (`preview/layout.load` shows how) and accept the rest as a known limit.
