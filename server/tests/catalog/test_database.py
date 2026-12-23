import sqlite3
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest
from shapely.geometry import MultiPolygon, box

from geodacat import paths
from geodacat.catalog import database, footprints, indexing
from geodacat.catalog.backup import KEEP, backup
from geodacat.catalog.database import Catalogue, CatalogueError, migrate, migration_files
from geodacat.ids import new_uid
from geodacat.organise import changes, edits


def add_dataset(db: sqlite3.Connection, name: str) -> int:
    db.execute(
        """INSERT OR IGNORE INTO source (id, uid, path, name, created_at)
           VALUES (1, 'u', 'D:', 'D', '')"""
    )
    db.execute("INSERT OR IGNORE INTO folder (id, source_id, path, name) VALUES (1, 1, '', 'D')")
    asset = db.execute(
        """INSERT INTO asset (uid, source_id, folder_id, path, name, format, members, size,
                              modified_at, signature, state)
           VALUES (?, 1, 1, ?, ?, 'GeoTIFF', '[]', 0, '', '', 'current')""",
        (new_uid(), name, name),
    ).lastrowid
    row = db.execute(
        """INSERT INTO dataset (uid, asset_id, layer, name, kind, format, placement, facts)
           VALUES (?, ?, '', ?, 'raster', 'GeoTIFF', 'placed', '{}')""",
        (new_uid(), asset, name),
    )
    assert row.lastrowid
    return row.lastrowid


def schema(db: sqlite3.Connection) -> list[tuple[str, str]]:
    return [tuple(r) for r in db.execute("SELECT name, sql FROM sqlite_master ORDER BY name")]


@pytest.mark.parametrize("start", [number for number, _ in migration_files()])
def test_every_earlier_version_ends_with_the_same_schema(start: int) -> None:
    direct, stepwise = (sqlite3.connect(":memory:", isolation_level=None) for _ in range(2))
    migrate(direct)
    migrate(stepwise, target=start)
    migrate(stepwise)
    assert schema(stepwise) == schema(direct)


def test_a_catalogue_of_version_2_keeps_its_data(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "catalogue.sqlite", isolation_level=None)
    migrate(db, target=2)
    first = add_dataset(db, "Orto_Évora_2018")
    plot = add_dataset(db, "plot")
    facts = '{"has_coordinates": false, "bands": [{"type": "Byte"}]}'
    db.execute(
        "UPDATE dataset SET placement = 'no-crs', band_count = 3, facts = ? WHERE id = ?",
        (facts, plot),
    )
    db.execute("INSERT INTO footprint_part VALUES (1, ?, x'', 0, 0, 2, 3)", (first,))
    db.close()
    with Catalogue(tmp_path) as catalogue, catalogue.write() as writer:
        positions = dict(writer.execute("SELECT name, position FROM dataset").fetchall())
        assert positions == {"Orto_Évora_2018": "located", "plot": "picture"}
        indexing.prepare(writer)
        assert indexing.index_waiting(writer) == 2
        assert indexing.index_waiting(writer) == 0
        row = writer.execute("SELECT theme, year, sort_name FROM dataset WHERE id = 1").fetchone()
        assert tuple(row) == ("Imagery", 2018, "orto_evora_000000002018")
        assert writer.execute("SELECT area FROM footprint_part").fetchone()[0] == 6


def test_a_step_from_before_maps_had_projects_can_still_be_undone(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "catalogue.sqlite", isolation_level=None)
    migrate(db, target=13)
    db.execute("INSERT INTO map (id, uid, name, created_at) VALUES (1, 'u', 'Floods', '')")
    db.execute("INSERT INTO map_content (map_id, document, changed_at) VALUES (1, '{}', '')")
    db.execute("BEGIN")
    with changes.recorded(db, "map-removed", name="Floods") as batch:
        db.execute("DELETE FROM map")
    db.execute("COMMIT")
    db.close()
    with Catalogue(tmp_path) as catalogue, catalogue.write() as writer:
        changes.undo(writer, batch.id)
        assert [tuple(row) for row in writer.execute("SELECT name, project_id FROM map")] == [
            ("Floods", None)
        ]


