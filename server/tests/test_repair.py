"""Finding files again that were moved: what is recognised, what is only offered, and undoing."""

import json
import os
import shutil
from pathlib import Path
from threading import Event
from typing import Any

import fixtures
import pytest

from geodacat.catalog.database import Catalogue
from geodacat.composer import store
from geodacat.composer.model import MapDocument
from geodacat.crawl import jobs, scan
from geodacat.errors import Refused
from geodacat.ids import new_uid
from geodacat.organise import changes, edits, placing, projects, tags
from geodacat.organise.changes import CannotUndo
from geodacat.repair import apply, trial
from geodacat.repair.matching import Found, Level, Lost, Matcher, moves_of, parts_of

# ---------- matching, without any disk ----------


def lost(path: str, size: int = 1, signature: str = "", **more: Any) -> Lost:
    values: dict[str, Any] = {"fingerprint": None, "seen_at": "2026-01-01"} | more
    name = path.rsplit("/", 1)[-1]
    return Lost(hash(path), path, 1, "D:\\GIS", path, name, "GeoTIFF", size,
                signature or path, **values)  # fmt: skip


def found(path: str, size: int = 1, signature: str = "", **more: Any) -> Found:
    folder, _, name = path.rpartition("/")
    return Found("E:\\Old", path, folder, name, "GeoTIFF", (name,), size, "",
                 signature or f"new {path}", False, 2, **more)  # fmt: skip


def result(losts: list[Lost], files: list[Found]) -> dict[str, tuple[str, str]]:
    plan = Matcher(files).match(losts)
    return {p.lost.path: (p.found.path, p.level.name) for p in plan.pairs}


def test_levels_of_certainty() -> None:
    files = [
        found("a/same.tif", signature="s"),
        found("a/renamed.tif", fingerprint="f"),
        found("a/date.tif", size=5),
        found("a/edited.tif", size=6),
    ]
    losts = [
        lost("same.tif", signature="s"),
        lost("before.tif", fingerprint="f"),
        lost("date.tif", size=5),
        lost("edited.tif", size=5),
        lost("nowhere.tif"),
    ]
    assert result(losts, files) == {
        "same.tif": ("a/same.tif", "certain"),
        "before.tif": ("a/renamed.tif", "certain"),
        "date.tif": ("a/date.tif", "likely"),
        "edited.tif": ("a/edited.tif", "possible"),
    }


def test_neighbours_decide_between_equal_files() -> None:
    """`tile.tif` lies in a hundred folders with new names. Its neighbours say which is which."""
    losts, files = [], []
    for number in range(4):
        for name in ("a.tif", "b.tif", "c.tif"):
            unique = 10 * number + ord(name[0])
            losts.append(lost(f"area{number}/{name}", size=unique))
            files.append(found(f"2019/zone{number}/{name}", size=unique))
        losts.append(lost(f"area{number}/tile.tif", signature="equal"))
        files.append(found(f"2019/zone{number}/tile.tif", signature="equal"))
        # This one was edited after it was moved, so that only its name is left.
        losts.append(lost(f"area{number}/edited.tif", size=1))
        files.append(found(f"2019/zone{number}/edited.tif", size=2))
    pairs = result(losts, files)
    assert len(pairs) == 20
    for old, (new, level) in pairs.items():
        assert new == f"2019/{old.replace('area', 'zone')}"
        assert level == ("certain" if "tile" in old else "likely")


def test_what_cannot_be_told_apart_is_left_to_the_user() -> None:
    plan = Matcher([found("x/t.tif"), found("y/t.tif")]).match([lost("t.tif")])
    assert [(item.path, fits) for item, fits in plan.unclear] == [("t.tif", 2)]
    # One file cannot be two entries.
    plan = Matcher([found("x/t.tif")]).match([lost("a/t.tif"), lost("b/t.tif")])
    assert (len(plan.pairs), len(plan.unclear)) == (0, 2)


def test_an_old_copy_is_not_a_moved_file() -> None:
    copy = found("copy/t.tif", signature="s", entry=7, made_at="2025-01-01")
    assert result([lost("t.tif", signature="s")], [copy]) == {"t.tif": ("copy/t.tif", "copy")}
    moved = found("moved/t.tif", signature="s", entry=8, made_at="2026-02-02")
    assert result([lost("t.tif", signature="s")], [copy, moved])["t.tif"][0] == "moved/t.tif"


