"""Maps as files: exact sizes, large pages in strips, and stopping."""

import io
import re
import sys
import time
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

import fixtures
import numpy as np
import pytest
from api_helpers import BASE, GUEST, HOST, wait_for, wait_until_idle
from fastapi.testclient import TestClient
from PIL import Image
from pyproj import Transformer

from geodacat.api.app import create_app
from geodacat.composer import draw, export
from geodacat.composer.export import Exports, Wishes
from geodacat.composer.frames import Frame
from geodacat.config import Settings
from geodacat.errors import Refused

TROUBLED = (sys.executable, str(Path(__file__).parents[1] / "crawl/troubled_reader.py"))
CENTRE = Transformer.from_crs("EPSG:3763", "EPSG:4326", always_xy=True).transform(
    fixtures.LISBON[0] + 500, fixtures.LISBON[1] - 250
)


def test_a_png_is_written_in_pieces() -> None:
    pieces = [np.full((3, 4, 4), (10, 20, 30, 255), np.uint8),
              np.full((2, 4, 4), (40, 50, 60, 128), np.uint8)]  # fmt: skip
    out = io.BytesIO()
    draw.write_png(out, pieces, 4, 5, 300, alpha=True, texts={"Title": "Mapa ã", "Author": ""})
    image = Image.open(io.BytesIO(out.getvalue()))
    assert (image.size, image.mode) == ((4, 5), "RGBA")
    assert image.info["dpi"] == pytest.approx((300, 300), abs=0.1)
    assert image.info["Title"] == "Mapa ã" and "Author" not in image.info
    assert np.asarray(image)[4, 0].tolist() == [40, 50, 60, 128]
    plain = io.BytesIO()
    draw.write_png(plain, pieces[:1], 4, 3, 96)
    assert Image.open(io.BytesIO(plain.getvalue())).mode == "RGB"


def test_large_pages_get_pictures_of_lower_resolution_in_bands() -> None:
    a0 = {"frames": [{"id": "m", "box": {"width": 800, "height": 1150}, "centre": [0, 0],
                      "scale": 1e6}]}  # fmt: skip
    from geodacat.composer.model import MapDocument

    dpi = export.picture_dpi(MapDocument.model_validate(a0))
    assert 200 < dpi < 300
    parts = export.pdf_parts(Frame("EPSG:3763", (-8.4, 41.5), 1e6, 800, 1150), dpi)
    assert sum(part[3] for part in parts) == pytest.approx(1150)
    for _, _, width, height in parts:
        assert width / 25.4 * dpi * height / 25.4 * dpi <= export.PART


# ---------- through the server ----------


class Desk:
    def __init__(self, client: TestClient, uids: dict[str, str]) -> None:
        self.client, self.uids = client, uids

    def send(self, method: str, address: str, status: int = 200, body: Any = None) -> Any:
        answer = self.client.request(method, f"/api/{address}", json=body)
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    def map_of(self, *names: str, height: float = 148) -> str:
        layers = [{"id": f"l{i}", "kind": "raster", "dataset": self.uids.get(name, str(uuid4())),
                   "name": name} for i, name in enumerate(names)]  # fmt: skip
        document = {
            "page": {"width": 210, "height": height, "margin": 10},
            "layers": layers,
            "frames": [{"id": "main", "box": {"anchor": "top-left", "dy": 10, "width": 190,
                                              "height": height - 40},
                        "centre": list(CENTRE), "scale": 10_000}],
            "elements": [{"id": "t", "kind": "title", "text": "Relevo", "size": 12},
                         {"id": "b", "kind": "scale_bar", "frame": "main",
                          "box": {"anchor": "bottom-left"}}],
        }  # fmt: skip
        return str(
            self.send("POST", "maps", 201, {"name": "Relevo/2024", "document": document})["uid"]
        )

    def export(self, uid: str, **wishes: Any) -> dict[str, Any]:
        started = self.send("POST", "maps/export", 202, {"map": uid, "wishes": wishes})
        assert started["state"] == "running"

        def done() -> dict[str, Any] | None:
            state: dict[str, Any] = self.send("GET", f"maps/exports/{started['uid']}")
            return state if state["state"] != "running" else None

        found: dict[str, Any] = wait_for(done, 60)
        return found