def test_models_of_a_catalogue_of_version_15_are_set_aside(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "catalogue.sqlite", isolation_level=None)
    migrate(db, target=15)
    for name, known in (("cup", "false"), ("terrain", "true")):
        db.execute(
            """UPDATE dataset SET kind = 'mesh', format = 'STL', placement = 'no-crs',
                 position = 'missing', facts = ? WHERE id = ?""",
            (f'{{"has_coordinates": {known}, "offset": null}}', add_dataset(db, name)),
        )
    db.execute("INSERT INTO edit (dataset_id, title, changed_at) VALUES (1, 'Cup', '')")
    db.execute("BEGIN")
    with changes.recorded(db, "edit") as batch:
        db.execute("UPDATE edit SET title = 'Mug'")
    db.execute("COMMIT")
    db.close()
    with Catalogue(tmp_path) as catalogue, catalogue.write() as writer:
        found = dict(writer.execute("SELECT name, aside FROM dataset").fetchall())
        assert found == {"cup": 1, "terrain": 0}
        changes.undo(writer, batch.id)
        assert tuple(writer.execute("SELECT title, aside FROM edit").fetchone()) == ("Cup", None)


def test_years_that_users_gave_before_there_were_days_still_count(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "catalogue.sqlite", isolation_level=None)
    migrate(db, target=17)
    for name in ("Roads", "Rivers", "Parcels"):
        add_dataset(db, name)
    db.execute("UPDATE dataset SET year = 2010")
    db.execute("UPDATE dataset SET acquired = '2010-05-04T11:00:00Z' WHERE id = 3")
    db.execute("INSERT INTO edit (dataset_id, year, changed_at) VALUES (1, 1998, ''), (2, 0, '')")
    db.execute("BEGIN")
    with changes.recorded(db, "edit") as batch:
        db.execute("UPDATE edit SET year = 1999 WHERE dataset_id = 1")
    db.execute("COMMIT")
    db.close()

    def dated(db: sqlite3.Connection) -> list[str | None]:
        asked = f"""SELECT {edits.DATED} FROM dataset d LEFT JOIN edit e ON e.dataset_id = d.id
                    ORDER BY d.id"""
        return [row[0] for row in db.execute(asked)]

    with Catalogue(tmp_path) as catalogue, catalogue.write() as writer:
        assert dated(writer) == ["1999", None, "2010-05-04"]
        assert edits.of(writer, 1)["dated"] == "1999"
        changes.undo(writer, batch.id)  # a step from before the upgrade
        assert dated(writer)[0] == "1998"
        with changes.recorded(writer, "edit") as later:
            edits.change(writer, [1], edits.Edit(dated="1998-06-01"))
        assert dated(writer)[0] == "1998-06-01"
        changes.undo(writer, later.id)
        assert dated(writer)[0] == "1998"


def test_the_catalogue_is_copied_before_an_upgrade(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "catalogue.sqlite", isolation_level=None)
    migrate(db, target=3)
    add_dataset(db, "Roads")
    db.close()
    for _ in range(2):  # the second start has nothing to upgrade
        with Catalogue(tmp_path):
            pass
    copies = list((tmp_path / "backups").iterdir())
    assert len(copies) == 1
    copy = sqlite3.connect(copies[0])
    assert copy.execute("PRAGMA user_version").fetchone()[0] == 3
    assert copy.execute("SELECT name FROM dataset").fetchall() == [("Roads",)]
    copy.close()


def test_no_upgrade_without_a_copy(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "catalogue.sqlite", isolation_level=None)
    migrate(db, target=3)
    (tmp_path / "backups").write_text("a file where the folder should be")
    with pytest.raises(CatalogueError, match="Nothing was changed"):
        Catalogue(tmp_path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    db.close()


def test_only_the_last_copies_are_kept(tmp_path: Path) -> None:
    db = sqlite3.connect(":memory:")
    for year in range(2000, 2008):
        (tmp_path / f"catalogue {year}-01-01 000000 test.sqlite").touch()
    (tmp_path / "catalogue 1999-01-01 000000 other.sqlite").touch()
    new = backup(db, tmp_path, "test")
    names = sorted(file.name for file in tmp_path.iterdir())
    assert len(names) == KEEP + 1
    assert new.name in names
    assert names[0].endswith("other.sqlite")


def test_a_failing_migration_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "0001_bad.sql").write_text("CREATE TABLE good (a); CREATE TABLE bad (;")
    monkeypatch.setattr(database, "MIGRATIONS", tmp_path)
    db = sqlite3.connect(":memory:", isolation_level=None)
    with pytest.raises(sqlite3.Error):
        migrate(db)
    assert schema(db) == []
    assert db.execute("PRAGMA user_version").fetchone()[0] == 0


