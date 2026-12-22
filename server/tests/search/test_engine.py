"""Compares the fast engine with the plain definition of each question."""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

from geodacat.catalog.database import Catalogue
from geodacat.catalog.datasets import save_dataset
from geodacat.extract.model import Dataset
from geodacat.ids import new_uid
from geodacat.organise import changes, edits
from geodacat.search import engine
from geodacat.search.areas import shape_of
from geodacat.search.engine import Engine
from geodacat.search.query import CircleArea, Query, Term, terms


class Shelf:
    """A catalogue filled by hand."""

    def __init__(self, folder: Path) -> None:
        self.catalogue = Catalogue(folder)
        self.engine = Engine(self.catalogue)
        self.shapes: dict[str, BaseGeometry] = {}
        with self.catalogue.write() as db:
            db.execute(
                """INSERT INTO source (id, uid, path, name, created_at)
                   VALUES (1, 's', 'D:', 'Arquivo', '')"""
            )
            db.execute("INSERT INTO folder VALUES (1, 1, NULL, '', 'Arquivo')")
            db.execute("INSERT INTO folder VALUES (2, 1, 1, 'Rios', 'Rios')")
            db.execute("INSERT INTO folder VALUES (3, 1, 2, 'Rios/Norte', 'Norte')")

    def add(self, name: str, shape: BaseGeometry | None = None, folder: int = 1, **kw: Any) -> None:
        paths = {1: "", 2: "Rios/", 3: "Rios/Norte/"}
        self.shapes[name] = shape or MultiPolygon()
        with self.catalogue.write() as db:
            asset = db.execute(
                """INSERT INTO asset (uid, source_id, folder_id, path, name, format, members, size,
                     modified_at, signature, state) VALUES (?, 1, ?, ?, ?, '', '[]', ?, ?, '',
                     'current')""",
                (new_uid(), folder, f"{paths[folder]}{name}.x", f"{name}.x", kw.pop("size", 1),
                 kw.pop("modified", "")),
            ).lastrowid  # fmt: skip
            assert asset
            values: dict[str, Any] = {
                "kind": "vector",
                "format": "GeoPackage",
                "placement": "placed",
            }
            values |= kw
            save_dataset(
                db, asset,
                Dataset(layer="", name=name,
                        footprint=shapely.to_wkb(shape, hex=True) if shape else None, **values),
            )  # fmt: skip
            self.index(db)

    def index(self, db: sqlite3.Connection) -> None:
        from geodacat.catalog import indexing

        while indexing.index_waiting(db):
            pass

    def find(self, sort: Any = "best", descending: bool = False, **query: Any) -> list[str]:
        wanted = Query.model_validate(query)
        with self.catalogue.read() as db:
            result = self.engine.search(db, wanted)
            ids = result.snapshot.ids[engine.in_order(result, sort, descending)].tolist()
            names = dict(db.execute("SELECT id, name FROM dataset").fetchall())
        return [names[i] for i in ids]

    def facets(self, **query: Any) -> dict[str, dict[str, int]]:
        wanted = Query.model_validate(query)
        with self.catalogue.read() as db:
            found = engine.count_facets(self.engine.search(db, wanted), wanted)
        return {name: dict(values) for name, values in found.items()}


@pytest.fixture
def shelf(tmp_path: Path) -> Iterator[Shelf]:
    made = Shelf(tmp_path)
    yield made
    made.catalogue.close()


def square(x: float, y: float, size: float) -> Polygon:
    return box(x, y, x + size, y + size)


