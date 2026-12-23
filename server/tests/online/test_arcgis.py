"""ArcGIS servers that offer no WMS."""

import io
import json
from collections.abc import Iterator
from pathlib import Path

import demo_services
import pytest
from api_helpers import in_turn
from demo_services import EAST, NORTH, SOUTH, WEST, Server, colour_at, tile_at
from osgeo import gdal
from PIL import Image

from geodacat.crawl.readers import ReaderProcess
from geodacat.extract import services
from geodacat.online import plans
from geodacat.online.address import joined
from geodacat.online.client import Online, Unanswered
from geodacat.online.layers import describe, options_of
from geodacat.online.plans import Look


@pytest.fixture(scope="module")
def web() -> Iterator[Server]:
    with demo_services.running() as server:
        yield server


@pytest.fixture(scope="module")
def reader() -> Iterator[ReaderProcess]:
    process = ReaderProcess()
    yield process
    process.close()


@pytest.fixture
def online(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Online]:
    monkeypatch.setattr("geodacat.secrets.load", lambda _: None)
    made = Online(tmp_path)
    yield made
    made.close()


def root(web: Server, name: str) -> str:
    return f"{web.url}/arcgis/rest/services/{name}"


def path(web: Server, name: str, layer: str) -> str:
    return joined(f"arcgis:{root(web, name)}", layer)


def found_at(web: Server, online: Online, reader: ReaderProcess, name: str) -> plans.Record:
    from geodacat.online.address import cleaned

    text = root(web, name)
    (service,) = online.find(text, *cleaned(text), in_turn(reader))
    return service


@pytest.mark.parametrize(
    "name", ["Nature/MapServer", "Nature/MapServer/1", "Nature/MapServer?f=pjson",
             "Nature/FeatureServer/0/query?where=1=1"],
)  # fmt: skip
def test_a_map_is_found_whatever_part_of_it_was_pasted(
    web: Server, online: Online, reader: ReaderProcess, name: str
) -> None:
    service = found_at(web, online, reader, name)
    assert service["kind"] == "arcgis" and service["address"] == root(web, "Nature/MapServer")
    assert service["title"] == "Nature" and service["abstract"] == "Nothing here is real."
    group, parks, hidden = service["layers"]
    assert group["group"] and group["below"] == ["1", "2"] and not parks["group"]
    assert parks["name"] == "1" and parks["title"] == "Parks" and parks["folder"] == "Protected"
    # The scales of the group hold for its layers, and `/layers` knows where each of them lies.
    assert (parks["from_scale"], parks["to_scale"]) == (1000, 5000000)
    assert hidden["to_scale"] == 1000000
    assert parks["bbox"] == pytest.approx([WEST, SOUTH, (WEST + EAST) / 2, NORTH], abs=1e-6)
    assert hidden["bbox"] == pytest.approx([WEST, SOUTH, EAST, NORTH], abs=1e-6)
    assert parks["abstract"] == "Green & quiet" and parks["credit"]["text"] == "Parks office"


def test_a_server_says_which_maps_it_has(
    web: Server, online: Online, reader: ReaderProcess
) -> None:
    with pytest.raises(Unanswered, match=r"lists 2 maps.*Nature/MapServer, Relief/ImageServer"):
        found_at(web, online, reader, "")
    with pytest.raises(Unanswered, match="Service not found"):
        found_at(web, online, reader, "Nothing/MapServer")


def test_pictures_lie_where_they_should(web: Server, online: Online, reader: ReaderProcess) -> None:
    lon, lat = -8.6, 41.1
    for name, layer in (("Nature/MapServer", "2"), ("Relief/ImageServer", "all"),
                        ("Cache/MapServer", "all")):  # fmt: skip
        z = 9
        made = online.tile(
            path(web, name, layer), z, *tile_at(lon, lat, z), 256, Look(), reader.ask
        )
        assert made is not None and made[1] == "image/png"
        colour = Image.open(io.BytesIO(made[0])).convert("RGBA").getpixel((128, 128))
        x0, y0, x1, y1 = plans.web_tile(z, *tile_at(lon, lat, z))
        middle = plans.between(plans.WEB, "EPSG:4326").transform((x0 + x1) / 2, (y0 + y1) / 2)
        assert isinstance(colour, tuple)
        assert colour[:2] == pytest.approx([float(v) for v in colour_at(*middle)], abs=2)


def test_a_picture_for_a_finished_map(web: Server, online: Online, reader: ReaderProcess) -> None:
    """Larger than the server allows, in the system of the map, and not square."""
    bounds = (-50_000.0, -100_000.0, 60_000.0, 90_000.0)
    made = online.picture(
        path(web, "Nature/MapServer", "2"), "EPSG:3763", bounds, (440, 757), Look(), reader.ask
    )
    asked = [one for one in web.asked if "/export?" in one]
    assert len(asked) >= 6 and all("imageSR=3763" in one for one in asked[-6:])
    raster = gdal.Open(str(made.path))
    assert (raster.RasterXSize, raster.RasterYSize) == (440, 757)
    red, green = raster.ReadAsArray(xoff=330, yoff=200, xsize=1, ysize=1)[:2].ravel()
    x = bounds[0] + 330.5 / 440 * 110_000
    y = bounds[3] - 200.5 / 757 * 190_000
    lon, lat = plans.between("EPSG:3763", "EPSG:4326").transform(x, y)
    assert [int(red), int(green)] == pytest.approx([float(v) for v in colour_at(lon, lat)], abs=2)


