import json
import math
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing, suppress
from pathlib import Path
from threading import Event, Timer
from typing import Any

import fixtures
import pytest
from api_helpers import wait_for
from fixtures import Expected
from osgeo import ogr
from shapely.geometry import box

from geodacat.catalog import footprints
from geodacat.catalog.database import Catalogue, CatalogueError
from geodacat.catalog.datasets import save_drawing
from geodacat.crawl import jobs, listing, moves, scan
from geodacat.crawl.readers import Answer, Drawing, ReaderProcess
from geodacat.ids import from_ns
from geodacat.preview import vector
from geodacat.preview.image import Output

TROUBLED = (sys.executable, str(Path(__file__).parent / "troubled_reader.py"))


def run(catalogue: Catalogue, folder: Path, **options: Any) -> tuple[scan.Listing, int]:
    """Scans and returns the listing and how many assets were opened."""
    opened: list[jobs.Job] = []
    source = scan.add_source(catalogue, folder)
    listing = scan.scan(
        catalogue, source, on_done=lambda job, answer: opened.append(job), **options
    )
    return listing, len(opened)


def states(catalogue: Catalogue) -> dict[str, str]:
    with catalogue.read() as db:
        return {r["path"]: r["state"] for r in db.execute("SELECT path, state FROM asset")}


def problem(catalogue: Catalogue, path: str) -> str:
    with catalogue.read() as db:
        row = db.execute("SELECT problem FROM asset WHERE path = ?", (path,)).fetchone()
    return str(row["problem"])


@pytest.fixture
def small(tmp_path: Path) -> Path:
    folder = tmp_path / "Dados"
    for name in ("a.tif", "sub/b.tif", "sub/c.tif"):
        fixtures.write_raster(folder / name)
    return folder


def test_the_fixture_folder_is_catalogued_and_untouched(
    data: tuple[Path, list[Expected]], tmp_path: Path
) -> None:
    folder, expected = data
    before = fixtures.snapshot(folder)
    with Catalogue(tmp_path) as catalogue:
        listing, opened = run(catalogue, folder)
        assert listing.outcome == "complete"
        with catalogue.read() as db:
            found = {
                (r["path"], r["layer"]): (r["format"], r["kind"], r["crs_code"], r["placement"])
                for r in db.execute(
                    """SELECT a.path, d.layer, d.format, d.kind, d.crs_code, d.placement
                       FROM dataset d JOIN asset a ON a.id = d.asset_id"""
                )
            }
            near_fiji = footprints.intersecting(db, box(178, -18, 179.9, -17))
            names = {
                r["name"]
                for r in db.execute("SELECT id, name FROM dataset")
                if r["id"] in near_fiji
            }
        assert found == {
            (e.path, e.layer): (e.format, e.kind, e.crs, e.placement) for e in expected
        }
        assert names == {"fiji", "mundo_0_360"}
        assert Counter(states(catalogue).values())["not-spatial"] == 3
        assert "outros/férias.jpg" not in states(catalogue)

        # Nothing changed, so nothing may be opened.
        listing, opened = run(catalogue, folder)
        assert opened == 0
        assert set(listing.counts) == {"unchanged"}
    assert fixtures.snapshot(folder) == before


def test_bad_files_are_reported_and_the_others_are_read(small: Path, tmp_path: Path) -> None:
    for name in ("crash1.tif", "crash2.tif", "hang.tif", "noisy.tif", "writes.tif"):
        shutil.copy(small / "a.tif", small / name)
    broken = fixtures.broken_files(small)
    before = fixtures.snapshot(small)
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small, command=TROUBLED, limit=10, workers=3)
        found = states(catalogue)
        bad = {path for path, state in found.items() if state == "unreadable"}
        assert bad == {"crash1.tif", "crash2.tif", "hang.tif", "writes.tif", *broken}
        assert {path for path, state in found.items() if state == "current"} == {
            "a.tif", "sub/b.tif", "sub/c.tif", "noisy.tif",
        }  # fmt: skip
        assert "crashed" in problem(catalogue, "crash1.tif")
        assert "longer than 10 seconds" in problem(catalogue, "hang.tif")
        assert ".shx file" in problem(catalogue, "estragado/cut.shp")
        assert str(small) not in problem(catalogue, "estragado/corrupt.tif")
        assert jobs.waiting(catalogue) == 0
    # "writes.tif" tried to create a file. Windows must have refused.
    assert fixtures.snapshot(small) == before


