# Instructions for coding agents

GeoDaCat is a local catalogue for geospatial data on Windows and Linux. It crawls folders, records metadata, footprints and previews, and makes them searchable by text and map.

This file is the single set of instructions for every agent (Claude, Codex, others). `CLAUDE.md` only imports it. Put new rules here, not in tool-specific files.

## Read before you start

1. `docs/agents/state.md`: where the work stands, what comes next, how the maintainer likes to work.
2. `docs/SPEC.md`: what the product must do.
3. `docs/plan/ROADMAP.md` and the card for your task in `docs/plan/M*.md`.
4. `docs/adr/`: settled decisions. Do not reopen one without the maintainer.
5. For the map composer (M15 to M20): `docs/agents/map-composer.md`.

## Rules the code must always keep

1. **Never write inside a crawled folder.** Open data only through `extract/reader.py`, which knows the ways GDAL writes side files. Reader processes have no write access on local drives (ADR 9), but on network drives of Windows, and on old Linux kernels, our own care is the only protection.
2. **One bad file never stops a scan.** Formats are read in worker processes with a time limit, never in the server process.
3. **Unreachable is "offline", not "deleted".** Never mark entries missing when the source root cannot be read.
4. **Do not open cloud-only files** (OneDrive placeholders). Opening downloads them.
5. **Scanned facts and user edits are stored apart.** A rescan never overwrites a user edit.
6. **Listen on 127.0.0.1 unless network access is switched on**, and check `Host` and `Origin` on every request. `api/security.py` decides who may do what (ADR 12). What only the host may do needs `Depends(host_only)`.

## The maintainer's computer

You work on a computer that is in use. These limits hold even when a test would be easier without them.

1. **Leave the installed GeoDaCat alone:** its process, port 8737 and its data in `%LOCALAPPDATA%\GeoDaCat`. Stop only programs that you started yourself.
2. **Use invented data** (`scripts/demo_data.py`, `scripts/demo_scenes.py`, `server/tests/fixtures.py`). Do not scan or open the maintainer's own folders or cloud drives unless asked to.
3. **What leaves the computer is public at once.** The repository is https://github.com/joaofgoncalves/GeoDaCat. Push, tag, release or upload only when the maintainer asks for it. No names, e-mail addresses or paths of real people in code, commits or requests. Commits carry the private address that GitHub gives an account (`git config user.email` shows it), never a real one. The exceptions are the makers in the About window, the AI declaration and the address of the repository.
4. **Do not change Windows:** no firewall rules, no answers to questions for administrator rights, no listening on real network addresses.
5. **QGIS** may be started only with a profile folder of its own (`--profiles-path`).

## Commands

| Command | Use |
|---|---|
| `pixi run check` | Lint, types, quick tests and contract check for all parts. Must pass before every commit |
| `pixi run check-full` | Adds the browser test in Edge. Run before opening a pull request |
| `pixi run dev` | Server with reload on http://127.0.0.1:8747, data in `.dev-data/`. The installed program uses 8737 |
| `pixi run python -m geodacat scan FOLDER --data-dir .dev-data` | Adds or updates a folder in the development catalogue; `list` shows it |
| `pixi run python scripts/demo_data.py FOLDER` | Makes a small folder of invented data for trying things |
| `GEODACAT_TEST_POSTGRES=FOLDER` before the tests | Also runs the tests that need PostgreSQL, with the programs in that folder (conda-forge package `postgresql`) |
| `pixi run python scripts/check_services.py` | Asks every service of the directory whether it still answers. Needs the internet |
| `pixi run python scripts/measure.py` | Times searches on an invented catalogue of 100,000 datasets against the targets |
| `pixi run python scripts/measure_maps.py` | Times drawing and exporting maps, and their memory, against the targets |
| `pixi run python scripts/e2e_server.py build/try 8748` | Server for trying things by hand, with a visitor from "another computer" at `127.0.0.2` |
| `pixi run web-dev` | Web interface with live reload, proxied to the server above |
| `pixi run contract` | Regenerates `docs/openapi.json` and the TypeScript types |
| `pixi run package` | Builds the installer into `dist/`; on Linux the `.deb`, the `.rpm` and the AppImage |
| `pixi run package-test` | Installs, starts, checks and uninstalls that installer; on Linux tries the AppImage |
| `GEODACAT_BROWSER=firefox` before the browser tests | Another browser: `msedge` (usual on Windows), `chromium` (usual on Linux) or `firefox` |
| `GEODACAT_SLOW=500` before the browser tests | Every answer of the server comes half a second late. Shows what works only on a fast computer; run it before a release |