def test_random_shapes_give_the_same_answers_as_the_definitions(shelf: Shelf) -> None:
    random = np.random.default_rng(5)
    for i in range(250):
        x, y = random.uniform(-20, 20, 2)
        corners = np.column_stack([x + random.normal(0, 3, 7), y + random.normal(0, 3, 7)])
        shape = shapely.MultiPoint(corners).convex_hull
        if i % 5 == 0:
            shape = MultiPolygon([shape, square(x + 12, y + 12, 1)])
        shelf.add(f"d{i}", shape)
    areas: list[dict[str, Any]] = [
        {"type": "box", "west": -8, "south": -8, "east": 9, "north": 7},
        {"type": "polygon", "points": [[-10, -10], [12, -4], [3, 14], [0, 0]]},
        {"type": "circle", "lon": 2, "lat": 3, "radius": 900_000},
        {"type": "circle", "lon": 5, "lat": 1, "radius": 40_000},
    ]
    for area in areas:
        wanted = Query.model_validate({"area": area}).area
        assert wanted is not None
        assert wanted.type != "dataset"
        shape = shape_of(wanted)
        plain = {
            "intersects": {n for n, s in shelf.shapes.items() if s.intersects(shape)},
            "within": {n for n, s in shelf.shapes.items() if shape.covers(s)},
            "contains": {n for n, s in shelf.shapes.items() if s.covers(shape)},
        }
        for relation, expected in plain.items():
            found = shelf.find(area=area, relation=relation)
            assert set(found) == expected, (area, relation)
            if relation == "intersects" and len(found) > 1:
                fits = [
                    shelf.shapes[n].intersection(shape).area / shelf.shapes[n].union(shape).area
                    for n in found
                ]
                assert fits == sorted(fits, reverse=True) or np.all(np.diff(fits) < 1e-3)
    assert plain["contains"]  # the last area is small enough to make this a real test


def test_the_best_fitting_footprint_comes_before_the_world(shelf: Shelf) -> None:
    shelf.add("world", box(-180, -90, 180, 90))
    shelf.add("country", box(-9.5, 37, -6, 42))
    shelf.add("town", box(-9.3, 38.6, -9.0, 38.9))
    shelf.add("elsewhere", box(20, 20, 21, 21))
    area = {"type": "box", "west": -9.35, "south": 38.6, "east": -9.0, "north": 38.9}
    assert shelf.find(area=area) == ["town", "country", "world"]


def test_areas_across_the_180th_meridian(shelf: Shelf) -> None:
    shelf.add("fiji", MultiPolygon([box(177, -19, 180, -16), box(-180, -19, -178, -16)]))
    shelf.add("samoa", box(-173, -14, -171, -13))
    assert shelf.find(
        area={"type": "box", "west": 179, "south": -18, "east": -179, "north": -17}
    ) == ["fiji"]
    drawn_past_the_edge = [[179, -18], [181, -18], [181, -17], [179, -17]]
    assert shelf.find(area={"type": "polygon", "points": drawn_past_the_edge}) == ["fiji"]
    assert shelf.find(area={"type": "circle", "lon": -179.5, "lat": -17, "radius": 50_000}) == [
        "fiji"
    ]


def test_a_circle_is_round_on_the_globe() -> None:
    from geodacat.geometry import GEOD

    for lat in (0.0, 45.0, 70.0):
        shape = shape_of(CircleArea(type="circle", lon=10, lat=lat, radius=100_000))
        for x, y in shape.exterior.coords:
            assert abs(GEOD.inv(10, lat, x, y)[2] - 100_000) < 1
    assert shape_of(CircleArea(type="circle", lon=0, lat=89.5, radius=200_000)).bounds[3] == 90


def test_datasets_near_another_one(shelf: Shelf) -> None:
    shelf.add("a", square(0, 0, 2))
    shelf.add("b", square(1, 1, 2))
    shelf.add("c", square(5, 5, 1))
    with shelf.catalogue.read() as db:
        (uid,) = db.execute("SELECT uid FROM dataset WHERE name = 'a'").fetchone()
    assert shelf.find(area={"type": "dataset", "uid": uid}) == ["b"]


def test_words_parts_accents_and_order(shelf: Shelf) -> None:
    shelf.add("ortofoto_Évora_2018")
    shelf.add("Grande_ortofotomapa")
    shelf.add("limites", folder=2, facts={"fields": [{"name": "orto_id", "type": "integer"}]})
    shelf.add("S2A_scene")
    shelf.add("Tile 10")
    shelf.add("tile 2")
    assert shelf.find(text="orto") == ["ortofoto_Évora_2018", "Grande_ortofotomapa", "limites"]
    assert shelf.find(text="fotomapa") == ["Grande_ortofotomapa"]
    assert shelf.find(text="EVORA orto") == ["ortofoto_Évora_2018"]
    assert shelf.find(text="orto -evora") == ["Grande_ortofotomapa", "limites"]
    assert shelf.find(text="field:orto") == ["limites"]
    assert shelf.find(text="folder:rios") == ["limites"]
    assert shelf.find(text="s2") == ["S2A_scene"]  # shorter than three letters
    assert shelf.find(text="evora_2018") == ["ortofoto_Évora_2018"]
    assert shelf.find(text="tile", sort="name") == ["tile 2", "Tile 10"]
    assert shelf.find(text="arquivo")  # the name of the source
    for strange in ('"', "*", "AND", "name:", "-", "' OR 1", "(", "NEAR(a b)"):
        shelf.find(text=strange)


