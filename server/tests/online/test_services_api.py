"""Web services in the catalogue: added, scanned, looked at, changed and removed."""

import base64
import io
import json
import zipfile
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qsl
from xml.etree import ElementTree

import demo_services
import numpy as np
import pytest
from api_helpers import wait_for, wait_until_idle
from demo_services import EAST, NORTH, SOUTH, WELLS, WEST, Server, tile_at
from fastapi.testclient import TestClient
from PIL import Image

from geodacat import secrets
from geodacat.api.services import Services


@pytest.fixture
def web() -> Iterator[Server]:
    with demo_services.running() as server:
        yield server


@pytest.fixture(autouse=True)
def kept(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Instead of the real store of Windows."""
    found: dict[str, str] = {}
    monkeypatch.setattr(secrets, "load", found.get)
    monkeypatch.setattr(secrets, "save", found.__setitem__)
    monkeypatch.setattr(secrets, "forget", lambda key: found.pop(key, None))
    return found


def add(client: TestClient, kind: str, address: str, **more: Any) -> dict[str, Any]:
    answer = client.post("/api/online/services", json={"kind": kind, "address": address, **more})
    assert answer.status_code == 201, answer.text
    source: dict[str, Any] = wait_until_idle(client, answer.json()["id"])
    assert source["online"] and source["unreadable"] == 0, source
    return source


def layers(client: TestClient, source: dict[str, Any]) -> dict[str, dict[str, Any]]:
    found = client.get(f"/api/online/services/{source['id']}/layers").json()
    return {one["name"]: one for one in found}


def details(client: TestClient, uid: str) -> dict[str, Any]:
    found: dict[str, Any] = client.get(f"/api/datasets/{uid}").json()
    return found


def test_a_wms_from_address_to_map(client: TestClient, web: Server) -> None:
    found = client.post("/api/online/find", json={"address": f"{web.url}/wms?service=WMS"}).json()
    assert [(one["kind"], one["title"], one["known"]) for one in found] == [
        ("wms", "Invented maps", None)
    ]
    assert [one["title"] for one in found[0]["layers"]] == ["Land cover 2020", "Rain", "Roads"]
    source = add(
        client, found[0]["kind"], found[0]["address"], shelf="Nature",
        options={"layers": ["cover", "rain"]},
    )  # fmt: skip
    assert (source["service"], source["shelf"], source["datasets"]) == ("wms", "Nature", 2)
    assert source["name"] == "Invented maps" and source["to_draw"] == 0
    cover = layers(client, source)["cover"]
    assert (cover["title"], cover["folder"], cover["state"]) == (
        "Land cover 2020", "Land\u2215water", "ready",
    )  # fmt: skip
    about = details(client, cover["uid"])
    assert (about["format"], about["kind"], about["position"]) == ("WMS", "raster", "located")
    assert about["bounds"] == [WEST, SOUTH, EAST, NORTH] and about["crs_code"] == "EPSG:3857"
    assert about["full_path"] == f"wms:{web.url}/wms#cover"
    service = about["facts"]["service"]
    assert service["credit"] == "Office of Inventions" and service["terms"] == "CC BY 4.0"
    assert about["documents"][0]["content"]["abstract"] == ["Forest and water"]
    # Found by the words of its description, and by its year.
    hits = client.post("/api/search", json={"query": {"text": "forest"}}).json()
    assert [one["uid"] for one in hits["items"]] == [cover["uid"]]
    # Nothing was drawn, because nobody has looked. Now somebody has.
    wait_until_idle(client, source["id"])
    picture = client.get(f"/api/datasets/{cover['uid']}/preview")
    assert picture.status_code == 200, picture.text
    with Image.open(io.BytesIO(picture.content)) as image:
        pixels = np.asarray(image.convert("RGBA"))
    assert pixels[5, 5, 1] > 200 > 60 > pixels[-5, 5, 1]  # green in the north


def test_nothing_is_drawn_until_somebody_looks(client: TestClient, web: Server) -> None:
    source = add(client, "wms", f"{web.url}/wms")
    assert source["to_draw"] == 0
    assert not any("REQUEST=GetMap" in asked for asked in web.asked)


def test_tiles_legend_and_facts_of_a_layer(client: TestClient, web: Server) -> None:
    source = add(client, "wms", f"{web.url}/wms")
    uid = layers(client, source)["cover"]["uid"]
    x, y = tile_at(-8, 40, 8)
    tile = client.get(f"/api/online/layers/{uid}/tiles/8/{x}/{y}", params={"style": "dark"})
    assert tile.status_code == 200 and tile.headers["content-type"] == "image/png"
    assert "STYLES=dark" in web.asked[-1]
    assert client.get(f"/api/online/layers/{uid}/tiles/8/0/0").status_code == 204
    assert client.get(f"/api/online/layers/{uid}/tiles/8/999/0").status_code == 404
    legend = client.get(f"/api/online/layers/{uid}/legend")
    assert legend.status_code == 200 and legend.headers["content-type"] == "image/png"
    here = {"longitude": -8, "latitude": 40, "zoom": 8}
    facts = client.get(f"/api/online/layers/{uid}/place", params=here).json()
    assert facts["can_ask"] and facts["lines"][0] == {"name": "number", "value": "7"}
    web.down = True
    away = client.get(f"/api/online/layers/{uid}/tiles/9/{x * 2}/{y * 2}")
    assert away.status_code == 502 and "fault of its own" in away.json()["detail"]


@pytest.mark.parametrize(
    ("kind", "path"), [("wfs", "/wfs"), ("wfs", "/gml"), ("features", "/api"), ("stac", "/stac")]
)
def test_shapes_have_a_table_and_lie_on_the_map(
    client: TestClient, web: Server, kind: str, path: str
) -> None:
    source = add(client, kind, web.url + path)
    (well,) = layers(client, source).values()
    about = details(client, well["uid"])
    assert (about["kind"], about["geometry_type"]) == ("vector", "Point")
    assert about["feature_count"] == WELLS or (kind != "wfs" and about["feature_count"] is None)
    rows = client.get(f"/api/datasets/{well['uid']}/rows", params={"limit": 5}).json()
    names = [column["name"] for column in rows["columns"]]
    assert "number" in names and rows["total"] == WELLS and not rows["partial"]
    view = {"west": -9, "south": 38, "east": -8, "north": 39, "pixel": 0.001}
    shown = client.get(f"/api/datasets/{well['uid']}/features", params=view).json()
    assert 50 < len(shown["features"]) < 200
    empty = {"west": 20, "south": 0, "east": 21, "north": 1, "pixel": 0.001}
    nothing = client.get(f"/api/datasets/{well['uid']}/features", params=empty).json()
    assert nothing["features"] == []


def test_choosing_other_layers(client: TestClient, web: Server) -> None:
    source = add(client, "wms", f"{web.url}/wms", options={"layers": ["cover"]})
    uid = layers(client, source)["cover"]["uid"]
    client.put(f"/api/datasets/{uid}/details", json={})
    offer = client.get(f"/api/online/services/{source['id']}/offer").json()
    assert {one["name"] for one in offer} == {"cover", "rain", "roads"}
    change = {"layers": ["roads", "cover"], "name": "Maps", "shelf": "Work", "credit": "Us"}
    changed = client.patch(f"/api/online/services/{source['id']}", json=change)
    assert changed.status_code == 200, changed.text
    after = wait_until_idle(client, source["id"])
    assert (after["name"], after["shelf"], after["datasets"]) == ("Maps", "Work", 2)
    now = layers(client, source)
    assert now.keys() == {"cover", "roads"} and now["cover"]["uid"] == uid
    assert details(client, uid)["facts"]["service"]["credit"] == "Us"
    client.patch(f"/api/online/services/{source['id']}", json={"layers": ["roads"]})
    assert layers(client, source).keys() == {"roads"}


def test_a_service_that_is_silent_is_offline(client: TestClient, web: Server) -> None:
    source = add(client, "wms", f"{web.url}/wms")
    web.down = True
    client.post(f"/api/sources/{source['id']}/scan")
    after = wait_until_idle(client, source["id"])
    assert not after["online"] and after["missing"] == 0 and after["datasets"] == 3
    assert "fault of its own" in after["last_scan"]["problem"]
    web.down = False
    client.post(f"/api/sources/{source['id']}/scan")
    assert wait_until_idle(client, source["id"])["online"]


def test_passwords_stay_with_windows(client: TestClient, web: Server, kept: dict[str, str]) -> None:
    refused = client.post("/api/online/find", json={"address": f"{web.url}/secret"})
    assert refused.status_code == 400 and "password" in refused.json()["detail"]
    address = f"{web.url}/secret?token=t0p"
    source = add(client, "wms", address)
    assert source["path"] == f"wms:{web.url}/secret"
    service = client.get(f"/api/online/services/{source['id']}")
    assert service.json()["has_keys"] and "t0p" not in service.text
    assert json.loads(kept[source["path"]])["keys"] == {"token": "t0p"}
    services: Services = client.app.state.services  # type: ignore[attr-defined]
    assert services.catalogue
    with services.catalogue.read() as db:
        assert "t0p" not in "\n".join(db.iterdump())
    assert client.delete(f"/api/sources/{source['id']}").status_code == 204
    assert not kept


def test_a_key_in_the_pasted_address_is_not_lost(
    client: TestClient, web: Server, kept: dict[str, str]
) -> None:
    pasted = f"{web.url}/secret?token=t0p&request=GetCapabilities"
    found = client.post("/api/online/find", json={"address": pasted}).json()[0]
    assert "t0p" not in json.dumps(found)
    source = add(client, found["kind"], found["address"], pasted=pasted)
    assert json.loads(kept[source["path"]])["keys"] == {"token": "t0p"}
    client.delete(f"/api/sources/{source['id']}")
    # A key belongs to the server that it was pasted for, and to no other.
    elsewhere = pasted.replace("127.0.0.1", "127.0.0.3")
    service = {"kind": "wms", "address": f"{web.url}/secret", "pasted": elsewhere}
    assert client.post("/api/online/services", json=service).status_code != 201
    assert kept == {}


def test_map_tiles_are_told_what_they_are(client: TestClient, web: Server) -> None:
    address = web.url + "/xyz/{z}/{x}/{y}.png"
    (found,) = client.post("/api/online/find", json={"address": address}).json()
    assert found["kind"] == "tiles" and found["address"] == address
    options = {"title": "Our picture", "credit": "The office", "to_zoom": 12}
    source = add(client, "tiles", address, name="Our picture", options=options)
    (layer,) = layers(client, source).values()
    about = details(client, layer["uid"])
    assert about["name"] == "Our picture"
    assert about["facts"]["service"]["credit"] == "The office"
    assert about["facts"]["service"]["to_zoom"] == 12
    x, y = tile_at(-8, 40, 13)
    tile = client.get(f"/api/online/layers/{layer['uid']}/tiles/13/{x}/{y}")
    assert tile.status_code == 200 and tile.headers["content-type"] == "image/webp"
    assert web.asked[-1].startswith("/xyz/12/")


def on_a_page(client: TestClient, *uids: str, **change: Any) -> dict[str, Any]:
    made = client.post("/api/maps/from-datasets", json={"what": {"uids": list(uids)}})
    assert made.status_code in (200, 201), made.text
    found: dict[str, Any] = client.get(f"/api/maps/{made.json()['uid']}").json()
    return found


def picture_of(client: TestClient, page: dict[str, Any], pixels: int = 500) -> Any:
    body = {"document": page["document"], "frame": "main", "pixels": pixels}
    answer = client.post("/api/maps/draw/frame", json=body)
    assert answer.status_code == 200, answer.text
    assert answer.json()["problems"] == []
    with Image.open(io.BytesIO(base64.b64decode(answer.json()["image"]))) as image:
        return np.asarray(image.convert("RGBA"))


def test_web_layers_in_a_finished_map(client: TestClient, web: Server) -> None:
    cover = layers(client, add(client, "wms", f"{web.url}/wms"))["cover"]["uid"]
    wells = layers(client, add(client, "wfs", f"{web.url}/wfs"))["inv:wells"]["uid"]
    page = on_a_page(client, cover, wells)
    document = page["document"]
    # What covers everything lies lowest, and its credit stands on the page without being asked.
    assert [layer["kind"] for layer in document["layers"]] == ["vector", "raster"]
    pixels = picture_of(client, page)
    assert (pixels[..., 3] > 0).mean() > 0.1
    laid = client.post("/api/maps/draw/page", json={"document": document}).json()
    credit = next(part for part in laid["elements"] if part["id"] == "auto-credits")
    assert credit["width"] > 10
    document["layers"][0]["visible"] = False  # the points lie over the colours
    document["layers"][1]["web"] = {"style": "dark", "time": ""}
    picture_of(client, page)
    assert any("STYLES=dark" in asked for asked in web.asked)
    saved = client.put(
        f"/api/maps/{page['uid']}", json={"revision": page["revision"], "document": document}
    )
    assert saved.status_code == 200, saved.text
    state = client.post(
        "/api/maps/export", json={"map": page["uid"], "wishes": {"format": "png", "dpi": 100}}
    ).json()
    state = wait_for(
        lambda: (s := client.get(f"/api/maps/exports/{state['uid']}").json())["state"]
        != "running" and s
    )  # fmt: skip
    assert state["state"] == "ready" and state["problems"] == [], state
    data = client.get(f"/api/maps/exports/{state['uid']}/file").content
    with Image.open(io.BytesIO(data)) as image:
        printed = np.asarray(image.convert("RGB")).astype(int)
    # Green grows to the north, also across the strips in which the page is drawn.
    of_layer = printed[..., 2] == 40
    column = int(of_layer.sum(axis=0).argmax())
    inside = printed[of_layer[:, column], column]
    assert len(inside) > 100 and (np.diff(inside[:, 1]) <= 1).all()


def test_an_export_is_told_when_the_service_is_silent(client: TestClient, web: Server) -> None:
    cover = layers(client, add(client, "wms", f"{web.url}/wms"))["cover"]["uid"]
    page = on_a_page(client, cover)
    web.down = True
    body = {"document": page["document"], "frame": "main", "pixels": 400}
    answer = client.post("/api/maps/draw/frame", json=body).json()
    assert "fault of its own" in answer["problems"][0]["problem"]
    assert answer["problems"][0]["passing"]  # so the page asks again
    web.down = False
    assert client.post("/api/maps/draw/frame", json=body).json()["problems"] == []


def test_other_programs_are_told_the_address(client: TestClient, web: Server) -> None:
    found = {
        **layers(client, add(client, "wms", f"{web.url}/wms", options={"layers": ["cover"]})),
        **layers(client, add(client, "wmts", f"{web.url}/wmts", options={"layers": ["daily"]})),
        **layers(client, add(client, "wfs", f"{web.url}/wfs")),
        **layers(client, add(client, "features", f"{web.url}/api")),
        **layers(client, add(client, "tiles", web.url + "/xyz/{z}/{x}/{y}.png")),
    }
    what = {"uids": [one["uid"] for one in found.values()]}
    text = client.post("/api/lists", json={"format": "qlr", "what": what}).text
    root = ElementTree.fromstring(text.partition("\n")[2])
    sources = {
        layer.findtext("provider", "") + ":" + layer.findtext("layername", ""):
        layer.findtext("datasource", "") for layer in root.iter("maplayer")
    }  # fmt: skip
    cover = dict(parse_qsl(sources["wms:Land cover 2020"], keep_blank_values=True))
    assert cover["url"] == f"{web.url}/wms" and cover["layers"] == "cover"
    daily = dict(parse_qsl(sources["wms:Daily picture"], keep_blank_values=True))
    assert (daily["tileMatrixSet"], daily["styles"]) == ("web", "default")
    assert "typename='inv:wells'" in sources["WFS:Wells"] and "OAPIF:Wells" in sources
    data = client.post("/api/lists", json={"format": "stac", "what": what}).content
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        items = [json.loads(packed.read(name)) for name in packed.namelist()]
    links = [link for item in items for link in item.get("links", [])]
    assert {link["rel"] for link in links} >= {"wms", "wmts", "xyz"}
    rows = client.post("/api/lists", json={"format": "csv", "what": what}).text
    assert f"{web.url}/wfs" in rows and "wfs:http" not in rows


def test_shapes_of_a_service_can_be_taken_along(client: TestClient, web: Server) -> None:
    wells = layers(client, add(client, "wfs", f"{web.url}/wfs"))["inv:wells"]["uid"]
    cover = layers(client, add(client, "wms", f"{web.url}/wms"))["cover"]["uid"]
    body = {"what": {"uids": [wells, cover]}, "wishes": {"vector": "geojson"}}
    order = client.post("/api/orders", json=body)
    assert order.status_code in (200, 201, 202), order.text
    state = wait_for(
        lambda: (s := client.get(f"/api/orders/{order.json()['uid']}").json())["state"]
        != "running" and s
    )  # fmt: skip
    assert state["state"] == "ready", state
    assert "pictures" in state["failed"][0]["reason"]
    data = client.get(f"/api/orders/{state['uid']}/file").content
    assert data.count(b'"Feature"') == WELLS or data[:2] == b"PK"


def test_other_computers_cannot_add_services(client: TestClient, web: Server) -> None:
    guest = TestClient(client.app, base_url="http://127.0.0.1:8737", client=("192.0.2.7", 1))
    for path, body in (
        ("/api/online/find", {"address": f"{web.url}/wms"}),
        ("/api/online/services", {"address": f"{web.url}/wms", "kind": "wms"}),
    ):
        assert guest.post(path, json=body).status_code == 403
    assert web.asked == []