Checks run side by side already, in two to five minutes. Do not start two full runs at once, and do not change code of the server while its tests run: reader processes load it anew. While working, run only the tests of your part: `pixi run pytest server/tests/composer -n 4`, `npx vitest run src/composer` or `npx playwright test composer` in `web/` (after `pixi run web-build`, because browser tests use the built pages). When you pipe the output of a check, use `set -o pipefail`, or a failure goes unnoticed.

Some tests start reader processes with lowered rights, local servers and Edge. If they fail only inside the sandbox of your tool, ask for permission to run them outside it instead of changing them.

## Layout

| Folder | Content | Language |
|---|---|---|
| `server/geodacat/` | API, catalogue, crawler, extractors | Python 3.13 |
| `web/` | Interface | TypeScript, React |
| `native/` | `GeoDaCat.exe`: tray, launcher and window (`internal/window/`). `native/client/`: `GeoDaCat Client.exe` for other computers, `geodacat://` links | Go |
| `packaging/` | Installer. `packaging/linux/`: packages for Linux and their test | PowerShell, Inno Setup; Python, nfpm |
| `scripts/` | Development helpers | Python |

## Contracts between parts

- **Two systems (ADR 23):** what only one system has lies in a module that ends in `_windows` or `_linux`, imported behind `sys.platform`; Go does it with file names. The checks look at the types for both, but tests run only on the system you use: GitHub runs them on Windows, Linux and Linux on ARM. Never compare paths with `.lower()`: ask `paths.py`. Words that differ lie in `systems` in `en.ts`, and tests say `on_windows` or `on_linux` (`fixtures.py`). A program that we start on Linux gets `desktop_linux.environment()`, or our libraries break it.
- **Which system this is:** `geodacat/__init__.py` keeps Python 3.13 on Windows from asking Windows in a second thread, because that crashes on a busy computer. So a process of ours imports `geodacat` before `shapely` or whatever else asks `platform`.
- **Drives on Linux:** `mounts.py` knows what lies on another computer without asking it. Ask such a folder only through `paths.answers`, because a dead drive holds whoever asks. A source keeps the drive it was on (`source.drives`), so that an empty folder in its place counts as offline.
- **API:** FastAPI models are the source. After changing them run `pixi run contract` and commit the generated files. Never edit `docs/openapi.json` or `web/src/api/schema.d.ts` by hand.
- **Formats:** `server/geodacat/formats.py` lists them for crawler, readers and interface. A format that GDAL reads needs one line there and a fixture in `server/tests/fixtures.py`. Others get a file in `server/geodacat/extract/` that returns the same `Dataset`.
- **Satellite products:** `scenes.py` knows their names, which files make one scene and what the bands are, without opening anything. `extract/scenes.py` opens them as one raster. A new product needs a rule in `RULES`, perhaps a pattern in `GROUPS`, and a case in `test_scenes.py`.
- **Point clouds:** `extract/points.py` reads LAS, LAZ and COPC in independent pieces, the same share of each, and says when that was not possible (`Points.even`). Never read a few long runs: neighbours in a file are neighbours on the ground. `preview/cloud.py` chooses the view and draws the looks. Raise `CLOUDS` in `crawl/jobs.py` when either gets better, so that old previews are made again.
- **3D models:** `extract/solids.py` chooses the reader. OBJ and STL written as text are read in blocks of numbers (`wavefront.py`, `stereo.py`); what these do not understand goes to `trimesh`, which may open files that a model names only through `named.Beside`: a name can lead to a stranger's server, where Windows would sign in. `preview/solid.py` spreads points by how large a triangle looks to the viewer.
- **What is not map data** is one SQL expression, `ASIDE` in `organise/edits.py`: the user's word first, else the guess. Never test for pictures or models anywhere else; ask for `dataset.aside` through it.
- **Dismissed problems:** `crawl/troubles.py` decides what still needs attention. A dismissal holds for the state and signature the file had, so a changed file comes back by itself.
- **How many files at once:** `crawl/pace.py` holds the setting, `Crawler.employ` hires and dismisses workers while a scan runs. A reader that somebody waits for is made with `in_front=True`; the others get no time while the computer is busy. Work that may need a gigabyte belongs behind `LARGE_WORK` in `crawl/jobs.py`.
- **Other computers:** only `network/neighbours.py` asks about computers and shares, and only when somebody opens "Network". It never asks for a password: Windows does, in Explorer. `scripts/e2e_server.py` invents a network, so tests never ask the real one.
- **What libraries say** goes through `extract/clean.py` before it leaves a reader: text that can be read, no numbers that JSON does not know. `extract/offline.py` keeps GDAL from asking the internet because a file says so. A process that uses GDAL calls `libraries.use_own_files()` first, or it finds no coordinate systems when the program lies in a folder such as `C:\Users\José`.
- **Around the antimeridian:** ask `geometry.around` for the extent of several shapes or parts. West is greater than east when they lie on both sides of it, in the API too. `composer/prepare.py` (`windows`) reads such data in two parts.
- **Themes:** the words are in `catalog/themes.toml`, the rules in `catalog/themes.py` (ADR 18). Add words that hold for everybody, in any language, and put those with several meanings under `weak`. Words of one country, agency or project belong to the users, who add them in the program. Raise `VERSION` in `catalog/indexing.py` afterwards.
- **Handing on data:** `export/records.py` says what a list knows about a dataset; each format is one function there. `export/orders.py` runs copies, `extract/handing.py` writes them in a reader process. The STAC API (`api/stac.py`) follows a public standard, so its answers must not change shape.
- **Dates:** when data are from is one text as ISO (ADR 22): `2005-03-14`, `2005-03`, `2005`, a period `2001/2010`, or `2015-06-23/..` for what goes on. `catalog/dates.py` has the rules for names, layers and climate files; numbers only, so they hold in any language, and what may mean two things says only its year. In SQL ask `edits.DATED`, which puts the user's word first. In the web part dates are typed and picked through `ui/DateField.tsx` (`inForm` in windows with a button to save) and shown with `dated` from `format.ts`. Raise `VERSION` in `catalog/indexing.py` when the rules change.
- **Search:** `search/engine.py` answers every question about many datasets from memory (ADR 10). A new filter needs a column in `search/snapshot.py`, a name in `FACETS` and `Choices`, and a label in `en.ts`. Raise `VERSION` in `catalog/indexing.py` when the rules for themes, years or texts change.
- **Map composer:** the document in `composer/model.py` is the contract between server and web (ADR 15). `composer/draw.py` is the only file that knows Cairo (ADR 14); it draws the picture on the screen and every export, so never draw a page element a second time in the browser. Reader processes prepare the layers, the drawing process opens no user data. Addresses and terms of basemaps live in one module (ADR 16). In the web part, `src/map/` is the search map and `src/composer/` the composer. Only `composer/saving.ts` saves a map: it tries again, and brings the changes of two windows together.
- **Staying fresh:** `crawl/scan.py` compares a listing with the catalogue, `crawl/moves.py` recognises moved files (ADR 11), `crawl/schedule.py` says when a source is due. Never mark or remove entries anywhere else; the exception is `repair/`, on the user's word. `organise/work.py` says whether somebody has worked with an entry, which then must not go without a word.
- **Fonts of maps:** `fonts.py` says which free font stands in for one of Windows. They lie in `composer/fonts/standins/`, are used on Linux only and stay out of the Windows installer.
- **What users add** lives in tables of its own (ADR 13). Change them only inside `organise.changes.recorded(...)`, so that it can be undone. A new column there also belongs into `changes.TABLES` and the triggers of a new migration. What the user may read as an explanation is raised as `errors.Refused`. Take numbers of new rows from `changes.new_id`, because SQLite gives those of deleted rows again.
- **Searching for changes of one's own:** `revision.number` counts changes of datasets, `revision.marks` those of tags, projects and texts. A search loads only what is out of date.
- **Databases:** a source whose path starts with `postgresql://` is a PostGIS database. Ask `databases.is_database` before treating a source as a folder, and join paths with `databases.joined`. Passwords live in the Windows Credential Manager (`secrets.py`); `ReaderProcess.ask` adds them to a task. They must never reach the catalogue, a log or an answer.
- **Web services:** a source whose path starts with `wms:`, `wmts:`, `wfs:` and so on is a service (ADR 19), its layers are datasets. Only `online/fetch.py` asks the internet, readers get the answer as a file. Ask `databases.has_files` before treating a source as a folder. Passwords and keys live in the Credential Manager and never reach the catalogue, a log or an answer. Whatever a service names (pictures, legends, next pages) may lie on a stranger's server: ask for it with `Online.access(path, service)`, never with a bare `Access`, so that `online/fetch.py` knows whose secrets these are and keeps services on the internet away from the user's own network. `scripts/demo_services.py` holds invented services, also for trying: `try-with-guest` runs them on port 8758.
- **Pictures that did not come** are asked for again by `web/src/map/again.ts` on the search map, and through `LayerProblem.passing` in finished maps. A fault that may pass must say so. Never call `refreshTiles` of MapLibre with single tiles.
- **The directory of web services** is `online/directory/*.toml` (ADR 21), one file for each institution. A new service is one entry; `test_directory.py` says what is missing. Nobody is asked before somebody adds a service. `scripts/check_services.py` tries all addresses, politely, and lists what changed: run it before a release. It needs the internet and about ten minutes, so it is not part of the checks.
- **Backgrounds of the catalogue map** come from `GET /api/basemaps`, so that addresses and terms stay in one module (ADR 16).
- **Moving a map on the page:** `Frame.places` in `composer/frames.py` sends a net of places with each picture. `web/src/composer/page/ground.ts` moves the last picture with it, exactly, in any projection. `steering.ts` keeps a movement out of the document until it ends, so one gesture is one step for Undo.
- **The own window** (ADR 20) is a process of its own, `GeoDaCat.exe --window ADDRESS`. It gives the page three buttons in the corner and a message with their width; the page answers with its colours (`web/src/window/own.ts`). The page must work without it, because other computers use a browser. To look at it, build with `go build -ldflags '-H=windowsgui'`, set `GEODACAT_DATA_DIR` to a folder of yours and open the address of the test server. `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333` lets Playwright steer it.
- **Look:** heights, corners, text sizes and the arrow of lists have names at the top of `web/src/theme.css` (`docs/plan/M24.md`, "Design of M24-04"). Use them instead of new numbers. Class names are shared by the whole interface, so search for a name before giving it to something else.
- **What the page may load** is in `POLICY` in `api/security.py`. Every browser test fails when something is blocked. Do not loosen it for a library; look for another one.
- **A question that looks at a path or a server of the caller's choice is a `POST`,** also when it changes nothing. Windows signs in to servers just by looking, and any page can cause a `GET`.
- **Explorer gets only computers and drives to open,** everything else to select: it runs programs that it is given.
- **Settings** of the program are pages in `web/src/settings/SettingsDialog.tsx`. What one sets once belongs there, not in the menu. Any place can open a page of it with `openSettings("themes")` from `settings/open.ts`.
- **The example island** (`server/geodacat/example/`) is what people without data of their own try first. It must stay invented, small and quick to make, and show what the program can do. The installer's pictures use its contour lines.
- **The AI declaration** is `aidecl.json` ([aidecl.org](https://aidecl.org/)). The About window reads it and the installer carries it. See `docs/agents/releases.md` for keeping it true.
- **The icon** is `web/public/icon.svg`, and `icon-small.svg` up to 24 pixels (title bar, tab, tray), where fine lines blur. Change both, then run `python scripts/make_icons.py`; the pictures of the installer are drawn from it when packing.
- **Trying network access:** `scripts/e2e_server.py` treats visitors of `127.0.0.2` as another computer, so nothing has to be opened to the real network. Tests must never listen on a real address or ask Windows for rights.
- **Erasing the catalogue** is `Backups.erase` with `backup/erasing.py`. Whatever GeoDaCat keeps about data outside of `catalogue.sqlite` must also go in `erasing.finish`, which the next start repeats after a power cut. Nothing may write afterwards: `Services.pause` says whether every scan has ended.
- **Where the catalogue lies** (ADR 24): the folder of GeoDaCat (`Settings.data_dir`) never moves, but the catalogue may lie elsewhere. Ask `catalogue.path.parent` or `Settings.catalogue_dir` for its folder, never `data_dir`. Whatever is new beside `catalogue.sqlite` must be named in `parts_of` in `backup/moving.py`, or it stays behind when somebody moves the catalogue. Nothing may make an empty catalogue where the note in `place.py` leads: the drive may be unplugged.
- **A damaged catalogue:** the server still starts, but only `api/rescue.py` can help: it offers backups. The damaged file is put aside, never deleted.
- **Database:** change the schema only through a new numbered migration. Never edit a migration that has been released.

## How to work

- One task card, one branch (`task/M1-03-short-name`), one pull request. Change only the files the card allows; if you need others, say so in the card first.
- Set the card's status and owner when you start. When you stop, fill in its handover notes: what is done, what is left, what surprised you. Then bring `docs/agents/state.md` up to date.
- Raise the version as the first step of a milestone (three files, see `docs/agents/releases.md`; then `pixi run contract`). `pixi run package` overwrites an installer of the same number in `dist/`, and that may be the one the maintainer uses.
- One agent may take a whole milestone on one branch (`milestone/M15`), with a commit for each card. Two agents at the same time need cards that share no files.
- Add a test with each behaviour change. Test fixtures are generated by code and stay small. Never commit real datasets or paths from someone's computer.
- A new dependency needs a reason in the pull request and a licence compatible with Apache-2.0. The installer as a whole is under GPL-3.0 (ADR 7); `scripts/third_party.py` stops the build on parts that do not fit.
- Record a decision that others must follow as a short file in `docs/adr/`.
- What users should know goes into `docs/guide.md`, which the program shows with F1.
- Interface text goes in `web/src/i18n/en.ts`, in plain English.
- Write code and comments in English. Comment only what the code cannot show.