def test_reading_what_was_typed() -> None:
    assert terms('land "use map" -old field:NOME_2') == [
        Term("land"), Term("use map"), Term("old", negative=True), Term("NOME", "fields"),
        Term("2", "fields"),
    ]  # fmt: skip


def test_folders_include_what_is_below(shelf: Shelf) -> None:
    shelf.add("a")
    shelf.add("b", folder=2)
    shelf.add("c", folder=3)
    assert shelf.find(folder=2, sort="name") == ["b", "c"]
    assert shelf.find(source=1, sort="name") == ["a", "b", "c"]
    assert shelf.find(source=9) == []


def test_filters_and_their_counts(shelf: Shelf) -> None:
    raster: dict[str, Any] = {"kind": "raster", "format": "GeoTIFF"}
    shelf.add("dtm_2019", square(0, 0, 1), crs_code="EPSG:3763", pixel_size=10.0, **raster)
    shelf.add("dtm_2021", square(0, 0, 1), crs_code="EPSG:4326", pixel_size=30.0, **raster)
    shelf.add("roads_2021", square(0, 0, 1), crs_code="EPSG:3763", geometry_type="Multi Polygon Z")
    shelf.add("notes", kind="table", placement="none")
    counts = shelf.facets()
    assert counts["kind"] == {"raster": 2, "vector": 1, "table": 1}
    assert counts["theme"] == {"Elevation": 2, "Transport": 1, "": 1}
    assert counts["geometry"]["Polygon"] == 1
    assert counts["resolution"] == {"5 to 15 m": 1, "15 to 50 m": 1, "": 2}
    assert counts["year"] == {"2019": 1, "2021": 2}

    chosen: dict[str, Any] = {"choices": {"kind": ["raster"], "crs": ["EPSG:3763"]}}
    assert shelf.find(**chosen) == ["dtm_2019"]
    counts = shelf.facets(**chosen)
    assert counts["kind"] == {"raster": 1, "vector": 1}  # with the CRS, without the kind itself
    assert counts["crs"] == {"EPSG:3763": 1, "EPSG:4326": 1}
    assert shelf.find(choices={"year_from": 2020}, sort="name") == ["dtm_2021", "roads_2021"]
    assert shelf.find(choices={"kind": ["raster", "table"]}, sort="name") == [
        "dtm_2019", "dtm_2021", "notes",
    ]  # fmt: skip
    assert shelf.find(sort="year", descending=True)[-1] == "notes"
    assert shelf.find(sort="year")[-1] == "notes"


def test_pictures_are_hidden_until_wanted(shelf: Shelf) -> None:
    picture: dict[str, Any] = {
        "kind": "raster",
        "placement": "no-crs",
        "facts": {"is_picture": True},
    }
    shelf.add("plot_residuals", **picture)
    shelf.add("grid", kind="raster", placement="no-crs", facts={"is_picture": False})
    assert shelf.find() == ["grid"]
    assert shelf.find(pictures=True, sort="name") == ["grid", "plot_residuals"]
    assert shelf.find(choices={"position": ["picture"]}) == ["plot_residuals"]
    assert shelf.facets()["kind"] == {"raster": 1}
    assert shelf.facets()["position"] == {"picture": 1, "missing": 1}
    with shelf.catalogue.read() as db:
        assert shelf.engine.search(db, Query()).hidden == 1


def model(more: dict[str, Any] | None = None, **facts: Any) -> dict[str, Any]:
    facts = {"has_coordinates": False, "offset": None, **facts}
    usual = {"kind": "mesh", "format": "STL", "placement": "no-crs", "facts": facts}
    return usual | (more or {})