def test_moves_are_named_by_the_folders_that_differ() -> None:
    files = [found("a/b/t.tif"), found("a/b/u.tif")]
    plan = Matcher(files).match([lost("b/t.tif"), lost("b/u.tif")])
    assert moves_of(plan.pairs) == [("D:\\GIS", "E:\\Old\\a", 2)]
    assert parts_of("\\\\NAS\\GIS", "Rios/a.shp") == ("nas", "gis", "rios", "a.shp")


# ---------- with files ----------


def scan_all(catalogue: Catalogue, *folders: Path) -> list[int]:
    ids = []
    for folder in folders:
        ids.append(scan.add_source(catalogue, folder))
        scan.list_and_queue(catalogue, ids[-1], accept_missing=True)
    jobs.run(catalogue, None, Event())
    return ids


def state(catalogue: Catalogue) -> dict[str, Any]:
    """Everything that matters about the catalogue, without numbers that may change."""
    with catalogue.read() as db:
        assets = db.execute(
            """SELECT s.path || '|' || a.path AS place, a.uid, a.state, a.signature, a.fingerprint,
                      a.members, a.size, f.path AS folder FROM asset a
               JOIN source s ON s.id = a.source_id JOIN folder f ON f.id = a.folder_id"""
        ).fetchall()
        datasets = db.execute(
            """SELECT d.uid, a.uid AS asset, d.layer, d.name, d.placement, d.crs_code, d.facts,
                 (SELECT json_group_array(t.name) FROM dataset_tag x JOIN tag t ON t.id = x.tag_id
                  WHERE x.dataset_id = d.id) AS tags,
                 (SELECT json_group_array(c.name)
                  FROM collection_item i JOIN collection c ON c.id = i.collection_id
                  WHERE i.dataset_id = d.id) AS projects,
                 (SELECT title FROM edit e WHERE e.dataset_id = d.id) AS title,
                 (SELECT ring FROM own_place o WHERE o.dataset_id = d.id) AS place,
                 (SELECT style FROM layer_style y WHERE y.dataset_id = d.id) AS style,
                 (SELECT group_concat(m.map_id) FROM map_content m
                  WHERE instr(m.document, d.uid) > 0) AS maps,
                 (SELECT json_group_array(hex(shape)) FROM footprint_part p
                  WHERE p.dataset_id = d.id) AS shapes
               FROM dataset d JOIN asset a ON a.id = d.asset_id WHERE d.present = 1"""
        ).fetchall()
    return {
        "assets": {row["place"]: dict(row) for row in assets},
        "datasets": {row["uid"]: dict(row) for row in datasets},
    }


def dataset_at(catalogue: Catalogue, path: str) -> int:
    with catalogue.read() as db:
        row = db.execute(
            "SELECT d.id FROM dataset d JOIN asset a ON a.id = d.asset_id WHERE a.path = ?", (path,)
        ).fetchone()
    return int(row[0])


def take_back(catalogue: Catalogue, done: apply.Done) -> None:
    with catalogue.write() as db:
        apply.undo(db, done.batch.id)


def rasters(folder: Path, *names: str, width: int = 10) -> None:
    for i, name in enumerate(names):
        fixtures.write_raster(folder / name, size=(width + i, 10 + len(name)))


def chosen(result: trial.FilesTrial, *levels: Level) -> list[Any]:
    return [pair for pair in result.plan.pairs if pair.level in (levels or (0, 1))]


def silent(files: int) -> None:
    pass


