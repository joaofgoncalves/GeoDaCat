# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-21, by Codex.

## Where things stand

- **Done:** M0 to M16, version 0.16.0. The [map composer](map-composer.md) now supports raster and vector styles, automatic first looks, labels and editable legends. Maps saved by 0.15 still open.
- **Checked:** All 12 checks passed. Built `dist\GeoDaCat-0.16.0-setup.exe` and tested an isolated copy. The maintainer has yet to try the composer. See the [M16 handover](../plan/M16.md#handover-notes) for the visual checks and sampling limits.
- **Next:** M17-07 on `milestone/M17`. Linked comparison and locator verified. Next coordinate grids and release checks.

## How the maintainer likes to work

- Whole milestones without questions in between. Ask only what cannot be found out or decided sensibly.
- Commit after each card, on the branch of the milestone. Move `main` forward (`git fetch . milestone/M17:main`) when a milestone is finished and all checks pass.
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