def test_a_catalogue_from_a_newer_version_is_refused(tmp_path: Path) -> None:
    Catalogue(tmp_path).close()
    with sqlite3.connect(tmp_path / "catalogue.sqlite") as db:
        db.execute("PRAGMA user_version = 9999")
    db.close()
    with pytest.raises(CatalogueError, match="newer version"):
        Catalogue(tmp_path)
    # The refusal must not keep the lock.
    with pytest.raises(CatalogueError, match="newer version"):
        Catalogue(tmp_path)


def test_a_second_process_is_refused_until_the_first_is_done(tmp_path: Path) -> None:
    attempt = [
        sys.executable, "-c",
        "import sys, pathlib\nfrom geodacat.catalog.database import Catalogue\n"
        "Catalogue(pathlib.Path(sys.argv[1]))", str(tmp_path),
    ]  # fmt: skip
    with Catalogue(tmp_path):
        refused = subprocess.run(attempt, capture_output=True, text=True, check=False)
        assert refused.returncode != 0
        assert "Another copy of GeoDaCat" in refused.stderr
    assert subprocess.run(attempt, check=False).returncode == 0


def test_a_network_drive_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert paths.on_network(tmp_path) is False
    if sys.platform == "win32":
        assert paths.on_network(Path(r"\\nas\gis")) is True
    monkeypatch.setattr(database, "on_network", lambda _: True)
    with pytest.raises(CatalogueError, match="network drive"):
        Catalogue(tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_an_error_undoes_the_whole_block(tmp_path: Path) -> None:
    with Catalogue(tmp_path) as catalogue:
        with pytest.raises(RuntimeError), catalogue.write() as db:
            add_dataset(db, "a")
            with catalogue.write() as inner:
                add_dataset(inner, "b")
            raise RuntimeError
        with catalogue.read() as db:
            assert db.execute("SELECT count(*) FROM dataset").fetchone()[0] == 0


def test_readers_cannot_write_and_do_not_wait_for_the_writer(tmp_path: Path) -> None:
    with Catalogue(tmp_path) as catalogue:
        with catalogue.write() as db:
            add_dataset(db, "a")
            seen: list[int] = []

            def read() -> None:
                with catalogue.read() as other:
                    seen.append(other.execute("SELECT count(*) FROM dataset").fetchone()[0])

            thread = threading.Thread(target=read)
            thread.start()
            thread.join(timeout=60)
            assert seen == [0]
        with catalogue.read() as db, pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM dataset")


def test_a_footprint_across_the_180th_meridian_is_found_from_both_sides(tmp_path: Path) -> None:
    with Catalogue(tmp_path) as catalogue, catalogue.write() as db:
        fiji = add_dataset(db, "fiji")
        lisbon = add_dataset(db, "lisbon")
        footprints.store(
            db, fiji, MultiPolygon([box(177, -19, 180, -16), box(-180, -19, -178, -16)])
        )
        footprints.store(db, lisbon, box(-9.5, 38.5, -9, 39))
        assert footprints.intersecting(db, box(178, -18, 179, -17)) == {fiji}
        assert footprints.intersecting(db, box(-179.5, -18, -179, -17)) == {fiji}
        assert footprints.intersecting(db, box(-9.2, 38.6, -9.1, 38.7)) == {lisbon}
        assert footprints.intersecting(db, box(0, -18, 10, -17)) == set()


def test_the_index_follows_changes_and_deletions(tmp_path: Path) -> None:
    with Catalogue(tmp_path) as catalogue, catalogue.write() as db:
        first = add_dataset(db, "a")
        footprints.store(db, first, box(0, 0, 1, 1))
        footprints.store(db, first, box(10, 10, 11, 11))
        assert footprints.intersecting(db, box(0, 0, 1, 1)) == set()
        db.execute("DELETE FROM source")
        assert db.execute("SELECT count(*) FROM footprint_index").fetchone()[0] == 0


def test_ids_are_valid_and_sort_by_time() -> None:
    first = new_uid()
    assert uuid.UUID(first).version == 7
    assert uuid.UUID(first).variant == uuid.RFC_4122
    assert len({new_uid() for _ in range(1000)}) == 1000