def test_a_source_that_moved_keeps_everything(tmp_path: Path) -> None:
    work, new = tmp_path / "Work", tmp_path / "Archive" / "Work"
    rasters(work, "a.tif", "rios/b.tif", "rios/c.tif")
    with Catalogue(tmp_path / "ours") as catalogue:
        (source,) = scan_all(catalogue, work)
        with catalogue.write() as db:
            tags.change(db, [dataset_at(catalogue, "rios/b.tif")], ["kept"], [])
            db.execute("UPDATE source SET network_path = '\\\\PC\\Work'")
        before = state(catalogue)
        new.parent.mkdir()
        shutil.move(work, new)
        (new / "a.tif").unlink()
        rasters(new, "d.tif", width=30)

        # The folder above was chosen. The trial sees that the one inside fits better.
        wrong = trial.try_source(catalogue, source, str(new.parent), silent)
        assert (wrong.same, wrong.better) == (0, str(new))
        right = trial.try_source(catalogue, source, str(new), silent)
        assert (right.same, right.changed, right.new) == (2, 0, 1)
        assert (right.lost, right.better) == (["a.tif"], None)
        assert state(catalogue) == before  # a trial changes nothing

        done = apply.move_source(catalogue, right)
        assert done.to_scan == [source]
        scan_all(catalogue, new)
        after = state(catalogue)
        assert len(after["datasets"]) == 4
        for uid, dataset in before["datasets"].items():
            assert after["datasets"][uid] == dataset
        assert after["assets"][f"{new}|a.tif"]["state"] == "missing"

        take_back(catalogue, done)
        with catalogue.read() as db:
            row = db.execute("SELECT path, network_path FROM source").fetchone()
        assert tuple(row) == (str(work), "\\\\PC\\Work")


def test_a_source_cannot_move_into_another_one(tmp_path: Path) -> None:
    rasters(tmp_path / "A", "a.tif")
    rasters(tmp_path / "B", "deep/b.tif")
    with Catalogue(tmp_path / "ours") as catalogue:
        first, _ = scan_all(catalogue, tmp_path / "A", tmp_path / "B")
        for folder in (tmp_path / "B", tmp_path / "B/deep", tmp_path):
            with pytest.raises(Refused, match="overlaps"):
                trial.try_source(catalogue, first, str(folder), silent)
        with pytest.raises(Refused, match="not found"):
            trial.try_source(catalogue, first, str(tmp_path / "C"), silent)


def test_files_are_found_where_the_automatic_gives_up(tmp_path: Path) -> None:
    """Two equal files have moved. Only a person, or their neighbours, can say which is which."""
    work, other = tmp_path / "Work", tmp_path / "Other"
    names = [f"{area}/{number}.tif" for area in ("north", "south") for number in range(3)]
    rasters(work, *names, "stays.tif")
    rasters(other, "z.tif", width=70)
    for area in ("north", "south"):
        fixtures.write_raster(work / area / "tile.tif")
        os.utime(work / area / "tile.tif", (1e9, 1e9))  # equal in every respect
    with Catalogue(tmp_path / "ours") as catalogue:
        scan_all(catalogue, work, other)
        south = dataset_at(catalogue, "south/tile.tif")
        with catalogue.write() as db:
            tags.change(db, [south], ["southern"], [])
            edits.change(db, [south], edits.Edit(title="The southern tile"))
        shutil.move(work / "north", other / "N")
        shutil.move(work / "south", other / "S")
        scan_all(catalogue, other, work)
        before = state(catalogue)
        missing = {p for p, a in before["assets"].items() if a["state"] == "missing"}
        assert missing == {f"{work}|north/tile.tif", f"{work}|south/tile.tif"}

        # In the meantime somebody has worked with the new entry.
        fresh = dataset_at(catalogue, "S/tile.tif")
        with catalogue.write() as db:
            project = projects.add(db, "Coast")
            projects.put_in(db, project, [fresh])
            tags.change(db, [fresh], ["new tag", "southern"], [])
            db.execute("INSERT INTO layer_style VALUES (?, '{}')", (fresh,))
            ring = "[[8, 47], [9, 47], [9, 48]]"
            db.execute(
                "INSERT INTO own_place VALUES (?, NULL, NULL, ?, 'located', '')", (fresh, ring)
            )
            placing.apply(db, fresh)
            shown = db.execute("SELECT uid FROM dataset WHERE id = ?", (fresh,)).fetchone()[0]
            document = MapDocument.model_validate(
                {"layers": [{"kind": "raster", "id": "l1", "dataset": shown, "name": "Tile"}]}
            )
            map_uid = store.add(db, "Coast", document)
        before = state(catalogue)

        # The automatic took the neighbours along, so that only the folder names could tell. There
        # are none in common, so nothing is claimed.
        unclear = trial.try_files(catalogue, None, None, "", silent)
        assert [fits for _, fits in unclear.plan.unclear] == [2, 2]
        assert unclear.plan.pairs == []

        with catalogue.read() as db:
            uid = db.execute("SELECT uid FROM asset WHERE path = 'south/tile.tif'").fetchone()[0]
        with pytest.raises(Refused, match="is a"):
            fixtures.write_vector(other / "S/tile.gpkg", "GPKG", {"tile": ["POINT (0 0)"]})
            trial.by_hand(catalogue, uid, str(other / "S/tile.gpkg"))
        (other / "S/tile.gpkg").unlink()
        one, pair = trial.by_hand(catalogue, uid, str(other / "S/tile.tif"))
        done = apply.move_files(catalogue, one, [pair])
        jobs.run(catalogue, None, Event())
        after = state(catalogue)
        moved = after["assets"][f"{other}|S/tile.tif"]
        assert (moved["uid"], moved["state"]) == (uid, "current")
        assert len(after["assets"]) == len(before["assets"]) - 1
        dataset = next(d for d in after["datasets"].values() if d["asset"] == uid)
        assert sorted(json.loads(dataset["tags"])) == ["new tag", "southern"]
        assert json.loads(dataset["projects"]) == ["Coast"]
        assert dataset["title"] == "The southern tile"
        assert (dataset["place"], dataset["style"]) == (ring, "{}")
        with catalogue.read() as db:
            assert store.opened(db, map_uid).datasets[0].state == "ready"
            assert str(store.opened(db, map_uid).document.layers[0].dataset) == dataset["uid"]  # type: ignore[union-attr]

        take_back(catalogue, done)
        jobs.run(catalogue, None, Event())
        assert state(catalogue) == before
        with pytest.raises(CannotUndo, match="already"):
            take_back(catalogue, done)


