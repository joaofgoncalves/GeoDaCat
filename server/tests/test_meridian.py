"""Data on both sides of the antimeridian."""

import io
from pathlib import Path

import fixtures
import numpy as np
import pytest
import shapely
from api_helpers import BASE, HOST, wait_until_idle
from fastapi.testclient import TestClient
from osgeo import gdal
from PIL import Image

from geodacat import geometry
from geodacat.api.app import create_app
from geodacat.config import Settings
from geodacat.preview import vector
from geodacat.preview.image import Output


def test_data_on_both_sides_of_the_antimeridian_lies_together(tmp_path: Path) -> None:
    west = "((177 -19, 180 -19, 180 -16, 177 -16, 177 -19))"
    east = "((-180 -19, -178 -19, -178 -16, -180 -16, -180 -19))"
    fixtures.write_vector(
        tmp_path / "zone.gpkg", "GPKG", {"zone": [f"MULTIPOLYGON ({west},{east})"]}, 4326
    )
    around = [f"POINT ({lon} {lat})" for lon in range(-170, 180, 20) for lat in (-60, 60)]
    fixtures.write_vector(tmp_path / "world.gpkg", "GPKG", {"world": around}, 4326)
    found = {}
    for name in ("zone", "world"):
        with gdal.OpenEx(str(tmp_path / f"{name}.gpkg")) as ds:
            picture = vector.draw(ds.GetLayer(0), Output(), "EPSG:4326")
        placed = geometry.place_shape(picture.outline, "EPSG:4326")
        assert placed is not None
        found[name] = geometry.around(shapely.bounds(shapely.get_parts(placed)))
        if name == "zone":
            image = np.asarray(Image.open(io.BytesIO(picture.data)).convert("RGBA"))
            assert (image[:, :, 3] > 0).mean() > 0.4
            assert min(x for x, _ in picture.corners) > 170
    assert found["zone"] == pytest.approx((177, -19, -178, -16), abs=0.2)
    west_edge, _, east_edge, _ = found["world"]
    assert east_edge - west_edge > 300


def test_its_bounds_are_told_as_they_are(tmp_path: Path) -> None:
    data = tmp_path / "data"
    west = "((177 -19, 180 -19, 180 -16, 177 -16, 177 -19))"
    east = "((-180 -19, -178 -19, -178 -16, -180 -16, -180 -19))"
    zone = [f"MULTIPOLYGON ({west},{east})"]
    fixtures.write_vector(data / "zone.gpkg", "GPKG", {"zone": zone}, 4326)
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(data)}).json()["id"]
        wait_until_idle(client, source)
        item = client.post("/api/search", json={}).json()["items"][0]
        expected = pytest.approx([177, -19, -178, -16], abs=0.2)
        assert client.get(f"/api/datasets/{item['uid']}").json()["bounds"] == expected
        assert client.post("/api/search/map", json={}).json()["bounds"] == expected
        found = client.get("/stac/search").json()["features"][0]
        assert found["bbox"] == expected  # as the standard wants it
        for wanted, count in (((179, -18, -179, -17), 1), ((-10, -18, 10, -17), 0)):
            box = ",".join(map(str, wanted))
            assert client.get(f"/stac/search?bbox={box}").json()["numberMatched"] == count
