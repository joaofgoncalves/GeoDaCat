# 24. The catalogue can lie somewhere else

**Status:** accepted, 2026-12-23, at the maintainer's request

The catalogue may be moved out of the usual folder, for example because the drive of the system is small. The folder of GeoDaCat itself (`Settings.data_dir`) never moves: it holds the logs, what the launcher writes, the example island, and a note with the place of the catalogue (`catalogue folder.txt`). Without a note, the catalogue lies beside it, as before.

**Why a note and no setting:** the settings are in the catalogue, so they cannot say where it is. The launcher, the lock against a second copy and the logs need a place that is always there.

**Rules**

- Only `place.py` reads and writes the note, and always in one step. Ask `Settings.catalogue_dir` or `catalogue.path.parent` for the folder of the catalogue, never `data_dir`.
- What belongs to a catalogue is listed in `backup/moving.py` (`parts_of`). Whatever is kept beside `catalogue.sqlite` must be named there, or it stays behind.
- A move copies, compares, checks, switches, opens, and only then deletes. Until the switch the old catalogue is the one in use.
- A catalogue that the note leads to is never made anew when it is not there. The drive may be unplugged.
- A folder is refused when SQLite is not safe there (network, cloud), when it is scanned, or when something else lies in it. What is only a risk is a warning, and the user decides.
- A scan passes by every folder that holds a catalogue of GeoDaCat.