def test_a_file_that_was_edited_after_the_move_is_read_again(tmp_path: Path) -> None:
    work, new = tmp_path / "Work", tmp_path / "New"
    rasters(work, "a.tif")
    with Catalogue(tmp_path / "ours") as catalogue:
        (source,) = scan_all(catalogue, work)
        before = state(catalogue)
        (work / "a.tif").unlink()
        rasters(new, "deep/a.tif", width=60)
        work.joinpath("keep").mkdir()
        rasters(work, "keep/b.tif")
        scan_all(catalogue, work)
        result = trial.try_files(catalogue, source, None, str(new), silent)
        assert [pair.level for pair in result.plan.pairs] == [Level.possible]
        assert result.source_id is None  # so it would be added
        assert chosen(result) == []
        done = apply.move_files(catalogue, result, chosen(result, Level.possible))
        jobs.run(catalogue, None, Event())
        after = state(catalogue)
        (uid,) = before["datasets"]
        old, now = before["datasets"][uid], after["datasets"][uid]
        assert (old["asset"], old["name"]) == (now["asset"], now["name"])
        assert old["facts"] == now["facts"] or old["shapes"] != now["shapes"]
        assert after["assets"][f"{new}|deep/a.tif"]["uid"] == old["asset"]

        take_back(catalogue, done)
        again = state(catalogue)
        assert again["datasets"][uid] == old
        assert again["assets"][f"{work}|a.tif"]["state"] == "missing"
        with catalogue.read() as db:  # the source that the repair had added is gone with it
            assert [row[0] for row in db.execute("SELECT path FROM source")] == [str(work)]


def test_undo_stops_where_something_new_is_in_the_way(tmp_path: Path) -> None:
    work, new = tmp_path / "Work", tmp_path / "New"
    rasters(work, "a.tif", "b.tif")
    with Catalogue(tmp_path / "ours") as catalogue:
        scan_all(catalogue, work)
        new.mkdir()
        shutil.move(work / "a.tif", new / "a.tif")
        os.utime(new / "a.tif", (1e9, 1e9))
        scan_all(catalogue, work)
        result = trial.try_files(catalogue, None, None, str(new), silent)
        done = apply.move_files(catalogue, result, chosen(result))
        assert done.changed == 1
        rasters(work, "a.tif", width=90)
        scan_all(catalogue, work)
        before = state(catalogue)
        with pytest.raises(CannotUndo, match="another file"):
            take_back(catalogue, done)
        assert state(catalogue) == before