def test_a_coordinate_system_nobody_knows_is_no_obstacle(tmp_path: Path) -> None:
    """PROJ then compares it with all it knows, and needs a temporary file for that."""
    folder = tmp_path / "Dados"
    fixtures.write_raster(folder / "relief.tif", epsg=fixtures.OWN_GRID, origin=(110000, 195000))
    before = fixtures.snapshot(folder)
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, folder, workers=1)
        assert problem(catalogue, "relief.tif") == "None"
        with catalogue.read() as db:
            row = db.execute(
                """SELECT crs_code, crs_name, placement, f.west FROM dataset d
                   JOIN footprint_part f ON f.dataset_id = d.id"""
            ).fetchone()
        assert tuple(row)[:3] == (None, "Own_grid", "placed")
        assert -9.3 < row["west"] < -9.0
    assert fixtures.snapshot(folder) == before


def test_a_protected_reader_can_write_in_its_own_folder_only(tmp_path: Path) -> None:
    script = """
import sqlite3, sys
from pathlib import Path
from geodacat.crawl.protection import lower_own_rights, temporary_folder, use_own_temporary_folder
use_own_temporary_folder()
lower_own_rights()
db = sqlite3.connect(":memory:")
db.execute("PRAGMA temp_store = FILE")
db.execute("PRAGMA cache_size = 5")
many = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 50000)"
print(db.execute(many + " SELECT count(*) FROM (SELECT i FROM n ORDER BY -i % 977)").fetchone()[0])
print(db.execute(many + " SELECT hex(i) FROM n UNION SELECT i FROM n ORDER BY 1 DESC").fetchone())
try:
    Path(sys.argv[1], "x").touch()
except PermissionError:
    print("refused")
"""
    command = (sys.executable, "-c", script, str(tmp_path))
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.stdout.splitlines()[0] == "50000", done.stderr
    assert done.stdout.splitlines()[-1] == "refused"


def test_unreadable_files_get_another_chance_after_an_update(small: Path, tmp_path: Path) -> None:
    fixtures.broken_files(small)
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small)
        bad = {path for path, state in states(catalogue).items() if state == "unreadable"}
        assert bad
        for expected in (len(bad), 0):  # once, not at every start
            with catalogue.write() as db:
                jobs.retry_after_update(db)
            assert jobs.waiting(catalogue) == expected
            jobs.run(catalogue, 1, Event())
        assert {p for p, state in states(catalogue).items() if state == "unreadable"} == bad


def test_changes_on_disk_reach_the_catalogue(small: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small)
        with catalogue.read() as db:
            ids = dict(db.execute("SELECT name, uid FROM dataset").fetchall())

        fixtures.write_raster(small / "d.tif", size=(40, 40))
        fixtures.write_raster(small / "a.tif", size=(30, 30))
        (small / "sub/b.tif").rename(tmp_path / "b.tif")
        listing, opened = run(catalogue, small)
        assert listing.counts == {"new": 1, "changed": 1, "missing": 1, "unchanged": 1}
        assert opened == 2
        assert states(catalogue)["sub/b.tif"] == "missing"

        (tmp_path / "b.tif").rename(small / "sub/b.tif")
        listing, _ = run(catalogue, small)
        assert listing.counts == {"returned": 1, "unchanged": 3}
        with catalogue.read() as db:
            rows = db.execute("SELECT name, uid, width FROM dataset").fetchall()
        assert {r["name"]: r["uid"] for r in rows}.items() >= ids.items()  # ids are permanent
        assert next(r["width"] for r in rows if r["name"] == "a") == 30


