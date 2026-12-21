# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-21, by Codex.

## Where things stand

- **Done:** M0 to M19 plus the 0.19.1 composer usability patch. Both side panels resize and the Maps list and editor share 14 step-by-step recipes under Map help. The [composer](map-composer.md) still uses document version 1.
- **Checked:** All 12 checks passed, including both Edge looks with axe. Built and tested `dist\GeoDaCat-0.19.1-setup.exe` in isolation. See the [M19 handover](../plan/M19.md#handover-notes) for visual checks and remaining trials. Check basemap terms before each release.
- **Next:** M20, polish. Start `milestone/M20` from `main` including the 0.19.1 patch. Raise the app version first.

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
