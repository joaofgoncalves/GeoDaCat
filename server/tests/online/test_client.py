"""Web services: finding out what an address offers, and layers as files."""

import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import demo_services
import numpy as np
import pytest
from demo_services import EAST, NORTH, SOUTH, WELLS, WEST, Server, colour_at, tile_at
from osgeo import gdal, ogr
from PIL import Image
from pyproj import Transformer

from geodacat import secrets
from geodacat.crawl.readers import ReaderProcess
from geodacat.errors import Refused
from geodacat.online import plans
from geodacat.online.address import Access, Address, cleaned, is_service, joined
from geodacat.online.client import Online, Unanswered, keep_access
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
    kept: dict[str, str] = {}
    monkeypatch.setattr(secrets, "load", kept.get)
    monkeypatch.setattr(secrets, "save", kept.__setitem__)
    monkeypatch.setattr(secrets, "forget", lambda key: kept.pop(key, None))
    made = Online(tmp_path)
    yield made
    made.close()


def found(online: Online, reader: ReaderProcess, text: str) -> list[dict[str, Any]]:
    url, access = cleaned(text)
    return online.find(text, url, access, reader.ask)


@pytest.mark.parametrize(
    ("path", "kinds"),
    [
        ("/wms", ["wms"]),
        ("/wms?SERVICE=WMS&REQUEST=GetMap&LAYERS=a&BBOX=1,2,3,4", ["wms"]),
        ("/moved", ["wms"]),
        ("/wmts", ["wmts"]),
        ("/wfs", ["wfs"]),
        ("/api", ["features"]),
        ("/api/collections", ["features"]),
        ("/stac", ["stac"]),
        ("/xyz/{z}/{x}/{y}.png", ["tiles"]),
    ],
)
def test_an_address_says_what_it_offers(
    web: Server, online: Online, reader: ReaderProcess, path: str, kinds: list[str]
) -> None:
    services = found(online, reader, web.url + path)
    assert [one["kind"] for one in services] == kinds
    assert all(one["layers"] for one in services)
    assert all(agent.startswith("GeoDaCat/") for agent in web.agents)


@pytest.mark.parametrize(
    ("path", "said"),
    [("/page", "web page"), ("/nothing", "nothing at this address"), ("/secret", "password")],
)
def test_what_is_no_service_is_explained(
    web: Server, online: Online, reader: ReaderProcess, path: str, said: str
) -> None:
    with pytest.raises(Unanswered, match=said):
        found(online, reader, web.url + path)


def test_addresses_lose_their_secrets_and_what_belongs_to_one_request() -> None:
    url, access = cleaned(
        "https://ana:pw@Example.org/ows?map=/a/b.map&token=t1&service=WMS&request=GetMap&layers=x"
    )
    assert url == "https://example.org/ows?map=/a/b.map"
    assert access == Access("ana", "pw", {"token": "t1"})
    assert cleaned("tiles.example.org/{z}/{x}/{y}.png?apikey=k") == (
        "https://tiles.example.org/{z}/{x}/{y}.png", Access(keys={"apikey": "k"}),
    )  # fmt: skip
    for bad in ("file:///C:/Windows/win.ini", "ftp://example.org", "https://", "https://a b/c"):
        with pytest.raises(Refused):
            cleaned(bad)
    assert is_service("wms:https://example.org/ows") and not is_service(r"D:\wms")
    assert str(Address.parse("wfs:https://example.org/ows#a:b")) == "wfs:https://example.org/ows"


def test_a_stored_description_leads_to_the_server_that_it_names(
    web: Server, online: Online, reader: ReaderProcess
) -> None:
    other = web.url.replace("127.0.0.1", "localhost")
    assert found(online, reader, f"{web.url}/stored")[0]["address"] == f"{other}/wms"
    # A living service may name an address that works only for its owner.
    web.asked.clear()
    assert found(online, reader, f"{other}/wms")[0]["address"] == f"{other}/wms"
    assert any("REQUEST=GetMap" in one for one in web.asked)
    # A password stays with the server that it was given for.
    url, _ = cleaned(f"{web.url}/stored")
    kept = online.ask_service("wms", url, Access("ana", "pw"), reader.ask)
    assert kept["address"] == url