def test_an_unplugged_drive_changes_nothing(small: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small)
        before = states(catalogue)
        small.rename(tmp_path / "unplugged")
        source = 1
        assert scan.scan(catalogue, source).outcome == "offline"
        assert states(catalogue) == before
        small.mkdir()  # a share that is mounted but empty
        assert scan.scan(catalogue, source).outcome == "offline"
        assert states(catalogue) == before
        small.rmdir()
        (tmp_path / "unplugged").rename(small)
        listing, opened = run(catalogue, small)
        assert (listing.outcome, opened) == ("complete", 0)


def test_a_folder_that_cannot_be_listed_keeps_its_entries(
    small: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small)
        real = listing.walk

        def walk_with_locked_folder(root: str, rules: Any, problems: Any) -> Any:
            for folder in real(root, rules, problems):
                if folder.path == "sub":
                    problems.append(("sub", "Access is denied"))
                else:
                    yield folder

        monkeypatch.setattr(scan, "walk", walk_with_locked_folder)
        outcome = run(catalogue, small)[0].outcome
        assert outcome == "partial"
        assert states(catalogue)["sub/b.tif"] == "current"


def test_a_scan_that_was_killed_continues_without_duplicates(small: Path, tmp_path: Path) -> None:
    for i in range(40):
        shutil.copy(small / "a.tif", small / f"n{i}.tif")
    shutil.copy(small / "a.tif", small / "hang.tif")
    program = (
        "import sys, pathlib\n"
        "from geodacat.catalog.database import Catalogue\n"
        "from geodacat.crawl import scan\n"
        "c = Catalogue(pathlib.Path(sys.argv[1]))\n"
        "scan.scan(c, scan.add_source(c, pathlib.Path(sys.argv[2])), workers=2,\n"
        "          command=(sys.executable, sys.argv[3]), limit=50)\n"
    )
    target = tmp_path / "catalogue"
    process = subprocess.Popen(
        [sys.executable, "-c", program, str(target), str(small), TROUBLED[1]]
    )

    def left() -> list[str]:
        address = f"{(target / 'catalogue.sqlite').as_uri()}?mode=ro"
        with suppress(sqlite3.Error), closing(sqlite3.connect(address, uri=True)) as db:
            return [r[0] for r in db.execute("SELECT path FROM asset WHERE state <> 'current'")]
        return []

    # everything is read but one file, which still occupies a reader
    wait_for(lambda: left() == ["hang.tif"], 45)
    assert process.poll() is None
    process.kill()
    process.wait()
    with Catalogue(target) as catalogue:
        assert jobs.waiting(catalogue) >= 1
        run(catalogue, small)
        assert set(states(catalogue).values()) == {"current"}
        with catalogue.read() as db:
            assert db.execute("SELECT count(*) FROM dataset").fetchone()[0] == 44
            outcomes = [r[0] for r in db.execute("SELECT outcome FROM scan_run ORDER BY id")]
        assert outcomes == ["interrupted", "complete"]


