# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-22, by Claude.

## Where things stand

- **Done:** M0 to M22, version 1.0.0. M22 brought maps in projects and a review of the whole program with repairs.
- **Checked:** All 12 checks of `check-full` passed. `dist\GeoDaCat-1.0.0-setup.exe` was built, and a twin of it installed, tried, updated while running and removed in isolation. Basemap terms were read on 2026-12-22 ([ADR 16](../adr/0016-basemaps-for-print.md)). Not tried: real point clouds of more than 100 million points, E57 (no preview yet), a screen reader, printing. See the [handover of M22](../plan/M22.md#handover-notes).
- **Next:** the maintainer tries 1.0.0 and makes the [trial with people new to GIS](../plan/M20-trial.md). What blocks them comes first. Nothing else is planned; "Later, not planned" in [M20](../plan/M20.md) and "After 1.0" in the [roadmap](../plan/ROADMAP.md) hold ideas.

## How the maintainer likes to work

- Whole milestones without questions in between. Ask only what cannot be found out or decided sensibly.
- Commit after each card, on the branch of the milestone. Move `main` forward (`git fetch . milestone/M22:main`) when a milestone is finished and all checks pass.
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
