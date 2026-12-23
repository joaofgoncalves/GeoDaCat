# GeoDaCat user guide

GeoDaCat lists the spatial data in your folders, shows what each dataset is and where on Earth it lies, and finds it again. This guide is also in the program: press `F1`.

## First steps

1. Choose **Add → Folder** and pick a folder with spatial data. It can be on this computer, an external drive or [another computer](#folders-on-other-computers). No data at hand? **Add → Example island** makes some: an invented island with heights, images, roads and a point cloud. Remove it like any other source; its files are in [the folder of GeoDaCat](#where-geodacat-keeps-its-files).
2. GeoDaCat looks for data in it and in all folders below. Names appear at once, previews a little later. You can go on working meanwhile.
3. Click a dataset in the list or its outline on the map. The panel on the right shows what is known about it.
4. **Open folder** in that panel shows the file in Explorer, or in the file manager on Linux. The icons below it are for what one does most, such as looking closer or making a map. The rest is under **More**.

**GeoDaCat never changes your files.** It only reads them. What you add, such as tags and titles, is kept in the catalogue.

GeoDaCat runs in the background, also when its window is closed. Its icon is in the taskbar tray, next to the clock. Right-click it to open the window or to quit. To keep GeoDaCat at hand, right-click its button in the taskbar while the window is open and pin it. On Linux it is a little [different](#geodacat-on-linux).

## Making a map

GeoDaCat makes simple, finished maps from your data, for reports, papers and slides. You need no GIS program and no knowledge of one.

### Example: from two datasets to a figure in a report

This makes a map of land use on top of the relief. Any elevation file and any layer of areas will do.

1. **Choose the data.** In the list, tick the elevation file and the parcels. Click **Make a map**. GeoDaCat puts them on an A4 page with a title, a legend, a scale bar, the scale and a north arrow.
2. **Name it.** Click the title on the page and type the new one on the right.
3. **Colour the parcels.** Click **Parcels** on the left. Under **Colour by** choose **Categories**, and under **Column** the one that holds the land use. The legend follows.
4. **Use words.** Open **Classes** and replace codes such as 1 and 2 by names. Take the tick away from classes that nobody needs to see.
5. **Let the relief show.** Lower the **Opacity** of the parcels to about 60 %.
6. **Find the right view.** Drag the map to where you want it, and zoom with the mouse wheel or the slider below the page. A round scale such as 1 : 25 000 can be typed or chosen beside it. **Fit to layers** brings everything back into view.
7. **Give it surroundings.** Click the map and choose **Light grey** under **Background**. The first time, GeoDaCat asks whether it may use the internet for this.
8. **Choose the size.** Click **Page** on the left. **Figure 120** under **Size** is 120 mm wide and fits into most reports.
9. **Export.** Click **Export**. GeoDaCat lists what may look wrong in print, and a click on a line leads you there. Choose **PNG** with 300 dpi for Word, or **PDF** for print. Then choose **Export** and **Save the file**.

The map is kept under **Maps** in the toolbar. When the data changes, open it and export again.

### The window

- **Layers** on the left are drawn from the bottom up. Drag a layer to another place in the list, or use its arrows (also Alt and the arrow keys). The eye shows or hides it. **Add layer** finds more data in the catalogue. Data that cannot be drawn, such as point clouds, is shown by its footprint. A note under a layer says when its file cannot be reached.
- **The page** is in the middle. Drag inside the map to move it, and zoom with the mouse wheel, which keeps the place under the pointer where it is. The bar below the page has a slider for every scale between, and a list of round ones. With several maps on the page, it says which one it zooms. Title, legend, scale bar and north arrow move when you drag them.
- **Settings** on the right belong to what you clicked last. What you rarely need is under **More**.
- **On the page** on the left lists everything else. **Add…** puts more on the page: text, a logo, the date, another legend.
- Every change is saved by itself a moment later. **Undo** and **Redo** (Ctrl+Z, Ctrl+Y) go back as far as 100 steps while the map is open. Deleting a map can be undone in **Recent changes**.
- When GeoDaCat cannot be reached, the window says **The map is not saved yet** and goes on trying. Leave it open until it says **Saved**. When the same map is open in two windows, the changes of both are kept.

Without a mouse: Tab goes from one part to the next, and its first stop, **Go to the page**, skips the toolbar. With the map chosen, the arrow keys move it and + and − zoom. Other things on the page move by 1 mm with the arrow keys, or 10 mm with Shift.

The scale is true at the centre of the map. The scale bar says so when the map covers so much that the scale changes towards its edges. GeoDaCat chooses a coordinate system that fits the place. You can enter an EPSG code of your own under **More** in the settings of the map.

The details of a dataset name the maps that show it, under **In these maps**. Before you remove a source or forget missing files, GeoDaCat says which maps would lose layers.

### Finding help and making room

Choose **Map help** in the map list or editor. Pick a question under **How do I…**. The steps stay above the workspace as you follow them. Open the guide again to return to the last recipe.

Drag either divider to make room for the layer list or the settings. You can also press Tab to focus a divider and use the arrow keys. Double-click a divider to reset it. GeoDaCat remembers the sizes. In a narrow window the panels move above and below the map.

### Comparing two dates on one page

1. Make a map from two images. Move the earlier image to the top of **Layers**. You can mix images and vector layers in any order. For example, put parcels above an aerial photo.
2. Select **Page** and choose **Figure 175** under **Size** for a figure 175 mm wide. Choose **Two maps** under **Page template**. A template replaces the layout and keeps your layer styles. **Undo** restores the previous layout.
3. When there is one image per map, GeoDaCat assigns them in list order. Click each map and choose **Layers in this map**. Its **Panel label**, such as a or b, is under **Small maps and label**. You can show the same parcels in both maps. The legend covers the whole figure.
4. Choose **Fit to layers** below the page. Moving or zooming either map updates both. To explore the second map separately, open **Small maps and label** in its settings and clear **Link centre and zoom to first map**. The same steps work for three or four maps.
5. Add small maps with **Add…** under **On the page**, as described [below](#showing-a-detail-or-where-it-is). Turn on **Coordinate grid** for lines, crosses or ticks in degrees or metres, with optional numbers outside the frame.

GeoDaCat converts layers with different coordinate systems to the map’s system as it draws. If a layer has no known system, a warning explains why it cannot be placed. Set its correct system in the catalogue before using it.

### Showing a detail, or where it is

Under **On the page**, **Add… → Detail inset** puts a small map on the page that shows a part of the main map larger. A rectangle on the main map shows which part.

- **Another place:** drag inside the inset, or take the rectangle on the main map by its line and put it elsewhere. Once the inset is chosen, you can take the rectangle anywhere.
- **Larger or smaller:** turn the mouse wheel over the inset, use the slider below the page, or pull a corner of the rectangle.
- **Place and size on the page:** the two handles at the corners of the inset.

**Add… → Locator inset** shows the main map as a small area on a map of the country, the region or the world. It follows the main map by itself.

### QGIS styles

Select a layer and open **More** to choose a QGIS .qml file (up to 2 MB). If a supported style has the same base name beside the dataset, you can use it directly. The map keeps a copy of the translated settings. Check the fields, bands and legend before printing. Simple symbols, categories, graduated classes, single-field labels, grey, colour ramps, palettes, RGB and hillshade are supported. Expressions, effects and exact label placement may differ. Undo restores the previous look.

### Exporting a series

Put {series} in a title or text. In Export, choose a visible vector layer under Map series. Each page centres on one shape. Use a field for the title and optionally group equal values. Keep the current scale or let each main frame showing the layer fit its shape. Other shapes of that layer are hidden unless you choose to fade them. A point keeps the current scale. Up to 500 pages go into one PDF or a ZIP of numbered pictures. Cancel discards the whole export.

### Notes on the map

Select a main map or detail inset and open Notes on the map. Add a shape, then pick its start and end on the map or enter longitude and latitude in degrees. Press Escape to cancel picking. A circle starts at its centre. A box uses opposite corners. A pointer starts at the text and ends at the place it names. These marks follow the ground as you pan, zoom or change coordinate systems.

### Keeping maps together

The list of maps shows your **projects** on the left. They are the same as in Data, so a project can hold the data and the maps of one piece of work.

- **Make a project** with the plus sign beside **Projects**. A project can lie inside another.
- **Move a map** by dragging it onto a project, or with the folder sign on the map. To move or delete several at once, tick their boxes first.
- **New map** in an open project puts the map into it. So does **Make a map** in Data while a project is open.
- **From maps to data and back:** the menu **…** of a project has **Show its data** and **Show its maps**.

A map is in one project at most. Duplicate it if you need it in two. When you remove a project, its maps stay and are found under **All maps**.

### Reusing a layout or style

Under Page, open My templates. Give the layout a name and choose Save template. On another map, select the saved template and apply it. Page size, fonts, text and element positions come from the template. Check the titles and credits before exporting. Your current layers stay in place. Main frames take their views and notes from the current main maps in order. Extra frames use the first view. Logo slots use the current map's pictures. Layer visibility and legend entries start afresh. Undo in the editor reverses the layout change.

Select a vector or raster layer, open **More** and choose **Remember style for this dataset**. New maps and newly added layers use its style, opacity and blending. Existing maps keep their own settings. Update or forget the remembered style from the same panel. Use the catalogue's change history to undo saving or removing a template or style.

### Keeping a map in place

Select a map, open **More** and tick **Lock zoom** to avoid changing its scale with the wheel. **Lock centre** prevents panning. Use both to fix the view. Linked maps share these settings. **Lock position and size** keeps an item in place during layout edits. **Lock layer** protects a layer’s settings and its place in the list.

Shift-click to select several items. Drag the move or resize handle to line them up with the margins, the middle of the page or other items. For precise changes, enter millimetres and choose one of nine anchor points, or focus a handle and press the arrow keys. Hold Shift for 10 mm steps.

Choose **Page** to switch between paper sizes, slides, square, 85, 120 or 175 mm figures and **Own size**. When the page grows, the maps grow with it. An unlocked map keeps the same ground distance across its shorter side. Text and symbols keep their printed size unless you choose **Scale everything with the page** before changing size.

### Adding text and a logo

Under **On the page**, choose **Add** to place text, the date, the coordinate system or source credits from the datasets. Insert `{name}`, `{date}`, `{scale}`, `{crs}` or `{sources}` in text to keep it up to date. The page fonts include IBM Plex Sans Condensed, Serif and Mono.

For a **Logo or picture**, choose a PNG or JPEG up to 5 MB and 24 million pixels. The map keeps a copy up to 1024 pixels on its longest side.

### Choosing a background

Click a map and choose **Background**. **Outline** uses Natural Earth without an internet connection. Streets, light grey and dark use the same OpenFreeMap features. Turn **Show place names** off if you prefer your own labels. **Satellite** shows pictures of Sentinel-2 down to about 10 m, **Satellite 2016** an older set of them, **Blue Marble** the whole Earth without clouds, and **At night** its lights. All of them may be printed and published, also for money, as long as the credits stay. Relief uses Terrain Tiles. Picture layers of your [web services](#web-services) can lie at the bottom too: add them as a layer. **Add relief layer** lets you shade your own image. Move the relief above the image and below the labels or boundaries you want to keep bright.

All but the outline come from the internet. The first time you choose one, GeoDaCat asks for your permission with **Allow online basemaps** and then remembers it in this browser. The services learn which area your map covers, and nothing else. Clear **Use online basemaps** to withdraw the permission. Backgrounds fetched before still work without internet. If the full set is unavailable, the map shows the offline outline and a notice. Check the preview and any export notices before publishing. The background may be coarser on large pages.

GeoDaCat adds **Basemap credits** once per page. You can move them and change the type size down to 5 pt. Removing them restores a default credit. Keep the credits visible if you crop the file. The file properties include the longer terrain acknowledgements.

### Checking and exporting a page

Open **Export**. Choose a warning to return to the item concerned. Check small type, coarse pixels, colour differences, overlapping or misplaced items and unavailable layers. You can still export if the layout is intentional. The file size shown is an estimate.

- **PDF** and **SVG** keep lines and lettering sharp. SVG lettering is drawn as outlines. Very large pages may use a lower resolution for pictures.
- **PNG** supports transparency. After exporting, use **Copy image** to paste the map into another program if the browser allows clipboard access.
- **JPEG** suits photographs and satellite imagery.
- **TIFF** gives the whole page coordinates from the first main map, including the space around it. The main map must use a projected coordinate system. Insets and other maps on the page have no independent coordinates.

Choose 96, 150, 300 or 600 dpi, or **Own resolution** for 50 to 1200 dpi. Image files can have up to 200 million pixels. For A0 use 300 dpi. ECW and MrSID need a local QGIS installation with the corresponding readers.

### Choosing colours and labels

Select a layer on the left. For an image, **Look** switches between a continuous range, steps, classes, three bands, an index or relief. A map saved before 0.16 opens with **Usual look**. Choose another look to edit the colours.

- Open **Colours** for samples. The eye marks sets whose neighbouring samples stay distinct in simulations of two common forms of red-green colour blindness. Check your final map too, especially when using thin lines.
- **Range** uses a sample of the data. **All values** includes the extremes of that sample. **2–98 %** ignores the outer two percent at each end. You can also type the limits. For differences, a light middle colour marks zero by default.
- In a satellite image, choose **Band combination** for natural colours or a vegetation index such as NDVI when the necessary bands are present. For land cover, open **Classes** to hide, rename or recolour individual values.

For parcels, choose **Colour by** and **Categories**, then choose the column that holds the land use. The twelve most frequent values get colours of their own. The rest are grouped under **Other**. For numbers, **Steps** starts with five natural breaks and keeps similar values together. Quantiles aim for equal numbers of features in each step. Equal intervals divide the range evenly. Round numbers give simpler limits. A column with few different numbers may give fewer steps.

Open **Points**, **Lines** or **Areas** to change the symbol, width or pattern. In **Labels**, choose a column. GeoDaCat leaves out labels that would overlap or fall outside the map. The settings show how many were left out. Try a smaller size or zoom in.

Under **More**, **Copy style to** applies the same settings to another layer of the same kind. Choose one with matching columns or bands. You can undo the copy.

### Writing a caption

Next to **On the page**, open **Add** and choose **Text**. Enter the caption, set the alignment and move it below the map or legend. A caption is a separate page item. To move it with its map, Shift-click to select both and use the move handle.

### Adding a legend

Under **On the page**, choose **Add** and **Legend**. The colours and symbols follow the visible layers. Change the number of columns or choose **Vertical ramps**. In **Entries**, you can change the wording, hide entries or move them with the arrows without changing the map. For separate legends, add another legend and choose a different set of entries in each. **Reset entries** restores the order and names from the layers. To omit a layer from every legend, clear **Include in legend** under **More**.

## Sources and scans

A *source* is a folder that you added. The menu beside its name has everything that can be done with it.

- **Scan again** looks for new, changed, moved and deleted files. Only files that changed are opened.
- **Options** sets a schedule, leaves out files by pattern, or limits how deep GeoDaCat looks.
- **History** shows what each scan found.
- The button at the top of the list switches between short names and full paths, and sorts or groups the sources.

If a drive or share cannot be reached, its data stays in the catalogue and is marked as *not reachable*. GeoDaCat scans it again when it is back.

Cloud drives such as OneDrive or Google Drive are only listed at first, because opening a file there would download it.

**⋮ → Settings → Indexing** sets how many files GeoDaCat reads at once. More is faster on an SSD, but keeps the computer busier.

### Folders on other computers

In **Add → Folder**, choose **Network**. It lists:

- **Places you know:** drives that are connected, network locations saved in Windows, and those already in the catalogue.
- **Computers on this network**, as far as Windows finds them. Click one to see the folders it shares, then click your way to the right one. On Linux this list is missing.

Many servers and NAS do not show themselves. Type their name or address in the field below the list. You can also paste a path such as `\\NAS\GIS` into the field **Folder**.

If a computer wants a password, choose **Open in Explorer** and sign in there. Windows remembers it. GeoDaCat never sees the password.

On Linux, connect the folder in your file manager first, for example with an address such as `smb://NAS/GIS`. It then appears under **Network**. Folders that the system connects by itself, such as `/mnt/nas`, can be chosen like any other. When such a drive is not connected, its data are "offline" and stay in the catalogue.

### Files that need attention

The menu of a source shows files that could not be read, and why. **Try again** reads them once more. If a file is damaged for good or not worth the trouble, choose **Dismiss**. It is then not mentioned any more, until the file changes. **Bring back** undoes that.

## Searching

Type in the box at the top, or press `Ctrl+K`. GeoDaCat looks at names, folders, field names, metadata, tags and descriptions. Capitals and accents do not matter, and parts of words are found too.

| You type | You find |
|---|---|
| `land cover` | both words, anywhere |
| `"land cover"` | exactly these words together |
| `roads -old` | roads, without the word old |
| `field:height` | layers with a field of that name |
| `folder:rivers` | data in folders of that name |

Type the name of a town and choose it from the list to search around it.

**Filters** on the left show how many datasets each choice would leave. Several choices in one filter mean *any of these*. Themes are mostly guesses; [Themes](#themes) says how they are found and how to correct them.

### Searching by date

Open **Date** in the filters. Click a year in the bars to see its months, hold `Shift` to extend the range, or fill in **From** and **To**. A date can be a day, a month or a year: `14/03/2005`, `03/2005` or `2005`. The button in the field opens a calendar. A dot marks the days that have data, and **Whole month** and **Whole year** set both ends.

- **Date of the data** is when they were recorded, or the time they describe. **File changed** is the day the file was last saved.
- Some data are known only by their month or year. When you ask for days, they are left out unless the whole month or year fits. A line below the fields says how many, and **Include** adds them.
- Data that cover a period, such as `cover_2001-2010` or a series of climate data, are found by any day in it.

GeoDaCat reads dates from satellite scenes, climate files and web services, from metadata, and from names of files and folders: `Orthophoto_2023-05-31`, `rain_2019-07`, `campaign_20190701_to_20190812`, or folders such as `2019/07/14`. The details of a dataset say where its date is from. Names can mislead, so you can correct the date with **Edit**. `03-04-2005` counts only as 2005, because the day and the month cannot be told apart.

## Satellite images

A Sentinel or Landsat product is one entry, not dozens of files. It can be a folder, a ZIP or TAR as you downloaded it, or band files side by side. The details show when it was recorded, by which satellite, how much of it is cloud, and what each band is.

The filters **Mission**, **Cloud cover**, **Processing level** and **Tile** appear when there is something to choose. Sort the list by **Date** or **Clouds** to find the newest or the clearest image. [Searching by date](#searching-by-date) explains the calendar.

## Saved searches

**Save a search** under a name to use it again. It always shows what matches at that moment.

## The map

- The tools on the map search in a rectangle, in a polygon or around a point. The eye keeps the search on what the map shows.
- The button with a file takes the search area from a GeoJSON, KML, GPX or GeoPackage file, or from a zipped shapefile.
- You can look for data that *touches*, lies *inside* or *covers* the area.
- Datasets too small to draw are shown as numbers. Click one to zoom in.
- The button with the small map at the corner changes the background: a quiet map, streets, satellite pictures, the Earth at night, relief, or a simple map that needs no connection. Any picture layer of your [web services](#web-services) can be a background too. **Names of places on top** adds names to the satellite pictures.
- The picture button lays the preview of the selected dataset on the map.

Every panel can be closed to make room. Drag the lines between them, or use the small buttons in their corners. `Ctrl+B` closes the left side and `Ctrl+I` the details.

## Looking closer at an image

Select a raster and choose **Look closer**. The map shows the image itself, down to single pixels, with a panel of settings.

- **Show** chooses what you see. Satellite scenes offer natural colours, infrared, short-wave infrared and indices such as NDVI. Every raster lets you choose three bands, or one band with a colour scale.
- The **histogram** shows how often each value occurs. The dashed lines mark what is drawn darkest and brightest. Change them for a single band, or choose another **contrast** for three.
- **Click the image** to read the values of all its bands at that place. Reflectance and temperature are calculated from the stored numbers. For satellite scenes you also see the curve over the wavelengths.
- **Compare with** lays a second image of the same place beside the first. Drag the line between them. Both are drawn in the same way, so differences are real.

The coordinates under the mouse are at the foot of the map. Click them to change between degrees and minutes. A right-click on the map copies them.

Large files without overviews can only be shown from close up. Until then you see the preview.

## Looking closer at a vector layer

**Look closer** works for vector layers too. The map shows the shapes as they are in the file.

- **Colour by** colours them by a field: a scale for numbers, a colour each for the most frequent values.
- **Click a shape** to read its attributes.
- Where there are very many shapes, the largest are drawn first. The panel says so, and zooming in shows all of them.

The ruler on the map measures a length or an area: click along the way, double-click to finish, `Esc` closes it.

## Looking inside a dataset

- Click the preview to see it larger.
- **Attribute table** opens the table of a vector layer. Sort it by clicking a column, search in it, or sum up a column. A click on a row shows its shape on the map.
- GIS projects (QGIS, ArcGIS Pro) list the layers they use and flag those that are missing.
- Metadata files beside the data are shown in readable form, and the original is one click away.

## Overview of the collection

**Overview**, beside Table and Gallery, shows what the results are made of: types, sources by the room they take, years, themes, formats and more. It follows the search and the filters, and a click on a bar sets a filter.

**Worth a look** points out large rasters that are slow to open, files that could be smaller, empty layers, and files that exist more than once, with the space that the copies take. GeoDaCat never deletes anything. It only shows you where they are.

## Organising

Pick several datasets with `Ctrl` or `Shift` and a click, with the boxes in the list, or all with `Ctrl+A`. A bar appears with everything that can be done with them.

- **Tags** are your own words for data.
- **Projects** group data and maps without moving any file. A dataset can be in several projects, and projects can lie inside others. Drag datasets onto a project to add them. For maps, see [Keeping maps together](#keeping-maps-together).
- **Edit** gives a dataset a better title, a description, a theme, a date, a source, conditions of use or a link. For several datasets it changes only what you fill in. Tags can be added and taken away there too, and all of it is one step to undo.

Every change can be undone: right away, or later under **⋮ → Recent changes**.


## Themes

Most themes are guesses. GeoDaCat looks for words in names, metadata, attributes and folders, and compares what they say. The mark beside the theme in the details tells how sure it is and why:

- **?** in a circle: a guess, from a clear word. Please check it before you rely on it.
- **!** in a triangle: an uncertain guess. Two themes are nearly as likely, or only the folder or a few attributes speak for it. Lists show such a theme with a question mark.
- **i** in a circle: the metadata name the theme, or somebody taught GeoDaCat the word.
- **Not recognised:** nothing says clearly what it is about. Words with several meanings, such as "network" or "limits", never decide alone.

**To correct one dataset**, or several that you ticked, choose **Edit** and another theme. Below the theme, GeoDaCat offers words from the name. Tick one, and others with this word get the same theme from now on.

**To teach your own words**, open **⋮ → Settings → Themes**. The link **Settings** in the theme filter leads there too. Add what is usual in your field, your organisation or your language, for example the name of a monitoring network. A theme can also be new. Leave the theme empty to tell GeoDaCat that a word means nothing. The page also lists the words that GeoDaCat knows by itself. Every change can be undone.

## Point clouds

The preview shows the whole file. Buttons below it change what you see, as far as the data has it:

- **Colours** as recorded, made a little brighter when they are dark.
- **Heights** from low to high, with the values below the picture.
- **Classes** such as ground, vegetation and buildings. The list in the properties shows the colour of each.
- **Intensity**, how strongly the surface reflected the laser. It shows road markings and materials.
- **Side** or **Above**, the other view.

The first change takes a few seconds, because the file is read again. Landscapes are shown from above, buildings and rooms from the side. A room is shown without its ceiling. Empty places are places without points, such as water. Only when a file is so large that a part of it was read are small gaps filled in, and a note says so. **Export** and the large picture use the look you chose.

## Exporting

The download button above the list exports all results. The one in the selection bar exports only what you picked.

- **Data** makes a copy of the data itself: cut to the search area or to what the map shows, in another format, coordinate system or pixel size. Your files stay as they are. Several vector layers go into one GeoPackage. A Shapefile holds one kind of shape only, so a layer with points, lines and areas becomes several files. When rows do not fit into a format, GeoDaCat says how many. This is only possible on the computer GeoDaCat runs on.
- **Layers for QGIS** saves a small `.qlr` file. Drag it into QGIS, and the data opens from where it lies. Scenes arrive as a group with one layer per band.
- **Images** saves previews as PNG, JPEG, WebP or TIFF, in pixels or in a printed size, with a title, a scale bar and a north arrow if you like.
- **List of datasets** saves what the catalogue knows: GeoPackage with footprints for QGIS and ArcGIS, CSV for Excel, GeoJSON, or STAC for Earth observation tools.

## Asking from QGIS or Python

**⋮ → Settings → QGIS and others** shows an address for other programs. QGIS 3.40 or newer searches the catalogue there under **Layer → Add Layer → Add Layer from STAC Catalog**, by area, date and source. Python does the same with `pystac-client`.

## Data without a place

Some files do not say where they lie. The filter **Place on the map → Not stated** finds them.

Choose **Place** to set the coordinate system, with suggestions that fit the data nearby, or to draw the area on the map. This is kept in the catalogue only. The file stays as it is.

## Files that are not map data

Folders often hold plots, photos and 3D models for printing. When such a file says nothing about a place, GeoDaCat leaves it out of the results. The line above the list says how many there are, and **Show** brings them in.

This is a guess. To correct it, use **Always show in results** or **Hide from results**: in the details of a dataset under **More**, or for several datasets under **…** in the bar of the selection.

## Moved and missing files

GeoDaCat recognises files that were moved or renamed inside your sources, and keeps their tags and descriptions.

- If a whole folder moved to another drive, choose **It is in another place now** in the menu of the source.
- If single files are missing, choose **Find missing files**. You see the matches first and decide which ones to use.

Missing entries stay until you remove them.

## PostGIS databases

Choose **Add → Database**. GeoDaCat lists the tables with shapes that the user may read, and never writes to the database. The password is [kept safely](#passwords) on this computer.

## Web services

Authorities, space agencies and universities publish maps and data on the web. GeoDaCat lists them beside your own data, so that you find them again and can use them in maps.

1. Choose **+** beside **Web services** on the left, or **Add → Web service**.
2. Choose services from the directory. It lists more than a thousand by institution: DGT, ICNF and others in Portugal, Copernicus, other countries of Europe, and the world. Search it, choose a theme, or look at it as cards.
3. Tick as many as you like and choose **Continue**. GeoDaCat asks each service what it offers. Small ones are added with all layers. For larger ones, click the number of layers and choose those you need. **Add** puts them into the catalogue. You can change the layers later with **Edit and choose layers…**
4. The eye beside a layer lays it on the map.

For a service that is not in the directory, paste its address and choose **Look**. Any address of the service will do. GeoDaCat finds out what it is.

A mark in the directory says when the use of a service is limited, when it is slow, and when it did not answer the last time it was tried. Read the terms of a service before you publish anything made with it.

| Kind | What you get |
|---|---|
| WMS, WMTS, map tiles, ArcGIS servers | Pictures. Their colours are decided by the service |
| WFS, OGC API Features | Shapes with a table. You can style, export and clip them as your own |
| STAC | Outlines and dates of satellite scenes |

- **Web layers** on the map lists what lies there. Change the order and the opacity, choose a date or another look, see the legend, or make a layer the background. Click the map to ask the layers about a place.
- **Groups** keep services together. Those from the directory go into the group of their institution. Click a group to fold it, or choose **Move to group** in the menu of a service.
- Tags, projects, titles, filters and **Make a map** work with these layers as with files. On a finished map you can choose their date, and **Put this legend on the page**.
- GeoDaCat looks for new layers once a week. When a service does not answer, its layers stay in the catalogue.
- **Parts of a layer are missing on the map?** The service did not answer in time. GeoDaCat asks again by itself, at first after ten seconds and then ever more seldom, on the search map and in your own maps. **Try again** does it at once.
- Names, passwords and keys are [kept safely](#passwords) on this computer. They are never written into the catalogue or a backup.
- Each service has terms of its own. GeoDaCat shows those that the service states, and prints its credit line on your maps.

Coverages (WCS) are not supported. From ArcGIS servers you get pictures, but no shapes or tables.

## Use from other computers

Choose **⋮ → Settings → Other computers** and switch it on. Others on your network then open the address shown there in a browser.

There is no password: anyone on the network can look at the catalogue. **Allow changes only from this computer** keeps others from changing anything. They can still open maps and export them. Use this only on a network you trust.

On Windows there is then a firewall rule named "GeoDaCat". It stays when you switch this off or remove the program. To delete it, open **Windows Defender Firewall with Advanced Security**, choose **Inbound Rules**, and delete "GeoDaCat". Windows asks for an administrator.

On Linux, GeoDaCat does not change the firewall. When it finds one (ufw or firewalld), it shows the command that lets others in. An administrator types it into a terminal.

With **GeoDaCat Client** installed, other Windows computers can open folders in their own Explorer. They can download it from the catalogue. Computers with Linux need GeoDaCat itself for this, installed from its `.deb` or `.rpm`.

## Backups

GeoDaCat copies its catalogue every day, and before each update. **⋮ → Settings → Backups** changes the schedule or the folder, makes a copy now, or brings an older one back. Your data files are not part of the backup.

If the file of the catalogue is ever damaged, for example after a power cut, GeoDaCat says so when it starts and lists the backups it can go back to. The damaged file is kept in a folder beside the catalogue. The next scan finds what is new since the backup.

## Beginning again with an empty catalogue

**⋮ → Settings → Erase the catalogue** removes everything GeoDaCat knows. Only the computer that GeoDaCat runs on can do this, and only after you type a word to confirm. To take out a single folder, use **Remove…** in its menu under **Sources** instead.

| What is erased | What stays |
|---|---|
| All sources, with the details, places and previews of their datasets | Your data files. GeoDaCat never changes or deletes them |
| Your titles, descriptions, tags, projects, saved searches, words for themes and maps | Maps, pictures and lists that you have exported |
| Passwords and keys of databases and web services | The settings of GeoDaCat, for example for backups and other computers |

Think of this before you do it:

- **“Undo” does not bring the catalogue back.** Only a backup can, so GeoDaCat offers to make one first. It stays until you delete it. After going back to it, you type the passwords of databases and services again.
- **Everybody loses it.** Other computers, QGIS and programs that ask the catalogue through STAC find nothing until you add folders again.
- **Reading everything anew takes time,** for a large collection many hours.
- **“Delete all backups as well” is final.** It also removes damaged catalogues that were put aside. Use it when you hand the computer on, for example. The file `server.log` may still name files; it is in the folder given under [Privacy and problems](#privacy-and-problems).

Scans, copies and exports that are running are ended. When a drive does not answer, GeoDaCat waits up to a minute and then erases nothing. The same holds when the backups are to go too and their folder cannot be reached. If the power fails in the middle, you find either the old catalogue or an empty one.

## Light and dark

**⋮ → Settings → Appearance** changes between light and dark, or follows your computer. Images are easier to judge against a dark frame.

## Keyboard

| Key | What it does |
|---|---|
| `F1` | This guide |
| `Ctrl+K` | Go to the search box |
| `Ctrl+,` | Settings |
| `Ctrl+B` | Close or open the left side |
| `Ctrl+I` | Close or open the details |
| `↑` `↓` | Move through the list |
| `Space` | Pick the dataset |
| `Ctrl+A` | Pick all results |
| `Esc` | Pick nothing, close a dialog, stop drawing |

## Formats

| What you get | Formats |
|---|---|
| Everything | Sentinel-1 GRD, Sentinel-2, Landsat, HLS, GeoPackage, Shapefile, File Geodatabase, GeoJSON, FlatGeobuf, GeoParquet, KML, GML, GPX, CSV with coordinates, MapInfo, DXF, GeoTIFF, JPEG 2000, NetCDF, HDF, GRIB, VRT, ASCII and Esri grids, Erdas Imagine, MBTiles, PMTiles, LAS, LAZ, COPC, OBJ, PLY, STL, glTF, 3D Tiles, CityJSON, PostGIS |
| Part of it | DWG, IFC, E57, projects of QGIS and ArcGIS |
| On Windows, with QGIS installed | ECW, MrSID |

## Privacy and problems

- Your data never leaves your network. Backgrounds and [web services](#web-services) are loaded from the internet, and their servers learn which area you look at. The background **Offline** needs no internet.
- **A file is unreadable:** the source shows how many files need attention. Click the number to see why, or to [dismiss](#files-that-need-attention) it.
- **Is there a newer version?** **⋮ → Settings → Updates** looks for one when you ask, or once a day if you switch that on. It asks only github.com and says nothing about you or your data.
- **After an update** an open window offers to show the new version. If it looks wrong, press `F5`.
- **GeoDaCat does not start:** the file `server.log` says why. It is in the folder `logs` in [the folder of GeoDaCat](#where-geodacat-keeps-its-files).
- **⋮ → About GeoDaCat** checks that all parts work on this computer.
- **Removing GeoDaCat:** use the list of apps in Windows. It asks whether to delete the catalogue too, with your tags, projects, maps and the passwords of databases. On Linux, remove the package `geodacat`; the catalogue stays until you delete its folder. Your data stays in any case.

### Where GeoDaCat keeps its files

| System | Folder |
|---|---|
| Windows | `%LOCALAPPDATA%\GeoDaCat` |
| Linux | `~/.local/share/GeoDaCat` |

The catalogue, the previews, the settings, the daily backups and the logs are there, unless you chose another folder for the backups or moved the catalogue.

**⋮ → Settings → Catalogue** shows the folder, opens it, and says how large each part is. **Check the catalogue** reads the whole database and looks for faults.

### Moving the catalogue

**Move the catalogue…** on the same page puts it into another folder of this computer, for example on a larger drive. GeoDaCat first says whether the folder is suitable and what to look out for. Then it copies everything, checks the copy, and only then deletes the old catalogue. If something goes wrong or the power fails, the old one stays in use. Logs, the example island and a small note with the new folder stay in the usual place.

| Place | Possible? | Why |
|---|---|---|
| Another folder or drive of this computer | Yes | |
| External drive | Yes, with care | Quit GeoDaCat before you unplug it. While the drive is away, GeoDaCat waits for it and shows nothing |
| Drive formatted as FAT or exFAT | Yes, with care | A power cut damages files there more easily, and anybody can read them |
| Network drive or NAS | No | The database can be damaged there. Backups can lie there |
| Folder of OneDrive, Dropbox, Nextcloud and the like | No | They copy the database while it changes. Backups can lie there |
| A folder that you added to GeoDaCat | No | GeoDaCat never writes into your data |

- **Never move, rename or synchronise the folder by hand.** Use the settings instead.
- **Keep backups on another drive.** Those beside the catalogue move with it, and one broken drive would take both. **⋮ → Settings → Backups** changes their folder.
- **The drive has another letter now?** GeoDaCat says that the catalogue cannot be reached. Choose **It is somewhere else now…** and the folder that holds `catalogue.sqlite`.
- **The drive is lost?** Choose **Begin with an empty catalogue**, then bring back a backup from another drive under **Settings → Backups**.
- **There is another catalogue in the folder you chose?** GeoDaCat offers to use that one instead. Both stay as they are.

### Passwords

Windows keeps passwords in its Credential Manager, encrypted for your account. On Linux the keyring of your desktop does it (GNOME Keyring, KWallet). A computer without a keyring, such as a server, keeps them in a file that only you can read, but that is not encrypted. GeoDaCat says so before you type a password.

## GeoDaCat on Linux

GeoDaCat needs a system from about 2020 or newer, with a processor by Intel or AMD, or a 64-bit ARM processor.

### Installing

Download the file that fits from the [releases](https://github.com/joaofgoncalves/GeoDaCat/releases): names with `amd64` or `x86_64` are for Intel and AMD, those with `arm64` or `aarch64` for ARM.

| System | File | How |
|---|---|---|
| Ubuntu, Debian, Mint, Raspberry Pi OS (64-bit) | `.deb` | Double-click it, or `sudo apt install ./geodacat_….deb` |
| Fedora, Red Hat, openSUSE | `.rpm` | Double-click it, or `sudo dnf install ./geodacat-….rpm` (openSUSE: `sudo zypper install`) |
| Others, or without administrator rights | `.AppImage` | Allow the file to run (in its properties, or `chmod +x`), then double-click it |

Install a newer version in the same way. GeoDaCat ends by itself before that. Your catalogue stays.

### The window

GeoDaCat opens in your browser. Chrome, Chromium, Edge, Brave and Vivaldi show it as a window of its own. With Firefox it is a tab like any other.

Many desktops show the icon of GeoDaCat near the clock. GNOME does so only with an extension. You need no icon, though: **Quit GeoDaCat** is also in the menu **⋮**, and in the menu of the program's icon (right-click). **⋮ → Settings → Start and quit** sets whether GeoDaCat starts when you sign in.

### A question about a new keyring

At the first start, your desktop may ask you to choose a password for a new keyring. That is your browser, not GeoDaCat: Chromium and its relatives keep passwords of websites in it, and ask when they are used for the first time, as on a new Raspberry Pi.

- **Choose a password** that you remember. The desktop asks for it again whenever the keyring is locked, for example after a start without signing in.
- **With an empty password** it does not ask again, but what is kept there is not encrypted.
- **You can cancel.** GeoDaCat works without a keyring, but the browser may ask again.

GeoDaCat itself uses the keyring only when you save a password for a web service or a database.

### What is different

- ECW and MrSID cannot be read.
- Maps use free fonts that are as wide as those of Windows. A map from a Windows computer keeps its line breaks. For Chinese, Japanese, Korean or Indian scripts, install fonts of your system, such as `fonts-noto-cjk`. Letters that no font has are shown as boxes.
- Files whose names differ only in capital letters are different files, as in Linux itself.
- Links to other folders are not followed. Add those folders themselves.

### On a server without a screen

Start `geodacat --background`. It says at which address it can be reached. From your own computer, open a tunnel with `ssh -L 8737:127.0.0.1:8737 SERVER`, then open `http://127.0.0.1:8737` in the browser. Only you and the administrator of the server are let in, not its other users.

To have it running always:

```
systemctl --user enable --now geodacat
sudo loginctl enable-linger $USER
```
