# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-21, by Claude.

## Where things stand

- **Done:** M0 to M21, version 0.21.0. M21 brought point cloud previews without gaps and themes with reasons, both asked for after trying 0.20.
- **Checked:** All 12 checks of `check-full` passed. `dist\GeoDaCat-0.21.0-setup.exe` was installed, tried and removed in isolation. Not tried: real point clouds of more than 100 million points, E57 (no preview yet), a screen reader, printing. See the handovers of [M20](../plan/M20.md#handover-notes) and [M21](../plan/M21.md#handover-notes). Check basemap terms before each release.
- **Next:** the maintainer tries 0.21.0 with real point clouds and themes, and makes the [trial with people new to GIS](../plan/M20-trial.md). What blocks them comes first, then version 1.0. Nothing else is planned; "Later, not planned" in [M20](../plan/M20.md) holds ideas.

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