@pytest.fixture
def desk(tmp_path: Path) -> Iterator[Desk]:
    data = tmp_path / "Dados"
    fixtures.write_raster(data / "relevo.tif")
    fixtures.write_raster(data / "hang.tif")
    fixtures.write_vector(
        data / "areas.shp",
        "ESRI Shapefile",
        {
            "areas": [
                "POLYGON ((0 0,200 0,200 100,0 100,0 0))",
                "POLYGON ((300 200,400 200,400 500,300 200))",
            ]
        },
    )
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(data)}).json()["id"]
        wait_until_idle(client, source)
        items = client.post("/api/search", json={}).json()["items"]
        yield Desk(client, {item["name"]: item["uid"] for item in items})


def test_a_png_has_its_exact_size_and_strips_fit_together(desk: Desk) -> None:
    uid = desk.map_of("relevo", height=200)
    state = desk.export(uid, format="png", dpi=300)
    assert state["state"] == "ready" and state["file"] == "Relevo_2024.png"
    answer = desk.client.get(f"/api/maps/exports/{state['uid']}/file")
    assert answer.headers["content-type"] == "image/png"
    image = Image.open(io.BytesIO(answer.content))
    assert image.size == (2480, 2362) and image.mode == "RGB"  # 210 by 200 mm
    assert image.info["dpi"] == pytest.approx((300, 300), abs=0.1)
    pixels = np.asarray(image).astype(int)
    seam = round(len(pixels) / 2 / export.STRIP_ROWS) * export.STRIP_ROWS  # inside the raster
    assert (pixels[seam - 1, 600:1800] != 255).any() and (pixels[seam, 600:1800] != 255).any()
    assert np.abs(pixels[seam - 1, 600:1800] - pixels[seam, 600:1800]).mean() < 8


def test_a_pdf_has_its_size_sharp_texts_and_names_what_is_missing(desk: Desk) -> None:
    uid = desk.map_of("relevo", "gone")
    state = desk.export(uid, format="pdf", dpi=150, title="Relevo de Lisboa")
    assert state["state"] == "ready" and state["dpi"] == 150
    assert state["problems"] == [{"layer": "gone", "problem": "The data cannot be reached at the "
                                  "moment."}]  # fmt: skip
    raw = desk.client.get(f"/api/maps/exports/{state['uid']}/file").content
    # Most objects lie in compressed streams.
    found = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
    made = raw + b"".join(zlib.decompress(s) for s in found if s[:1] == b"x")
    box = re.search(rb"/MediaBox \[ ?0 0 ([\d.]+) ([\d.]+) ?\]", made)
    assert box and (float(box[1]), float(box[2])) == pytest.approx((595.28, 419.53), abs=0.01)
    assert b"/Title (Relevo de Lisboa)" in made and b"/Author" not in made
    assert b"/Subtype /Image" in made and b"/FontFile" in made


def test_an_export_can_be_stopped(desk: Desk) -> None:
    services = desk.client.app.state.services  # type: ignore[attr-defined]
    exports = Exports(services.catalogue, command=TROUBLED, limit=60)
    uid = desk.map_of("hang")
    progress = exports.begin(uid, Wishes(format="png", dpi=96))
    folder = exports.home / progress.uid
    wait_for(lambda: exports.layers is not None and folder.exists(), 30)
    time.sleep(1)
    exports.cancel(progress.uid)
    wait_for(lambda: progress.finished, 20)
    assert progress.state == "cancelled" and progress.file is None
    assert not folder.exists()
    exports.stop()