def test_a_trial_that_is_out_of_date_does_no_harm(tmp_path: Path) -> None:
    work, new = tmp_path / "Work", tmp_path / "New"
    rasters(work, "a.tif", "b.tif")
    with Catalogue(tmp_path / "ours") as catalogue:
        scan_all(catalogue, work)
        new.mkdir()
        for name in ("a.tif", "b.tif"):
            shutil.move(work / name, new / name)
        rasters(work, "c.tif", width=40)
        scan_all(catalogue, work)
        result = trial.try_files(catalogue, None, None, str(new), silent)
        (new / "a.tif").unlink()  # gone between the trial and the decision
        assert apply.move_files(catalogue, result, chosen(result)).changed == 1
        assert apply.move_files(catalogue, result, chosen(result)).changed == 0


def test_a_thousand_files_are_repaired_at_once_and_undone(tmp_path: Path) -> None:
    """The condition for this milestone. The dates have changed, as with many copy programs."""
    work, new = tmp_path / "Work", tmp_path / "Elsewhere"
    count, areas = 1000, 20
    (work / "x").mkdir(parents=True)
    with Catalogue(tmp_path / "ours") as catalogue:
        with catalogue.write() as db:
            fill(db, work, count, areas)
            group = [row[0] for row in db.execute("SELECT id FROM dataset WHERE id % 3 = 0")]
            tags.change(db, group, ["every third"], [])
        before = state(catalogue)
        for i in range(count):
            file = new / f"old/area{i % areas}" / f"map_{i // areas}.tif"
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"x" * (100 + i))
        result = trial.try_files(catalogue, None, None, str(new), silent)
        assert len(chosen(result)) == count
        assert moves_of(result.plan.pairs) == [(str(work), str(new / "old"), count)]

        done = apply.move_files(catalogue, result, chosen(result))
        after = state(catalogue)
        assert done.changed == count
        for uid, dataset in before["datasets"].items():
            assert after["datasets"][uid] == dataset
        assert all(place.startswith(f"{new}|old/area") for place in after["assets"])
        take_back(catalogue, done)
        assert state(catalogue) == before


def fill(db: Any, work: Path, count: int, areas: int) -> None:
    """Entries of files that were there once. Reading a thousand real ones would take long."""
    db.execute(
        "INSERT INTO source (id, uid, path, name, created_at) VALUES (1, 's', ?, 'Work', '')",
        (str(work),),
    )
    places = scan.Folders(db, 1, "Work")
    for i in range(count):
        folder, name = f"area{i % areas}", f"map_{i // areas}.tif"
        db.execute(
            """INSERT INTO asset (id, uid, source_id, folder_id, path, name, format, members, size,
                 modified_at, signature, fingerprint, state, missing_since)
               VALUES (?, ?, 1, ?, ?, ?, 'GeoTIFF', ?, ?, '', ?, ?, 'missing', '2026-02-01')""",
            (i + 1, new_uid(), places.id_of(folder), f"{folder}/{name}", name,
             json.dumps([name]), 100 + i, f"s{i}", f"f{i}"),
        )  # fmt: skip
        db.execute(
            """INSERT INTO dataset (id, uid, asset_id, layer, name, kind, format, placement, facts)
               VALUES (?, ?, ?, '', ?, 'raster', 'GeoTIFF', 'placed', '{}')""",
            (i + 1, new_uid(), i + 1, name),
        )


def test_steps_do_not_pile_up(tmp_path: Path) -> None:
    with Catalogue(tmp_path) as catalogue, catalogue.write() as db:
        for number in range(changes.KEEP + 5):
            with changes.recorded(db, "project-made"):
                projects.add(db, f"P{number}")
        assert len(changes.recent(db, 1000)) == changes.KEEP
        assert db.execute("SELECT count(*) FROM change_row").fetchone()[0] == changes.KEEP
