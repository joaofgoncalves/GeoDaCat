# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-21, by Codex.

## Where things stand

- **Done:** M0 to M19, version 0.19.0. The [map composer](map-composer.md) imports simple QGIS styles, exports map series, anchors notes to geographic coordinates, and saves layouts and per-dataset styles. Saved maps keep document version 1. Migration 0012 records the reusable settings with catalogue undo.
- **Checked:** All 12 checks passed. Built `dist\GeoDaCat-0.19.0-setup.exe` and tested an isolated copy. See the [M19 handover](../plan/M19.md#handover-notes) for the visual and QGIS comparisons and outstanding trials. Check basemap terms before each release.
- **Next:** M20, polish. Start `milestone/M20` from `milestone/M19` and raise the app version first.

## How the maintainer likes to work

- Whole milestones without questions in between. Ask only what cannot be found out or decided sensibly.
- Commit after each card, on the branch of the milestone. Move `main` forward (`git fetch . milestone/M20:main`) when a milestone is finished and all checks pass.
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