def test_models_without_a_sign_of_a_place_are_hidden(shelf: Shelf) -> None:
    shelf.add("cup", **model())
    shelf.add("dots", **model({"kind": "pointcloud", "format": "PLY"}))
    shelf.add("with offset", **model(offset=[500_000.0, 4_600_000.0, 0.0]))
    shelf.add("far from zero", **model(has_coordinates=True))
    shelf.add("with system", **model({"crs_name": "a local one"}))
    shelf.add("city", **model({"format": "CityJSON"}))
    shelf.add("roads", placement="no-crs", facts={"has_coordinates": False})
    seen = ["city", "far from zero", "roads", "with offset", "with system"]
    assert shelf.find(sort="name") == seen
    assert len(shelf.find(pictures=True)) == 7
    assert len(shelf.find(choices={"position": ["missing"]})) == 7
    assert shelf.facets()["kind"] == {"mesh": 4, "vector": 1}
    assert shelf.facets()["position"] == {"missing": 7}


def test_the_word_of_the_user_counts_more_than_the_guess(shelf: Shelf) -> None:
    shelf.add("cup", **model())
    shelf.add("roads", box(0, 0, 1, 1))
    with shelf.catalogue.write() as db:
        cup, roads = (r[0] for r in db.execute("SELECT id FROM dataset ORDER BY name"))
        with changes.recorded(db, "edit") as shown:
            edits.change(db, [cup], edits.Edit(aside=False))
        with changes.recorded(db, "edit") as hidden:
            edits.change(db, [roads], edits.Edit(aside=True))
    assert shelf.find() == ["cup"]
    # Choosing "on the map" does not bring back what somebody has hidden.
    assert shelf.find(choices={"position": ["located"]}) == []
    with shelf.catalogue.write() as db:
        changes.undo(db, shown.id)
        changes.undo(db, hidden.id)
    assert shelf.find() == ["roads"]
    with shelf.catalogue.write() as db:
        db.execute("INSERT INTO own_place VALUES (?, 'EPSG:3763', '', NULL, 'located', '')", (cup,))
    assert shelf.find(sort="name") == ["cup", "roads"]


def test_changes_are_seen_at_once(shelf: Shelf) -> None:
    shelf.add("a")
    assert shelf.find() == ["a"]
    shelf.add("b")
    assert shelf.find(sort="name") == ["a", "b"]
    with shelf.catalogue.write() as db:
        db.execute("UPDATE source SET online = 0")
    assert shelf.facets()["state"] == {"offline": 2}
    with shelf.catalogue.write() as db:
        db.execute("DELETE FROM source")
    assert shelf.find() == []
    assert shelf.find(text="a") == []


def test_the_map_draws_what_is_visible_and_counts_the_rest(shelf: Shelf) -> None:
    shelf.add("large", square(0, 0, 20))
    for i in range(30):
        shelf.add(f"small{i}", square(5 + i / 1000, 5, 0.001))
    shelf.add("alone", square(15, 15, 0.001))
    shelf.add("outside", square(60, 60, 5))
    with shelf.catalogue.read() as db:
        result = shelf.engine.search(db, Query())
        shapes, cells, total = engine.draw_map(db, result, (-10, -10, 30, 30), 1000, 100)
        assert total == 32
        assert len(shapes) == 1
        assert sorted(c["count"] for c in cells) == [1, 30]
        assert next(c for c in cells if c["count"] == 1)["uid"]
        shapes, cells, total = engine.draw_map(db, result, (4.99, 4.99, 5.04, 5.02), 1000, 100)
        assert len(shapes) == 31
        assert cells == []
        assert engine.bounds_of(result) == [0, 0, 65, 65]


def test_a_footprint_that_changes_during_a_scan_does_not_break_the_map(shelf: Shelf) -> None:
    """A scan may be a moment ahead of the copy in memory."""
    shelf.add("stays", box(0, 0, 10, 10))
    shelf.add("redrawn", box(20, 0, 30, 10))
    view = (-10.0, -10.0, 40.0, 20.0)
    with shelf.catalogue.read() as db:
        assert len(engine.draw_map(db, shelf.engine.search(db, Query()), view, 1000, 100)[0]) == 2
    shelf.engine.is_busy = lambda: True
    assert shelf.engine.current
    shelf.engine.current.loaded_at += 1000
    with shelf.catalogue.write() as db:
        db.execute("DELETE FROM footprint_part WHERE west = 20")
    area = {"type": "polygon", "points": [[-5, -5], [40, -5], [35, 15], [-5, 15]]}
    with shelf.catalogue.read() as db:
        shapes, _, total = engine.draw_map(db, shelf.engine.search(db, Query()), view, 1000, 100)
        assert (len(shapes), total) == (1, 2)
        found = shelf.engine.search(db, Query.model_validate({"area": area}))
        assert int(found.matches.sum()) == 1