def test_a_wms_is_described(web: Server, online: Online, reader: ReaderProcess) -> None:
    service = found(online, reader, f"{web.url}/wms")[0]
    assert service["title"] == "Invented maps" and service["provider"] == "Office of Inventions"
    assert service["terms"] == "CC BY 4.0"
    cover, rain, roads = service["layers"]
    assert cover["folder"] == "Land\u2215water" and roads["folder"] == ""
    assert cover["abstract"] == "Forest and water" and cover["keywords"] == ["land cover"]
    assert cover["bbox"] == [WEST, SOUTH, EAST, NORTH]
    assert [style["name"] for style in cover["styles"]] == ["plain", "dark"]
    assert cover["queryable"] and not roads["queryable"]
    assert cover["credit"]["text"] == "Office of Inventions"
    assert rain["time"] == {"default": "2024-03-01", "values": ["2024-01-01/2024-03-01/P1D"]}


def add(online: Online, reader: ReaderProcess, kind: str, url: str) -> str:
    root = f"{kind}:{url}"
    online.service(root, reader.ask)
    return root


def looks_right(pixels: Any, bounds: tuple[float, ...], crs: str, within: float = 3) -> None:
    """Whether each place has its own colour."""
    height, width = pixels.shape[:2]
    x = bounds[0] + (np.arange(width) + 0.5) / width * (bounds[2] - bounds[0])
    y = bounds[3] - (np.arange(height) + 0.5) / height * (bounds[3] - bounds[1])
    lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(*np.meshgrid(x, y))
    red, green = colour_at(lon, lat)
    spare = 0.1
    inside = (lon > WEST + spare) & (lon < EAST - spare) & (lat > SOUTH + spare)
    inside &= lat < NORTH - spare
    assert inside.sum() > 200
    assert (pixels[inside][:, 3] > 250).all()
    assert np.abs(pixels[inside][:, 0].astype(float) - red[inside]).max() <= within
    assert np.abs(pixels[inside][:, 1].astype(float) - green[inside]).max() <= within


@pytest.mark.parametrize(
    ("kind", "path", "layer"),
    [
        ("wms", "/wms", "cover"),
        ("wms", "/degrees", "cover"),  # turned by us, with latitude first in its questions
        ("wms", "/steep", "roads"),
        ("wmts", "/wmts", "daily"),
        ("wmts", "/wmts", "degrees"),
        ("tiles", "/xyz/{z}/{x}/{y}.png", "tiles"),
    ],
)
def test_tiles_and_maps_lie_where_they_should(
    web: Server, online: Online, reader: ReaderProcess, kind: str, path: str, layer: str
) -> None:
    address = joined(add(online, reader, kind, web.url + path), layer)
    z = 7
    x, y = tile_at(-8, 40, z)
    made = online.tile(address, z, x, y, 256, Look(), reader.ask)
    assert made
    with Image.open(io.BytesIO(made[0])) as image:
        # Pictures that we packed lose a little.
        looks_right(np.asarray(image.convert("RGBA")), plans.web_tile(z, x, y), "EPSG:3857", 9)
    bounds = (480_000.0, 4_200_000.0, 700_000.0, 4_500_000.0)
    local = online.picture(address, "EPSG:32629", bounds, (700, 900), Look(), reader.ask)
    assert local.path
    source = gdal.Open(str(local.path))
    assert source.GetSpatialRef().GetAuthorityCode(None) == "32629"
    pixels = source.ReadAsArray().transpose(1, 2, 0)
    assert pixels.shape == (900, 700, 4)
    looks_right(pixels, bounds, "EPSG:32629", 4)