def test_steps_in_time(web: Server, online: Online, reader: ReaderProcess) -> None:
    service = found_at(web, online, reader, "Relief/ImageServer")
    (layer,) = service["layers"]
    assert layer["title"] == "Relief"
    assert layer["time"]["values"] == ["2000-01-01T00:00:00Z/2010-01-01T00:00:00Z/P1Y"]
    at = path(web, "Relief/ImageServer", "all")
    online.tile(at, 6, *tile_at(-8, 40, 6), 256, Look("", "2005-01-01"), reader.ask)
    assert "time=1104537600000" in web.asked[-1]
    online.tile(at, 6, *tile_at(-8, 40, 6), 256, Look(), reader.ask)
    assert "time=1262304000000" in web.asked[-1]


def test_single_events_are_shown_together() -> None:
    info = {"timeExtent": [0, 1262304000000], "defaultTimeInterval": 0}
    assert services.esri_times(info) is None
    assert services.esri_times({"timeExtent": [None, 5]}) is None


def test_legend_and_place(web: Server, online: Online, reader: ReaderProcess) -> None:
    group = path(web, "Nature/MapServer", "0")
    made = online.legend(group, Look(), reader.ask)
    assert made is not None and made[1] == "image/png"
    tall = Image.open(io.BytesIO(made[0])).height
    one = online.legend(path(web, "Nature/MapServer", "2"), Look(), reader.ask)
    assert one is not None and Image.open(io.BytesIO(one[0])).height < tall / 2
    lines = online.about_place(group, -8.0, 40.0, 10, Look(), reader.ask)
    assert lines == [["NAME", "Old wood"], ["SIZE", "12"]] and "layers=all:0,1,2" in web.asked[-1]
    pixel = online.about_place(
        path(web, "Relief/ImageServer", "all"), -8.0, 40.0, 10, Look(), reader.ask
    )
    assert pixel == [["Value", "412"]]
    assert online.about_place(
        path(web, "Cache/MapServer", "all"), -8.0, 40.0, 10, Look(), reader.ask
    ) is None  # fmt: skip


def test_what_the_catalogue_knows(web: Server, online: Online, reader: ReaderProcess) -> None:
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE source (path TEXT, service TEXT)")
    answer = describe(
        online, path(web, "Nature/MapServer", "1"), options_of(db, "arcgis:x"), reader.ask
    )
    (one,) = answer.datasets
    assert one.name == "Parks" and one.format == "ArcGIS" and one.crs_code == "EPSG:3857"
    known = one.facts["service"]
    assert known["credit"] == "Parks office" and known["queryable"]
    assert known["format"] == "PNG32" and not known["single"]


def test_a_wrong_answer_is_told_in_words(
    web: Server, online: Online, reader: ReaderProcess
) -> None:
    service = found_at(web, online, reader, "Nature/MapServer")
    unknown = {**service["layers"][2], "name": "9"}
    kept = f"arcgis:{service['address']}"
    online.remember(kept, {**service, "layers": [unknown]})
    with pytest.raises(Unanswered, match="The service answers: Unknown layer"):
        online.tile(joined(kept, "9"), 9, *tile_at(-8, 40, 9), 256, Look(), reader.ask)


@pytest.mark.parametrize(
    ("found", "message"),
    [
        ({"error": {"code": 499, "message": "Token Required"}}, "user name"),
        ({"error": {"code": 500}}, "an error"),
        ({"currentVersion": 11, "services": [{"name": "A", "type": "GPServer"}]}, "no maps"),
        ({"currentVersion": 11, "layers": "x"}, "no map"),
    ],
)
def test_no_map(tmp_path: Path, found: object, message: str) -> None:
    file = tmp_path / "answer"
    file.write_text(json.dumps(found))
    with pytest.raises(services.NotAService, match=message):
        services.read(file)


def test_damaged_descriptions_do_no_harm(tmp_path: Path) -> None:
    odd = {
        "currentVersion": 10, "mapName": None, "layers": [
            {"id": 0, "name": None, "parentLayerId": 1}, {"id": 1, "parentLayerId": 0}, 7,
        ],
        "fullExtent": {"xmin": "NaN", "ymin": 0, "xmax": 1, "ymax": 1}, "timeInfo": [],
        "spatialReference": {"wkid": 123456789}, "documentInfo": 5,
    }  # fmt: skip
    file = tmp_path / "answer"
    file.write_text(json.dumps(odd))
    found = services.read(file)
    assert [one["bbox"] for one in found["layers"]] == [None, None] and found["crs"] == ""
