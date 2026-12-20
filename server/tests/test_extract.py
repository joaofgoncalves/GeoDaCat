import http.server
import threading
from collections import defaultdict
from pathlib import Path

import fixtures
import pytest
from fixtures import Expected
from osgeo import gdal
from shapely.geometry import MultiPolygon, box

from geodacat.extract.model import Dataset, NotSpatial
from geodacat.extract.reader import fingerprint, read_asset, set_up_gdal
from geodacat.formats import FORMATS

Data = tuple[Path, list[Expected]]


@pytest.fixture(scope="module", autouse=True)
def gdal_as_in_a_reader() -> None:
    set_up_gdal()


def area(bounds: tuple[float, float, float, float]) -> MultiPolygon:
    """A box whose west is greater than its east runs across the 180th meridian."""
    west, south, east, north = bounds
    if west <= east:
        return MultiPolygon([box(*bounds)])
    return MultiPolygon([box(west, south, 180, north), box(-180, south, east, north)])


def check(dataset: Dataset, wanted: Expected) -> None:
    assert dataset.format == wanted.format
    assert dataset.kind == wanted.kind
    assert dataset.crs_code == wanted.crs
    assert dataset.placement == wanted.placement
    if wanted.count is not None:
        assert dataset.feature_count == wanted.count
    if wanted.geometry is not None:
        assert dataset.geometry_type == wanted.geometry
    shape = dataset.shape()
    assert (shape is not None) == (wanted.placement in ("placed", "doubtful"))
    if wanted.box:
        assert shape is not None
        assert shape.is_valid
        assert area(wanted.box).buffer(1e-5).contains(shape), shape.wkt[:300]


def test_every_dataset_is_read_as_expected_and_the_folder_is_untouched(data: Data) -> None:
    folder, expected = data
    before = fixtures.snapshot(folder)
    wanted: dict[str, dict[str, Expected]] = defaultdict(dict)
    for item in expected:
        wanted[item.path][item.layer] = item
    for path, layers in wanted.items():
        format_name = next(iter(layers.values())).format
        found = {d.layer: d for d in read_asset(folder / path, format_name)}
        assert set(found) == set(layers), path
        for layer, item in layers.items():
            check(found[layer], item)
    assert fixtures.snapshot(folder) == before


def test_the_fixtures_cover_the_formats(data: Data) -> None:
    """Those with a reader of their own are tested in test_solids.py and test_projects.py."""
    assert {item.format for item in data[1]} == {f.name for f in FORMATS if f.reads != "own"} - {
        "DXF"
    }


def test_files_without_maps_are_left_out(data: Data) -> None:
    folder = data[0] / "outros"
    for name, format_name in (
        ("package.json", "GeoJSON"),
        ("compras.csv", "CSV"),
        ("firmware.img", "Erdas Imagine"),
    ):
        with pytest.raises(NotSpatial):
            read_asset(folder / name, format_name)


def test_broken_files_are_errors(tmp_path: Path) -> None:
    formats = {".tif": "GeoTIFF", ".shp": "Shapefile", ".gpkg": "GeoPackage"}
    for name in fixtures.broken_files(tmp_path):
        with pytest.raises(RuntimeError):
            read_asset(tmp_path / name, formats[Path(name).suffix])


def test_a_file_cannot_make_us_use_the_network(tmp_path: Path) -> None:
    asked: list[str] = []

    class Trap(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_error(404)

        do_HEAD = do_GET

        def log_message(self, *args: object) -> None:
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Trap) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/secret.tif"
        link = tmp_path / "link.vrt"
        link.write_text(
            f"""<VRTDataset rasterXSize="10" rasterYSize="10">
            <VRTRasterBand dataType="Byte" band="1"><SimpleSource>
            <SourceFilename>/vsicurl/{url}</SourceFilename>
            </SimpleSource></VRTRasterBand></VRTDataset>""",
            encoding="utf-8",
        )
        try:
            read_asset(link, "Virtual dataset")
            gdal.Open(str(link)).ReadAsArray()
        except RuntimeError:
            pass
        server.shutdown()
    assert asked == []


def test_the_fingerprint_follows_the_content_not_the_name(tmp_path: Path) -> None:
    first, second = tmp_path / "a.bin", tmp_path / "b.bin"
    first.write_bytes(b"x" * 200_000 + b"end")
    second.write_bytes(first.read_bytes())
    assert fingerprint(first) == fingerprint(second)
    second.write_bytes(b"x" * 200_000 + b"End")
    assert fingerprint(first) != fingerprint(second)