def test_a_file_that_keeps_ending_the_program_is_given_up(small: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        scan.list_source(catalogue, scan.add_source(catalogue, small))
        with catalogue.write() as db:
            db.execute("UPDATE job SET running = 1, attempts = 3 WHERE asset_id = 1")
        jobs.run(catalogue)
        assert "ended 3 times" in problem(catalogue, "a.tif")
        assert states(catalogue)["sub/b.tif"] == "current"


def drawings(catalogue: Catalogue) -> list[tuple[str, int, int]]:
    with catalogue.read() as db:
        rows = db.execute("SELECT state, running, attempts FROM preview ORDER BY dataset_id")
        return [tuple(row) for row in rows]


def test_a_picture_that_cannot_be_saved_does_not_block_the_queue(
    small: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(change: object) -> None:
        raise PermissionError("in use")

    shutil.rmtree(small / "sub")
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small)
        worker = jobs.Worker(catalogue, tmp_path / "thumbs")
        try:
            with monkeypatch.context() as patch:
                patch.setattr(jobs, "patiently", refuse)
                for attempt in (1, 2):
                    with pytest.raises(PermissionError):
                        worker.step()
                    assert drawings(catalogue) == [("waiting", 0, attempt)]
                with pytest.raises(PermissionError):
                    worker.step()
            assert drawings(catalogue) == [("failed", 0, 3)]
            assert worker.step() is False
        finally:
            worker.close()


def test_a_picture_is_replaced_once_nobody_reads_it(tmp_path: Path) -> None:
    old, new = tmp_path / "a.webp", tmp_path / "a.part"
    old.write_bytes(b"old")
    new.write_bytes(b"new")
    reading = old.open("rb")
    Timer(0.3, reading.close).start()
    jobs.patiently(lambda: new.replace(old))
    assert old.read_bytes() == b"new"


def test_a_place_given_while_drawing_is_drawn_again(small: Path, tmp_path: Path) -> None:
    shutil.rmtree(small / "sub")
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small)
        job = jobs.claim_drawing(catalogue)
        assert job
        with catalogue.write() as db:
            db.execute("UPDATE preview SET state = 'waiting', attempts = 0")
            save_drawing(db, job.dataset_id, job.signature, Drawing(image=b"x"))
        assert drawings(catalogue) == [("waiting", 0, 0)]


@pytest.mark.parametrize("workers", [1, 4])
def test_a_file_that_was_in_use_for_a_moment_is_read_later(
    small: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    asked: list[str] = []
    read, draw = ReaderProcess.read, ReaderProcess.draw

    def busy_read(self: ReaderProcess, path: Path, *more: Any) -> Answer:
        asked.append(path.name)
        if asked.count(path.name) == 1:
            return Answer("unreadable", problem="Another program is using this file.")
        return read(self, path, *more)

    def busy_draw(self: ReaderProcess, path: Path, *more: Any) -> Drawing:
        asked.append(f"draw {path.name}")
        if asked.count(f"draw {path.name}") == 1:
            return Drawing(None, problem="Another program is using this file.")
        return draw(self, path, *more)

    monkeypatch.setattr(ReaderProcess, "read", busy_read)
    monkeypatch.setattr(ReaderProcess, "draw", busy_draw)
    monkeypatch.setattr(jobs.SecondLooks, "PAUSE", 0.01)
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, small, thumbs=tmp_path / "thumbs", workers=workers)
        assert set(states(catalogue).values()) == {"current"}
        assert {state for state, *_ in drawings(catalogue)} == {"ready"}
    names = [name for name in asked if not name.startswith("draw")]
    assert sorted(names) == sorted([*set(names)] * 2)
    if workers == 1:  # several take what comes next, in an order that nobody knows
        half = len(names) // 2
        assert names[:half] == names[half:]  # the second time after all others


def test_priority_decides_the_order(small: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        scan.list_source(catalogue, scan.add_source(catalogue, small))
        with catalogue.write() as db:
            (wanted,) = db.execute("SELECT id FROM asset WHERE path = 'sub/c.tif'").fetchone()
            jobs.add(db, wanted, priority=5)
        order: list[str] = []
        jobs.run(
            catalogue, workers=1, on_done=lambda job, answer: order.append(Path(job.path).name)
        )
        assert order[0] == "c.tif"


def test_a_layer_that_disappears_is_kept_as_absent(tmp_path: Path) -> None:
    folder = tmp_path / "Dados"
    path = folder / "d.gpkg"
    fixtures.write_vector(path, "GPKG", {"one": fixtures.SHAPE, "two": fixtures.SHAPE})
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, folder)
        path.unlink()
        fixtures.write_vector(path, "GPKG", {"one": fixtures.SHAPE, "new": fixtures.SHAPE})
        run(catalogue, folder)
        with catalogue.read() as db:
            found = dict(db.execute("SELECT layer, present FROM dataset").fetchall())
    assert found == {"one": 1, "two": 0, "new": 1}