def test_no_more_exports_than_can_wait(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    services = desk.client.app.state.services  # type: ignore[attr-defined]
    exports = Exports(services.catalogue, command=TROUBLED, limit=60)
    monkeypatch.setattr(export, "WAITING", 2)
    uid = desk.map_of("hang")
    for _ in range(2):
        exports.begin(uid, Wishes(format="png", dpi=96))
    with pytest.raises(Refused, match="exported already"):
        exports.begin(uid, Wishes(format="png", dpi=96))
    exports.stop()


def test_others_may_export_and_fetch(desk: Desk) -> None:
    uid = desk.map_of("relevo")
    desk.send("PATCH", "network", body={"changes_from_host_only": True})
    guest = TestClient(desk.client.app, base_url=BASE, client=GUEST)
    started = guest.post("/api/maps/export", json={"map": uid, "wishes": {"dpi": 72}})
    assert started.status_code == 202
    state = wait_for(lambda: (s := guest.get(f"/api/maps/exports/{started.json()['uid']}").json())
                     ["state"] == "ready" and s, 60)  # fmt: skip
    assert guest.get(f"/api/maps/exports/{state['uid']}/file").status_code == 200
    desk.send("POST", "maps/export", 404, {"map": str(uuid4())})
    desk.send("GET", f"maps/exports/{uuid4()}", 404)


def test_extra_formats_and_position(desk: Desk, tmp_path: Path) -> None:
    from xml.etree import ElementTree

    from osgeo import gdal

    uid = desk.map_of("relevo")

    def update(crs: str) -> None:
        opened = desk.send("GET", f"maps/{uid}")
        doc = opened["document"]
        doc["frames"][0].update(crs=crs, basemap="outline")
        desk.send("PUT", f"maps/{uid}", body={"revision": opened["revision"], "document": doc})

    update("EPSG:3763")

    def file(kind: str) -> bytes:
        state = desk.export(uid, format=kind, dpi=135, title="<hills> & rivers")
        assert state["state"] == "ready", state
        response = desk.client.get(f"/api/maps/exports/{state['uid']}/file")
        assert response.headers["content-type"].startswith("image/" + kind)
        return response.content

    xml = ElementTree.fromstring(file("svg"))
    assert any(e.tag.endswith("path") for e in xml.iter())
    assert "Natural Earth" in "".join(xml.itertext())
    image = Image.open(io.BytesIO(file("jpeg")))
    assert image.size == draw.size_in_pixels(210, 148, 135)
    assert image.info["dpi"] == (135, 135) and b"Natural Earth" in image.info["comment"]
    result = tmp_path / "page.tiff"
    result.write_bytes(file("tiff"))
    with gdal.Open(str(result)) as ds:
        assert ds.GetSpatialRef().GetAuthorityCode(None) == "3763"
        assert "Natural Earth" in ds.GetMetadataItem("TIFFTAG_IMAGEDESCRIPTION")
        centre = gdal.ApplyGeoTransform(ds.GetGeoTransform(), 105 * 135 / 25.4, 74 * 135 / 25.4)
        assert centre == pytest.approx(
            (fixtures.LISBON[0] + 500, fixtures.LISBON[1] - 250), abs=0.01
        )
    update("EPSG:4326")
    result.write_bytes(file("tiff"))
    with gdal.Open(str(result)) as ds:
        assert ds.GetSpatialRef() is None and ds.GetGeoTransform(can_return_null=True) is None


def test_print_findings(desk: Desk) -> None:
    uid = desk.map_of("gone", "relevo")
    opened = desk.send("GET", f"maps/{uid}")
    doc = opened["document"]
    doc["frames"][0].update(basemap="outline", scale=100)
    doc["elements"][0]["size"] = 5
    doc["elements"].extend(
        [
            dict(id="extra", kind="text", text="Second"),
            dict(id="off", kind="text", text="Off", box={"dx": -42}),
        ]
    )
    desk.send("PUT", f"maps/{uid}", body={"revision": opened["revision"], "document": doc})
    issues = desk.send("POST", "maps/check", body={"map": uid})
    assert {"credits", "outside", "overlap", "missing", "small", "coarse"} <= {
        i["reason"] for i in issues
    }


@pytest.mark.parametrize("fmt", ["ECW", "MrSID"])
def test_borrowed_window(tmp_path: Path, fmt: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from geodacat.extract import borrowed

    def tool(command: str, driver: str, *args: str) -> bytes:
        assert command == "gdalwarp" and driver == borrowed.PLUGINS[fmt]
        assert args[args.index("-r") + 1] == "bilinear"
        start = args.index("-ts") + 1
        assert args[start : start + 2] == ("102", "52")
        assert list(map(float, args[args.index("-te") + 1 : args.index("-ts")])) == [
            -1,
            -1,
            101,
            51,
        ]
        fixtures.write_raster(Path(args[-1]))
        return b""

    monkeypatch.setattr(borrowed, "run", tool)
    ds, output = borrowed.window(
        tmp_path / "invented", fmt, "EPSG:3763", "EPSG:32629", (0, 0, 100, 50), (100, 50), False
    )
    assert ds.RasterCount
    ds = None
    output.unlink()


def test_poster_limits() -> None:
    for w, h, dpi in [(1189, 841, 300), (297, 210, 600)]:
        x, y = draw.size_in_pixels(w, h, dpi)
        assert x * export.STRIP_ROWS < 6_000_000 and y > export.STRIP_ROWS


def series_map(desk: Desk) -> str:
    document = {
        "layers": [{"id": "areas", "kind": "vector", "dataset": desk.uids["areas"]}],
        "frames": [
            {
                "id": "main",
                "box": {"width": 170, "height": 120, "dy": 18},
                "centre": list(CENTRE),
                "scale": 10000,
            }
        ],
        "elements": [{"id": "t", "kind": "title", "text": "Area {series}"}],
    }
    return str(desk.send("POST", "maps", 201, {"name": "Series", "document": document})["uid"])


def test_series(desk: Desk) -> None:
    uid = series_map(desk)
    for fmt in ("pdf", "png"):
        state = desk.export(uid, format=fmt, dpi=72, series={"layer": "areas"})
        assert state["state"] == "ready" and not state["problems"], state
        file = desk.client.get(f"/api/maps/exports/{state['uid']}/file")
        if fmt == "pdf":
            streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", file.content, re.DOTALL)
            raw = file.content + b"".join(zlib.decompress(s) for s in streams if s[:1] == b"x")
            assert len(re.findall(rb"/Type /Page\b", raw)) == 2
        else:
            assert file.headers["content-type"] == "application/zip"
            with ZipFile(io.BytesIO(file.content)) as bundle:
                assert bundle.namelist() == ["001-0.png", "002-1.png"]
                first, second = [
                    np.asarray(Image.open(io.BytesIO(bundle.read(n)))) for n in bundle.namelist()
                ]
                assert (first != second).sum() > 5000
    state = desk.export(
        uid,
        format="svg",
        series={"layer": "areas", "field": "nome", "group": True, "fade": True, "fixed": True},
    )
    assert state["state"] == "ready", state
    with ZipFile(
        io.BytesIO(desk.client.get(f"/api/maps/exports/{state['uid']}/file").content)
    ) as z:
        assert len(z.namelist()) == 1
    assert desk.send("GET", f"maps/{uid}")["document"]["elements"][0]["text"] == "Area {series}"


def test_series_limit() -> None:
    from osgeo import ogr

    from geodacat.composer.series import Series, collect

    ds = ogr.GetDriverByName("Memory").CreateDataSource("")
    layer = ds.CreateLayer("areas", geom_type=ogr.wkbPoint)
    feature = ogr.Feature(layer.GetLayerDefn())
    feature.SetGeometry(ogr.CreateGeometryFromWkt("POINT (0 1)"))
    for _ in range(501):
        feature.SetFID(-1)
        layer.CreateFeature(feature)
    assert collect(layer, "EPSG:4326", Series(layer="areas"))["status"] == "overflow"


def test_series_cancel_discards_partial_zip(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    from threading import Event

    services = desk.client.app.state.services  # type: ignore[attr-defined]
    exports = Exports(services.catalogue)
    started, resume = Event(), Event()
    original = export.write

    def pause(*args: Any, **kwargs: Any) -> None:
        original(*args, **kwargs)
        started.set()
        resume.wait(20)

    monkeypatch.setattr(export, "write", pause)
    progress = exports.begin(
        series_map(desk),
        Wishes.model_validate({"format": "png", "dpi": 72, "series": {"layer": "areas"}}),
    )
    try:
        assert started.wait(20)
        exports.cancel(progress.uid)
    finally:
        resume.set()
    wait_for(lambda: progress.finished and not (exports.home / progress.uid).exists(), 20)
    assert progress.state == "cancelled" and progress.file is None
    exports.stop()


def test_series_across_the_antimeridian() -> None:
    from osgeo import ogr

    from geodacat.composer.series import Area, Series, collect

    ds = ogr.GetDriverByName("Memory").CreateDataSource("")
    layer = ds.CreateLayer("areas", geom_type=ogr.wkbUnknown)
    layer.CreateField(ogr.FieldDefn("name", ogr.OFTString))
    west = "((177 -19, 180 -19, 180 -16, 177 -16, 177 -19))"
    east = "((-180 -19, -178 -19, -178 -16, -180 -16, -180 -19))"
    for name, shape in (
        ("Fiji", f"MULTIPOLYGON ({west}, {east})"),
        ("Two halves", f"POLYGON {west}"),
        ("Two halves", f"POLYGON {east}"),
    ):
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetField("name", name)
        feature.SetGeometry(ogr.CreateGeometryFromWkt(shape))
        layer.CreateFeature(feature)
    found = collect(layer, "EPSG:4326", Series(layer="areas", field="name", group=True))["areas"]
    assert [Area(**one).title for one in found] == ["Fiji", "Two halves"]
    assert all(one["bounds"] == (177, -19, -178, -16) for one in found)
