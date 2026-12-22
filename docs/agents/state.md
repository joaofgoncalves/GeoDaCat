# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-22, by Claude.

## Where things stand

- **Done:** M0 to M24 except the icon, version 1.0.2. M24 brought a window of its own, calmer details, one Add button, a Settings window, a first page with three ways to begin, an invented island to try, and one scale for controls and texts. The maintainer has 1.0.0 installed; 1.0.1 and 1.0.2 are packed in `dist/`.
- **Checked:** all twelve checks (852 server tests, 69 browser tests), the installer test with the own window, web services and the example island, and the times for searching and drawing. Not tried: the own window on a screen with another scale or on Windows 10, real services with a password, a touch screen, real point clouds of more than 100 million points, E57 (no preview yet), a screen reader, printing. See the handovers of [M23](../plan/M23.md#handover-notes) and [M24](../plan/M24.md#handover-notes).
- **Next:** the maintainer chooses the icon (card M24-05), tries 1.0.2 and makes the [trial with people new to GIS](../plan/M20-trial.md). What blocks them comes first. Nothing else is planned; "Later, not planned" in [M20](../plan/M20.md), "Ideas for later" in [M23](../plan/M23.md) and "After 1.0" in the [roadmap](../plan/ROADMAP.md) hold ideas.

## How the maintainer likes to work

- Whole milestones without questions in between. Ask only what cannot be found out or decided sensibly.
- Commit after each card, on the branch of the milestone. Move `main` forward (`git fetch . milestone/M24:main`) when a milestone is finished and all checks pass.
- At the end a short message in plain words: what is new, what to try, what was not tested.
- The interface should look professional and stay simple. People who do not know GIS are the measure.

## What waits for the maintainer

- The icon: three drafts were shown, see [M24](../plan/M24.md#handover-notes).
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
