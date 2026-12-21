# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-21, by Codex.

## Where things stand

- **Done:** M0 to M17, version 0.17.0. The [map composer](map-composer.md) has page templates, linked comparisons, insets, grids, text, logos, private fonts and separate locks for navigation, layout and layers. Mixed vector and raster layers share one drawing order. Saved maps keep document version 1.
- **Checked:** All 12 checks passed, including 40 Edge tests. Built `dist\GeoDaCat-0.17.0-setup.exe` and tested an isolated copy. See the [M17 handover](../plan/M17.md#handover-notes) for the visual checks and remaining limits.
- **Next:** M18, [Basemaps and export](../plan/M18.md). Branch from M17, raise the application version to 0.18.0 first and review ADR 16 and service terms.

## How the maintainer likes to work

- Whole milestones without questions in between. Ask only what cannot be found out or decided sensibly.
- Commit after each card, on the branch of the milestone. Move `main` forward (`git fetch . milestone/M18:main`) when a milestone is finished and all checks pass.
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