def test_a_tile_of_a_web_map_is_handed_on_as_it_is(
    web: Server, online: Online, reader: ReaderProcess
) -> None:
    address = joined(add(online, reader, "wmts", f"{web.url}/wmts"), "daily")
    x, y = tile_at(-8, 40, 6)
    made = online.tile(address, 6, x, y, 256, Look(time="2024-02-03"), reader.ask)
    assert made and made[1] == "image/png"
    assert web.asked[-1] == f"/tiles/2024-02-03/web/6/{y}/{x}.png"
    asked = len(web.asked)
    online.tile(address, 6, x, y, 256, Look(time="2024-02-03"), reader.ask)
    assert len(web.asked) == asked  # remembered
    assert online.tile(address, 6, 0, 0, 256, Look(), reader.ask) is None  # far from the layer
    assert len(web.asked) == asked


@pytest.mark.parametrize(
    ("kind", "path", "layer"),
    [
        ("wfs", "/wfs", "inv:wells"), ("wfs", "/gml", "inv:wells"),
        ("features", "/api", "wells"), ("stac", "/stac", "wells"),
    ],
)  # fmt: skip
def test_shapes_come_page_by_page(
    web: Server, online: Online, reader: ReaderProcess, kind: str, path: str, layer: str
) -> None:
    address = joined(add(online, reader, kind, web.url + path), layer)
    every = online.shapes(address, None, 10_000, reader.ask)
    assert every.path and not every.partial
    source = ogr.Open(str(every.path))
    shapes = source.GetLayer(0)
    assert shapes.GetFeatureCount() == WELLS
    x0, x1, y0, y1 = shapes.GetExtent()
    assert WEST < x0 < x1 < EAST and SOUTH < y0 < y1 < NORTH
    assert {f["number"] for f in shapes} == set(range(WELLS))
    part = online.shapes(address, (-9, 38, -8, 39), 10_000, reader.ask)
    assert part.path
    source = ogr.Open(str(part.path))
    assert 50 < source.GetLayer(0).GetFeatureCount() < 200
    first = online.shapes(address, None, 300, reader.ask)
    assert first.partial and first.path
    nothing = online.shapes(address, (10, 10, 11, 11), 300, reader.ask)
    assert nothing.path is None and not nothing.partial


def test_passwords_open_the_door_and_are_told_to_nobody(
    web: Server, online: Online, reader: ReaderProcess
) -> None:
    root = f"wms:{web.url}/secret"
    keep_access(root, Access("ana", "wässer"))
    assert online.service(root, reader.ask)["layers"]
    online.forget(root)
    keep_access(root, Access(keys={"token": "t0p"}))
    assert online.service(root, reader.ask)["layers"]
    assert "t0p" not in online.file_of(root).read_bytes().decode("latin-1")
    keep_access(root, Access(keys={"token": "wr0ng"}))
    with pytest.raises(Unanswered) as raised:
        online.renew(root, reader.ask)
    assert raised.value.status == 401 and "wr0ng" not in str(raised.value)


def test_what_a_service_complains_about_is_told(
    web: Server, online: Online, reader: ReaderProcess
) -> None:
    root = add(online, reader, "wms", f"{web.url}/wms")
    service = online.service(root, reader.ask)
    service["widest"] = None  # as if it did not mention its limit
    with pytest.raises(Unanswered, match="Too wide"):
        x, y = tile_at(-8, 40, 7)
        online.tile(joined(root, "cover"), 7, x, y, 512, Look(), reader.ask)


def test_legends_and_questions_about_a_place(
    web: Server, online: Online, reader: ReaderProcess
) -> None:
    address = joined(add(online, reader, "wms", f"{web.url}/wms"), "cover")
    legend = online.legend(address, Look(), reader.ask)
    assert legend and legend[1] == "image/png"
    lines = online.about_place(address, -8, 40, 7, Look(), reader.ask)
    assert lines == [["number", "7"], ["depth", "0.7"]]
    roads = joined(str(Address.parse(address)), "roads")
    assert online.about_place(roads, -8, 40, 7, Look(), reader.ask) is None
