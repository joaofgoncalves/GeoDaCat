# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-20, by Claude.

## Where things stand

- **Done:** M0 to M14, version 0.14.0. `main` stands at the end of M14. The maintainer has tested 0.5.0 and has 0.14.0 as an installer.
- **In progress:** M15, the first milestone of the [map composer](map-composer.md), on the branch `milestone/M15`. M15-01 to M15-04 are done: drawing engine ([ADR 14](../adr/0014-one-drawing-engine.md)), document and saving ([ADR 15](../adr/0015-maps-are-documents.md)), preparing layers, and frames with scale bar, north arrow and texts. The server can draw a page; users see nothing of it yet.
- **Next cards:** M15-05 (export of PNG and PDF) and M15-06 (the composer window) in [M15](../plan/M15.md). They touch different files and can be done at the same time.

## How the maintainer likes to work

- Whole milestones without questions in between. Ask only what cannot be found out or decided sensibly.
- Commit after each card, on the branch of the milestone. Move `main` forward (`git fetch . milestone/M15:main`) when a milestone is finished and all checks pass.
- At the end a short message in plain words: what is new, what to try, what was not tested.
- The interface should look professional and stay simple. People who do not know GIS are the measure.

## What waits for the maintainer

- A public repository on GitHub. Nothing is pushed before its address is known; then it goes into `REPOSITORY` in `server/geodacat/updates.py`.
- Signing through SignPath ([releases](releases.md)).
- Trials with real data that were never made: Sentinel and Landsat products, a PostGIS server, ECW and MrSID, drawings from ArcGIS, AutoCAD and BIM programs, a second computer on the network ([M5](../plan/M5.md)).

## Decisions about the composer

Made by the maintainer on 2026-12-20:

- Page in the middle, layers on the left, settings on the right.
- Basemaps first: streets, light grey, dark; satellite; relief. Own services later.
- Early extras: two to four maps on a page, QGIS styles, map series, notes on the map.
- Main use: figures for papers and reports.

Assumed, because the question stayed open: others on the network may make and export maps; the switch "Allow changes only from this computer" limits them to viewing and exporting saved ones.