def test_folders_inside_each_other_are_refused(small: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        first = scan.add_source(catalogue, small)
        if sys.platform == "win32":
            assert scan.add_source(catalogue, Path(str(small).upper())) == first
        assert scan.add_source(catalogue, small / ".") == first
        with pytest.raises(CatalogueError, match="already covered"):
            scan.add_source(catalogue, small / "sub")
        with pytest.raises(CatalogueError, match="already added"):
            scan.add_source(catalogue, tmp_path)
        with pytest.raises(CatalogueError, match="not found"):
            scan.add_source(catalogue, tmp_path / "nothing")


def test_a_reader_is_replaced_after_a_crash(small: Path) -> None:
    shutil.copy(small / "a.tif", small / "crash.tif")
    reader = ReaderProcess(TROUBLED)
    try:
        assert reader.read(small / "crash.tif", "GeoTIFF").status == "unreadable"
        answer: Answer = reader.read(small / "a.tif", "GeoTIFF")
        assert answer.status == "read"
        assert answer.fingerprint
    finally:
        reader.close()


def test_the_commands(small: Path, tmp_path: Path) -> None:
    def geodacat(*args: str) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, "-m", "geodacat", *args, "--data-dir", str(tmp_path / "c")]
        return subprocess.run(command, capture_output=True, encoding="utf-8", check=False)

    done = geodacat("scan", str(small))
    assert done.returncode == 0, done.stderr
    assert "3 new" in done.stdout
    rows = [json.loads(line) for line in geodacat("list", "--json").stdout.splitlines()]
    assert [r["path"] for r in rows] == ["a.tif", "sub/b.tif", "sub/c.tif"]
    missing = geodacat("scan", str(tmp_path / "nothing"))
    assert missing.returncode == 1
    assert "not found" in missing.stderr


def as_share(path: Path) -> Path:
    """The same folder through this computer's own administrative share."""
    path = path.resolve()
    return Path(f"\\\\localhost\\{path.drive[0]}${str(path)[2:]}")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shares its drives by itself")
def test_a_network_share_is_read_and_untouched(
    data: tuple[Path, list[Expected]], tmp_path: Path
) -> None:
    folder, expected = data
    share = as_share(folder)
    if not share.is_dir():
        pytest.skip("this account cannot open the share")
    before = fixtures.snapshot(folder)
    with Catalogue(tmp_path) as catalogue:
        run(catalogue, share)
        unread = {
            p: problem(catalogue, p) for p, s in states(catalogue).items() if s == "unreadable"
        }
        assert unread == {}
        with catalogue.read() as db:
            assert db.execute("SELECT count(*) FROM dataset").fetchone()[0] == len(expected)
    assert fixtures.snapshot(folder) == before


def test_a_drive_that_goes_while_it_is_read(small: Path, tmp_path: Path) -> None:
    """Nothing about its files is known to be wrong, so they wait until it is back."""
    away = tmp_path / "unplugged"
    thumbs = tmp_path / "thumbs"
    with Catalogue(tmp_path / "catalogue") as catalogue:
        source = scan.add_source(catalogue, small)
        scan.list_and_queue(catalogue, source)
        small.rename(away)
        jobs.run(catalogue, 2, Event(), thumbs=thumbs)
        assert set(states(catalogue).values()) == {"waiting"}
        assert jobs.waiting(catalogue) == 0  # the source is marked as away
        away.rename(small)
        scan.list_and_queue(catalogue, source)
        jobs.run(catalogue, 2, Event())
        assert set(states(catalogue).values()) == {"current"}
        assert {state for state, *_ in drawings(catalogue)} == {"waiting"}

        small.rename(away)  # and now while the pictures are drawn
        jobs.run(catalogue, 2, Event(), thumbs=thumbs)
        assert {state for state, *_ in drawings(catalogue)} == {"waiting"}
        away.rename(small)
        scan.list_and_queue(catalogue, source)
        jobs.run(catalogue, 2, Event(), thumbs=thumbs)
        assert {state for state, *_ in drawings(catalogue)} == {"ready"}