def test_finding_by_day(shelf: Shelf) -> None:
    for name in ("a_2005-03-14", "b_2005-03", "c_2005", "d_2001-2010", "e_2005-04-01", "f_1999",
                 "notes"):  # fmt: skip
        shelf.add(name)

    def among(**choices: Any) -> str:
        return "".join(n[0] for n in shelf.find(choices=choices, sort="name"))

    # A period is known to contain the day. Of a month or year, only all of it is certain.
    assert among(day_from="2005-03-14", day_to="2005-03-14") == "ad"
    assert among(day_from="2005-03-14", day_to="2005-03-14", day_touches=True) == "abcd"
    assert among(day_from="2005-03-01", day_to="2005-03-31") == "abd"
    assert among(day_from="2005-01-01", day_to="2005-12-31") == "abcde"
    assert among(day_from="2005-04-01") == "de"
    assert among(day_to="2000-12-31") == "f"
    assert among(year_from=2005, year_to=2005) == "abcde"
    assert among(year_from=2008) == "d"

    counts = shelf.facets(choices={"day_from": "2005-03-14", "day_to": "2005-03-14"})
    assert counts["rough"] == {"": 2}
    assert counts["year"]["2005"] == 5  # what a click on the bar would find
    assert counts["year"]["2003"] == 1
    assert (counts["month"]["2005-03"], counts["month"]["2005-04"]) == (3, 2)
    assert "rough" not in shelf.facets()
    assert shelf.facets(choices={"year_from": 2005})["rough"] == {}


def test_days_with_data(shelf: Shelf) -> None:
    for name in ("a_2005-03-14", "b_2005-03", "c_2005-02-27_2005-03-02", "d_2001-2015"):
        shelf.add(name)
    wanted = Query()
    with shelf.catalogue.read() as db:
        result = shelf.engine.search(db, wanted)
    assert engine.days_with_data(result, wanted, "2005-03") == [
        "2005-03-01", "2005-03-02", "2005-03-14",
    ]  # fmt: skip
    assert engine.days_with_data(result, wanted, "2015-01") == []


def test_finding_by_the_day_of_a_change(shelf: Shelf) -> None:
    here = datetime(2024, 6, 10, 0, 30).astimezone().astimezone(UTC)  # by the clock of this place
    shelf.add("late_1999", modified=here.isoformat())
    shelf.add("old", modified="1965-05-05T12:00:00+00:00")

    def among(**choices: Any) -> list[str]:
        return shelf.find(choices={"date_of": "file", **choices}, sort="name")

    assert among(day_from="2024-06-10", day_to="2024-06-10") == ["late_1999"]
    assert among(day_to="2024-06-09") == ["old"]
    assert among(year_from=1999, year_to=1999) == []
    assert shelf.facets(choices={"date_of": "file"})["year"] == {"1965": 1, "2024": 1}
    with shelf.catalogue.write() as db:  # nobody knows when the maps of a service were changed
        db.execute("UPDATE source SET path = 'wms:https://example.org/wms'")
        db.execute("UPDATE revision SET number = number + 1")
    assert shelf.facets(choices={"date_of": "file"})["year"] == {}


def test_the_word_of_the_user_about_a_date(shelf: Shelf) -> None:
    shelf.add("roads_2005-03-14")
    day = {"day_from": "2005-03-14", "day_to": "2005-03-14"}
    with shelf.catalogue.write() as db:
        edits.change(db, [1], edits.Edit(dated="1998-06"))
    assert shelf.find(choices=day) == []
    assert shelf.find(choices={"day_from": "1998-06-01", "day_to": "1998-06-30"})
    with shelf.catalogue.write() as db:  # as before there were days
        db.execute("UPDATE edit SET dated = NULL, year = 1997")
    assert shelf.find(choices={"day_from": "1997-01-01", "day_to": "1997-12-31"})
    with shelf.catalogue.write() as db:
        edits.change(db, [1], edits.Edit(dated=""))
    assert shelf.find(choices={"year_from": 1000}) == []
    with shelf.catalogue.write() as db:
        edits.change(db, [1], edits.Edit(dated=None))
    assert shelf.find(choices=day)
