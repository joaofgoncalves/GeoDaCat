"""Files that move, are renamed, vanish in large numbers or must not be opened."""

import json
import shutil
from pathlib import Path
from threading import Event
from typing import Any

import fixtures
import pytest

from geodacat.catalog.database import Catalogue
from geodacat.crawl import jobs, moves, scan
from geodacat.crawl.grouping import Asset


def look(catalogue: Catalogue, folder: Path, **options: Any) -> tuple[dict[str, int], int]:
    """Scans. Returns the final counts of the run and how many files were opened."""
    opened: list[jobs.Job] = []
    source = scan.add_source(catalogue, folder)
    if options.pop("accept_missing", False):
        scan.list_and_queue(catalogue, source, accept_missing=True)
        jobs.run(catalogue, None, Event(), lambda job, answer: opened.append(job))
    else:
        scan.scan(catalogue, source, on_done=lambda job, answer: opened.append(job))
    with catalogue.read() as db:
        counts = db.execute("SELECT counts FROM scan_run ORDER BY id DESC LIMIT 1").fetchone()[0]
    return json.loads(counts), len(opened)


def entries(catalogue: Catalogue) -> dict[str, tuple[str, str, str]]:
    """Path: id, state and name of the dataset."""
    with catalogue.read() as db:
        rows = db.execute(
            """SELECT s.name || '/' || a.path AS place, d.uid, a.state, d.name FROM asset a
               JOIN source s ON s.id = a.source_id LEFT JOIN dataset d ON d.asset_id = a.id"""
        ).fetchall()
    return {row["place"]: (row["uid"], row["state"], row["name"]) for row in rows}


def folders(catalogue: Catalogue) -> set[str]:
    with catalogue.read() as db:
        return {row[0] for row in db.execute("SELECT path FROM folder")}


def write(folder: Path, *names: str) -> None:
    """Rasters that all differ in content."""
    for name in names:
        width = 10 + sum(map(ord, name)) % 90
        fixtures.write_raster(folder / name, size=(width, 10 + len(name)))


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "Work"
    write(folder, "a.tif", "old/b.tif", "old/deep/c.tif")
    return folder


def test_a_moved_folder_keeps_its_entries_and_opens_nothing(work: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, work)
        before = entries(catalogue)
        (work / "archive").mkdir()
        (work / "old").rename(work / "archive/2019")
        counts, opened = look(catalogue, work)
        assert (counts, opened) == ({"moved": 2, "unchanged": 1}, 0)
        assert entries(catalogue) == {
            "Work/a.tif": before["Work/a.tif"],
            "Work/archive/2019/b.tif": before["Work/old/b.tif"],
            "Work/archive/2019/deep/c.tif": before["Work/old/deep/c.tif"],
        }
        assert folders(catalogue) == {"", "archive", "archive/2019", "archive/2019/deep"}


def test_a_renamed_file_keeps_its_id_and_gets_the_new_name(work: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, work)
        uid = entries(catalogue)["Work/a.tif"][0]
        (work / "a.tif").rename(work / "old/Elevation.tif")
        counts, opened = look(catalogue, work)
        assert (counts, opened) == ({"moved": 1, "unchanged": 2}, 1)
        assert entries(catalogue)["Work/old/Elevation.tif"] == (uid, "current", "Elevation")
        assert "Work/a.tif" not in entries(catalogue)


def test_deleting_a_file_leaves_the_entry_of_its_copy_alone(work: Path, tmp_path: Path) -> None:
    shutil.copy2(work / "a.tif", work / "old/a.tif")
    shutil.copy2(work / "a.tif", work / "old/another name.tif")
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, work)
        before = entries(catalogue)
        (work / "a.tif").unlink()
        counts, _ = look(catalogue, work)
        assert counts == {"missing": 1, "unchanged": 4}
        uid, _, name = before["Work/a.tif"]
        assert entries(catalogue) == before | {"Work/a.tif": (uid, "missing", name)}


def asset(path: str) -> Asset:
    folder, _, name = path.rpartition("/")
    return Asset(path, folder, name, "GeoTIFF", (name,), 1, 1, "same", False)


@pytest.mark.parametrize(
    ("olds", "news", "expected"),
    [
        (["a/x.tif", "b/x.tif"], ["c/a/x.tif", "c/b/x.tif"], {"a/x.tif", "b/x.tif"}),
        (["a/x.tif", "b/x.tif"], ["c/b/x.tif"], {"b/x.tif"}),
        (["a/x.tif", "b/x.tif"], ["c/x.tif"], set()),  # either could be meant
        (["a/x.tif"], ["c/x.tif", "d/x.tif"], set()),
        (["a/x.tif", "b/x.tif"], ["c/a/x.tif", "z/x.tif"], {"a/x.tif", "b/x.tif"}),
        (["p/one/x.tif", "q/one/x.tif"], ["n/q/one/x.tif", "n/p/one/x.tif"],
         {"p/one/x.tif", "q/one/x.tif"}),
    ],
)  # fmt: skip
def test_equal_files_are_told_apart_by_their_folders(
    olds: list[str], news: list[str], expected: set[str]
) -> None:
    gone = [moves.Gone(i, 1, path, "x.tif", "same") for i, path in enumerate(olds)]
    pairs = moves.match(gone, [asset(path) for path in news])
    assert {old.path for old, _ in pairs} == expected
    for old, new in pairs:
        if not new.path.startswith("z/"):
            assert new.path.endswith(old.path)