def test_a_file_that_was_away_for_a_moment_is_read_later(small: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        source = scan.add_source(catalogue, small)
        scan.list_and_queue(catalogue, source)
        (small / "a.tif").rename(tmp_path / "a.tif")
        jobs.run(catalogue, 1, Event())
        assert states(catalogue)["a.tif"] == "unreadable"
        (tmp_path / "a.tif").rename(small / "a.tif")
        assert run(catalogue, small)[1] == 1
        assert states(catalogue)["a.tif"] == "current"


def test_a_file_whose_space_was_freed_is_not_downloaded(
    small: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        source = scan.add_source(catalogue, small)
        scan.list_and_queue(catalogue, source)
        with monkeypatch.context() as cloud:
            cloud.setattr(jobs, "is_cloud_only", lambda path: Path(path).name == "a.tif")
            opened: list[str] = []
            jobs.run(catalogue, 1, Event(), lambda job, _: opened.append(Path(job.path).name))
            assert sorted(opened) == ["b.tif", "c.tif"]
            assert states(catalogue)["a.tif"] == "cloud-only"
        assert run(catalogue, small)[1] == 1  # it is here again
        monkeypatch.setattr(jobs, "is_cloud_only", lambda path: Path(path).name == "a.tif")
        jobs.run(catalogue, 1, Event(), thumbs=tmp_path / "thumbs")
        assert sorted(state for state, *_ in drawings(catalogue)) == ["failed", "ready", "ready"]
        assert states(catalogue)["a.tif"] == "current"
        monkeypatch.undo()
        scan.scan(catalogue, source, thumbs=tmp_path / "thumbs")
        assert {state for state, *_ in drawings(catalogue)} == {"ready"}


def test_a_first_listing_that_was_cut_off_is_made_again(small: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "catalogue") as catalogue:
        source = scan.add_source(catalogue, small)
        with catalogue.write() as db:
            db.execute("INSERT INTO scan_run (source_id, started_at) VALUES (?, '')", (source,))
            scan.close_interrupted_runs(db)
            assert scan.never_listed(db) == [source]
        run(catalogue, small)
        with catalogue.read() as db:
            assert scan.never_listed(db) == []


def test_files_of_one_series_are_no_copies(tmp_path: Path) -> None:
    """The same header, the same size, and "no data" at both ends."""
    folder = tmp_path / "series"
    folder.mkdir()
    for month in (1, 2):
        values = bytearray(600_000)
        values[200_000:400_000] = bytes([month]) * 200_000
        (folder / f"rain_{month}.bil").write_bytes(values)
        (folder / f"rain_{month}.hdr").write_text(
            "NROWS 600\nNCOLS 1000\nNBANDS 1\nNBITS 8\nLAYOUT BIL\nULXMAP 0\nULYMAP 40\n"
            "XDIM 0.01\nYDIM 0.01\n"
        )
    shutil.copyfile(folder / "rain_1.bil", folder / "copy.bil")
    shutil.copyfile(folder / "rain_1.hdr", folder / "copy.hdr")
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, folder)
        with catalogue.read() as db:
            found = dict(db.execute("SELECT name, fingerprint FROM asset").fetchall())
        assert found["rain_1.bil"] == found["copy.bil"] != found["rain_2.bil"]
        ends = {moves.ends_of(value) for value in found.values()}
        assert len(ends) == 1

        # In a catalogue of an older version, only the ends were known.
        with catalogue.write() as db:
            db.execute("UPDATE asset SET fingerprint = ?", tuple(ends))
            db.execute("INSERT OR REPLACE INTO setting VALUES ('readers', '4')")
            jobs.retry_after_update(db)
        jobs.run(catalogue, 1, Event())
        with catalogue.read() as db:
            assert dict(db.execute("SELECT name, fingerprint FROM asset").fetchall()) == found


def test_old_encodings_and_odd_numbers_are_no_obstacle(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "places.csv").write_bytes("lon;lat;Größe;Ort\n8;47;1;Zürich\n".encode("cp1252"))
    fixtures.write_raster(folder / "relief.asc.tif")
    shape = ["POINT (1 2)"]
    fixtures.write_vector(folder / "shape.shp", "ESRI Shapefile", {"shape": shape})
    (folder / "shape.prj").write_bytes(
        'PROJCS["Posição",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137,'
        '298.257223563]],PRIMEM["Greenwich",0],UNIT["Degree",0.0174532925199433]],PROJECTION['
        '"Transverse_Mercator"],PARAMETER["False_Easting",0],PARAMETER["Central_Meridian",9],UNIT['
        '"Meter",1]]'.encode("cp1252")
    )
    fixtures.write_vector(folder / "layers.gpkg", "GPKG", {"good": shape, "bad": shape})
    ds = ogr.Open(str(folder / "layers.gpkg"), 1)
    feature = ogr.Feature(ds.GetLayer("bad").GetLayerDefn())
    nowhere = ogr.Geometry(ogr.wkbPoint)
    nowhere.AddPoint_2D(math.inf, math.inf)
    feature.SetGeometryDirectly(nowhere)
    ds.GetLayer("bad").CreateFeature(feature)
    with suppress(RuntimeError):  # the extent cannot be saved
        ds.Close()
    with Catalogue(tmp_path / "catalogue") as catalogue:
        run(catalogue, folder)
        assert set(states(catalogue).values()) == {"current"}
        with catalogue.read() as db:
            facts = dict(db.execute("SELECT name, facts FROM dataset").fetchall())
            names = [row[0] for row in db.execute("SELECT crs_name FROM dataset")]
        assert "Posição" in names
        assert [f["name"] for f in json.loads(facts["places"])["fields"]][-2:] == ["Größe", "Ort"]
        assert json.loads(facts["good"])["extent"]
        reader = ReaderProcess()
        rows = reader.ask(
            {"do": "rows", "path": str(folder / "places.csv"), "format": "CSV", "layer": "",
             "crs": None, "sort": None, "descending": False, "text": "", "offset": 0, "count": 5}
        )  # fmt: skip
        reader.close()
        assert rows["rows"][0]["cells"][-1] == "Zürich"


def test_dates_that_windows_does_not_know() -> None:
    assert from_ns(-11_644_473_600 * 10**9) == "1601-01-01T00:00:00+00:00"  # "no date"
    assert from_ns(253_402_300_799 * 10**9).startswith("9999")
    assert from_ns(10**22).startswith("1970")


@pytest.mark.parametrize("numbers", ["from a million", "every tenth"])
def test_numbers_with_gaps_do_not_hide_data(
    numbers: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vector, "PATIENCE", 300)  # how fast this computer is must not matter
    path = tmp_path / "many.gpkg"
    count = vector.MOST + 500
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(path))
    layer = ds.CreateLayer("many", geom_type=ogr.wkbPoint)
    ds.StartTransaction()
    for i in range(count):
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetFID(1_000_001 + i if numbers == "from a million" else 10 * (i + 1))
        feature.SetGeometryDirectly(ogr.CreateGeometryFromWkt(f"POINT ({i % 200} {i // 200})"))
        layer.CreateFeature(feature)
    ds.CommitTransaction()
    made = vector.draw(layer, Output())
    assert made.partial
    assert made.outline is not None and made.outline.area > 0.9 * 200 * (count // 200)

    monkeypatch.setattr(vector, "PATIENCE", 0)
    cut_off = vector.draw(layer, Output())
    assert cut_off.partial and cut_off.outline is None  # nobody knows how far the rest goes
