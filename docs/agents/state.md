# State of the work

Read this first when you take over. Keep it short and true: change it at the end of every card.

**Last change:** 2026-12-23, by Claude.

## Where things stand

- **Done:** M0 to M28, version 1.1.1. M28 shows where the catalogue lies, how large it is and whether it is sound, and moves it to another folder ([ADR 24](../adr/0024-moving-the-catalogue.md), [handover](../plan/M28.md#handover-notes)). M27 brings GeoDaCat to Linux: `.deb`, `.rpm` and AppImage for Intel/AMD and ARM ([ADR 23](../adr/0023-linux.md), [handover](../plan/M27.md#handover-notes)). 1.0.7 closes the weaknesses that two reviews found before the code became public, and can erase the whole catalogue ([both](../plan/M26.md#afterwards-107-before-the-code-became-public)). M26 brings the search by day with a calendar, dates that are read more exactly and can be corrected to the day, a directory of 1,170 web services (DGT and Copernicus as completely as they could be found, other institutions chosen), adding several at once, and ArcGIS servers without WMS. 1.0.0 was installed at the maintainer's; 1.0.1 to 1.0.6 are packed in `dist/`.
- **Checked:** all checks (about 1,120 server tests, 84 browser tests) on Windows and on Linux with both processors, the installer test, the packages in containers of eleven systems and the AppImage on a twelfth, the times for searching among 100,000 datasets, and every address of the directory. Not tried: a real Linux desktop, a real NAS and one with a password, the own window on a screen with another scale or on Windows 10, real services with a password, a touch screen, real point clouds of more than 100 million points, E57 (no preview yet), a screen reader, printing. See the handovers of [M24](../plan/M24.md#handover-notes), [M25](../plan/M25.md#handover-notes), [M26](../plan/M26.md#handover-notes) and [M27](../plan/M27.md#handover-notes).
- **Not pushed yet:** everything after `e8b57f4`, that is the correction of lost messages (`task/lost-messages`) and M28 (`milestone/M28`). 1.1.1 was checked on this computer, on Windows and in Ubuntu, but not by GitHub: no ARM, no packages for Linux.
- **Next:** the maintainer tries 1.1.1, somebody tries it on a real Linux desktop, and the maintainer makes the [trial with people new to GIS](../plan/M20-trial.md). What blocks them comes first. Nothing else is planned; "Later, not planned" in [M20](../plan/M20.md), "Ideas for later" in [M23](../plan/M23.md) and "After 1.0" in the [roadmap](../plan/ROADMAP.md) hold ideas.
- **Public since 2026-12-23:** https://github.com/joaofgoncalves/GeoDaCat. `main` holds all milestones. Before the first push, the e-mail address of the maintainer was taken out of all commits, so numbers of commits from before that day are not valid any more. GitHub repeats all checks after each push to `main` (about half an hour, on Windows and on Linux with both processors): look there afterwards.

## How the maintainer likes to work

- Whole milestones without questions in between. Ask only what cannot be found out or decided sensibly.
- Commit after each card, on the branch of the milestone. Move `main` forward (`git fetch . milestone/M28:main`) when a milestone is finished and all checks pass. Push only when the maintainer asks for it.
- At the end a short message in plain words: what is new, what to try, what was not tested.
- The interface should look professional and stay simple. People who do not know GIS are the measure.

## What waits for the maintainer

- The first public release, 1.1.0, is at GitHub since 2026-12-23, still with the mark "Pre-release". As long as it has that mark, installed programs say that there is no newer version. Only the maintainer decides when it goes.
- Signing through SignPath ([releases](releases.md)).
- Trials with real data that were never made: Sentinel and Landsat products, a PostGIS server, ECW and MrSID, drawings from ArcGIS, AutoCAD and BIM programs, a second computer on the network ([M5](../plan/M5.md)).

## Decisions about the composer

Made by the maintainer on 2026-12-20:

- Page in the middle, layers on the left, settings on the right.
- Basemaps first: streets, light grey, dark; satellite; relief. Own services later.
- Early extras: two to four maps on a page, QGIS styles, map series, notes on the map.
- Main use: figures for papers and reports.

Assumed, because the question stayed open: others on the network may make and export maps; the switch "Allow changes only from this computer" limits them to viewing and exporting saved ones.