@pytest.mark.parametrize("new_place_first", [True, False])
@pytest.mark.parametrize("name", ["a.tif", "renamed.tif"])
def test_a_file_that_moves_to_another_source(
    work: Path, tmp_path: Path, new_place_first: bool, name: str
) -> None:
    other = tmp_path / "Other"
    write(other, "z.tif")
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, work)
        look(catalogue, other)
        uid = entries(catalogue)["Work/a.tif"][0]
        shutil.move(work / "a.tif", other / name)
        for folder in (other, work) if new_place_first else (work, other):
            look(catalogue, folder)
        found = entries(catalogue)
        assert found[f"Other/{name}"][:2] == (uid, "current")
        assert "Work/a.tif" not in found
        assert len(found) == 4


def test_a_backup_is_not_taken_for_a_move(work: Path, tmp_path: Path) -> None:
    copy = tmp_path / "Backup"
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, work)
        shutil.copytree(work, copy)
        counts, _ = look(catalogue, copy)
        assert counts == {"new": 3}
        (work / "a.tif").unlink()
        look(catalogue, work)
        found = entries(catalogue)
        assert found["Work/a.tif"][1] == "missing"
        assert found["Backup/a.tif"][1] == "current"


def test_a_source_that_is_away_has_not_lost_its_files(work: Path, tmp_path: Path) -> None:
    copy = tmp_path / "Backup"
    shutil.copytree(work, copy)
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, work)
        work.rename(tmp_path / "unplugged")
        counts, _ = look(catalogue, copy)
        assert counts == {"new": 3}
        work.mkdir()  # a share that is mounted but empty
        write(copy, "d.tif")
        look(catalogue, copy)
        assert len(entries(catalogue)) == 7


def test_equal_shapes_with_other_attributes_are_other_data(tmp_path: Path) -> None:
    folder = tmp_path / "Work"
    for name in ("one", "two"):
        fixtures.write_vector(folder / f"{name}.shp", "ESRI Shapefile", {name: ["POINT (1 2)"]})
    table = folder / "two.dbf"
    table.write_bytes(table.read_bytes()[:-2] + b"9" + table.read_bytes()[-1:])
    kept = tmp_path / "kept"
    kept.mkdir()
    for part in folder.glob("two.*"):
        part.rename(kept / part.name)
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, folder)
        for part in folder.glob("one.*"):
            part.unlink()
        for part in kept.iterdir():
            part.rename(folder / part.name)
        counts, _ = look(catalogue, folder)
        assert counts == {"new": 1, "missing": 1}


def test_many_files_gone_at_once_wait_for_the_user(tmp_path: Path) -> None:
    folder = tmp_path / "Work"
    write(folder, *(f"{n}.tif" for n in range(5)), *(f"project/{n}.tif" for n in range(25)))
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, folder)
        before = entries(catalogue)
        (folder / "project").rename(tmp_path / "taken away")
        assert look(catalogue, folder)[0] == {"held": 25, "unchanged": 5}
        assert entries(catalogue) == before
        with catalogue.read() as db:
            assert db.execute("SELECT held FROM source").fetchone()[0] == 25

        (tmp_path / "taken away").rename(folder / "project")
        assert look(catalogue, folder) == ({"unchanged": 30}, 0)
        with catalogue.read() as db:
            assert db.execute("SELECT held FROM source").fetchone()[0] == 0

        shutil.rmtree(folder / "project")
        look(catalogue, folder)
        counts, _ = look(catalogue, folder, accept_missing=True)
        assert counts == {"missing": 25, "unchanged": 5}


def test_renaming_many_files_at_once_asks_nothing_in_the_end(tmp_path: Path) -> None:
    folder = tmp_path / "Work"
    for n in range(22):
        fixtures.write_raster(folder / f"{n}.tif", size=(20 + n, 10))
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, folder)
        ids = {uid for uid, _, _ in entries(catalogue).values()}
        for n in range(22):
            (folder / f"{n}.tif").rename(folder / f"sheet {n}.tif")
        assert look(catalogue, folder)[0] == {"moved": 22}
        assert {uid for uid, _, _ in entries(catalogue).values()} == ids
        with catalogue.read() as db:
            assert db.execute("SELECT held FROM source").fetchone()[0] == 0


def test_leaving_a_folder_out_is_not_a_question(tmp_path: Path) -> None:
    folder = tmp_path / "Work"
    write(folder, "a.tif", *(f"drafts/{n}.tif" for n in range(25)))
    with Catalogue(tmp_path / "c") as catalogue:
        look(catalogue, folder)
        with catalogue.write() as db:
            db.execute("UPDATE source SET exclude = ?", (json.dumps(["drafts/*"]),))
        assert look(catalogue, folder)[0] == {"missing": 25, "unchanged": 1}


def test_a_source_that_is_only_listed(work: Path, tmp_path: Path) -> None:
    with Catalogue(tmp_path / "c") as catalogue:
        source = scan.add_source(catalogue, work)
        scan.list_source(catalogue, source)
        with catalogue.write() as db:
            assert db.execute("SELECT count(*) FROM job").fetchone()[0] == 3
            db.execute("UPDATE source SET list_only = 1")
        assert jobs.claim(catalogue) is None  # even before the next scan
        assert look(catalogue, work)[1] == 0  # also what was already waiting
        assert {state for _, state, _ in entries(catalogue).values()} == {"cloud-only"}
        (work / "old").rename(work / "new")
        assert look(catalogue, work) == ({"moved": 2, "unchanged": 1}, 0)
        assert {state for _, state, _ in entries(catalogue).values()} == {"cloud-only"}

        with catalogue.write() as db:
            db.execute("UPDATE source SET list_only = 0")
        assert look(catalogue, work)[1] == 3
        assert {state for _, state, _ in entries(catalogue).values()} == {"current"}
