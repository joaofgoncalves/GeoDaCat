"""GIS projects, drawings, building models, and formats that QGIS reads for us."""

import io
import json
import shutil
import struct
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import fixtures
import pytest
from api_helpers import BASE, HOST, Scanned, wait_until_idle
from fastapi.testclient import TestClient
from osgeo import ogr
from PIL import Image

from geodacat.api.app import create_app
from geodacat.catalog import uses
from geodacat.config import Settings
from geodacat.extract import borrowed, drawings, projects
from geodacat.extract.model import Dataset
from geodacat.extract.reader import draw_preview, read_asset, set_up_gdal
from geodacat.preview.image import NoPreview, Output

SECRET = "t0psecret"


def qgis_text() -> str:
    def layer(name: str, provider: str, source: str, kind: str = "vector") -> str:
        source = source.replace("&", "&amp;").replace("<", "&lt;")
        return (f'<maplayer type="{kind}"><layername>{name}</layername><provider>{provider}'
                f"</provider><datasource>{source}</datasource></maplayer>")  # fmt: skip

    layers = [
        layer("Parcels", "ogr", "../data/town.gpkg|layername=parcels|subset=x > 1"),
        layer("Heights", "gdal", "../data/heights.tif", "raster"),
        layer("Gone", "ogr", "../data/gone.shp"),
        layer("Stations", "delimitedtext", "file:../data/with%20space.csv?delimiter=,&xField=x"),
        layer("Owners", "postgres", f"dbname='gis' host=db.example.org port=5432 user='me' "
              f'password=\'{SECRET}\' key=\'id\' table="public"."owners" (geom)'),
        layer("Photo", "wms", f"contextualWMSLegend=0&url=https://me:{SECRET}@maps.example.org/wms"
              f"?key={SECRET}&layers=a", "raster"),
        layer("Notes", "memory", "Point?crs=EPSG:4326"),
    ]  # fmt: skip
    return f"""<qgis version="3.44.1-Solothurn" projectname=""><title>Flood study</title>
      <projectCrs><spatialrefsys><authid>EPSG:3763</authid></spatialrefsys></projectCrs>
      <mapcanvas name="theMapCanvas"><extent><xmin>-90000</xmin><ymin>-102000</ymin>
      <xmax>-85000</xmax><ymax>-98000</ymax></extent></mapcanvas>
      <projectlayers>{"".join(layers)}</projectlayers></qgis>"""


def pro_map() -> dict[str, Any]:
    def layer(name: str, factory: str, text: str, dataset: str) -> dict[str, Any]:
        connection = {"type": "CIMStandardDataConnection", "workspaceConnectionString": text,
                      "workspaceFactory": factory, "dataset": dataset}  # fmt: skip
        return {"type": "CIMFeatureLayer", "name": name,
                "featureTable": {"type": "CIMFeatureTable", "dataConnection": connection}}  # fmt: skip  # noqa: E501

    return {
        "type": "CIMMap", "name": "Map",
        "defaultExtent": {"xmin": -90000, "ymin": -102000, "xmax": -85000, "ymax": -98000},
        "spatialReference": {"wkid": 102100, "latestWkid": 3763},
        "layers": [
            layer("Roads", "Shapefile", r"DATABASE=..\data", "roads"),
            layer("Trees", "FileGDB", r"DATABASE=.\own.gdb", "trees"),
            layer("Tax", "SDE", f"SERVER=sql.example.org;DATABASE=city;USER=me;PASSWORD={SECRET}",
                  "city.tax"),
            {"type": "CIMRasterLayer", "name": "Dem",
             "dataConnection": {"workspaceConnectionString": r"DATABASE=C:\far\away",
                                "workspaceFactory": "Raster", "dataset": "dem.tif"}},
        ],
    }  # fmt: skip


def ifc_text(mapped: bool) -> str:
    survey = """#8=IFCPROJECTEDCRS('EPSG:3763','',$,$,$,$,$);
    #9=IFCMAPCONVERSION(#5,#8,-87000.,-100000.,12.5,1.,0.,1.);"""
    return f"""ISO-10303-21;
    HEADER;FILE_DESCRIPTION(('ViewDefinition'),'2;1');
    FILE_NAME('house.ifc','2024-01-01',('A, B'),(''),'x','Revit (PT), 2024','');
    FILE_SCHEMA(('IFC4'));ENDSEC;DATA;
    #1=IFCPROJECT('0x',#2,'Escola B\\X2\\00E1\\X0\\sica',$,$,$,$,(#5),#7);
    #3=IFCSITE('1x',#2,'Site',$,$,#4,$,$,.ELEMENT.,(38,42,30,500000),(-9,-8,-24,0),60.,$,$);
    {survey if mapped else ""}
    #20=IFCWALL('a',$,$,$,$,$,$,$);
    #21=IFCWALLSTANDARDCASE('b',$,$,$,$,$,$,$);
    #22=IFCDOOR('c',$,$,$,$,$,$,$,$,$);ENDSEC;END-ISO-10303-21;"""


def write_dwg(path: Path, kind: int) -> None:
    """The beginning of a drawing, with a picture of 40 by 30 pixels."""
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 30)).save(out, "BMP" if kind == 2 else "PNG")
    picture = out.getvalue()[14:] if kind == 2 else out.getvalue()
    at = 0x80
    table = struct.pack("<BBII", 1, kind, at + 16 + 4 + 1 + 9, len(picture))
    data = bytearray(at) + bytes(16) + struct.pack("<I", 0) + table + picture
    data[:6], data[0x0D:0x11] = b"AC1032", struct.pack("<I", at)
    path.write_bytes(data)


def build(root: Path) -> None:
    data, work = root / "data", root / "work"
    for folder in (data, work):
        folder.mkdir(parents=True)
    fixtures.write_vector(
        data / "town.gpkg", "GPKG", {"parcels": fixtures.SHAPE, "other": fixtures.SHAPE}
    )
    fixtures.write_vector(data / "roads.shp", "ESRI Shapefile", {"roads": fixtures.SHAPE})
    fixtures.write_raster(data / "heights.tif")
    (data / "with space.csv").write_text("x,y,name\n-9.14,38.76,a\n")
    with zipfile.ZipFile(work / "Flood.qgz", "w") as pack:
        pack.writestr("Flood.qgs", qgis_text())
    (work / "plain.qgs").write_text(qgis_text(), encoding="utf-8")
    with zipfile.ZipFile(work / "Pro.aprx", "w") as pack:
        pack.writestr("GISProject.json", json.dumps({"type": "CIMGISProject", "version": "3.2"}))
        pack.writestr("map/map.json", json.dumps(pro_map()))
    old = """<CIMFeatureLayer xmlns:xsi="i" xmlns:typens="t" xsi:type="typens:CIMFeatureLayer">
      <Name>Roads</Name><FeatureTable xsi:type="typens:CIMFeatureTable">
      <DataConnection xsi:type="typens:CIMStandardDataConnection">
      <WorkspaceConnectionString>DATABASE=..\\data</WorkspaceConnectionString>
      <WorkspaceFactory>Shapefile</WorkspaceFactory><Dataset>roads.shp</Dataset>
      </DataConnection></FeatureTable></CIMFeatureLayer>"""
    with zipfile.ZipFile(work / "Older.aprx", "w") as pack:
        pack.writestr("map/roads.xml", old)
    text = "junk\0" + r"D:\GIS\roads.shp" + "\0x" + r"\\NAS\maps\dem.tif" + "\0"
    (work / "Arc.mxd").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + text.encode("utf-16-le"))
    (root / "school.ifc").write_text(ifc_text(True))
    (root / "site.ifc").write_text(ifc_text(False))
    write_dwg(root / "plan.dwg", 6)
    write_dwg(root / "bitmap.dwg", 2)
    drawing = ogr.GetDriverByName("DXF").CreateDataSource(str(root / "plan.dxf"))
    layer = drawing.CreateLayer("entities")
    for name, wkt in (
        ("WALLS", "LINESTRING (0 0, 10 0, 10 8, 0 8, 0 0)"),
        ("DOORS", "POINT (5 0)"),
    ):
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetField("Layer", name)
        feature.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
        layer.CreateFeature(feature)
    feature = layer = drawing = None


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    set_up_gdal()
    root = tmp_path_factory.mktemp("Câmara")
    build(root)
    return root


def read(path: Path, name: str) -> Dataset:
    (found,) = read_asset(path, name)
    assert SECRET not in json.dumps(found.to_json())
    return found


@pytest.mark.parametrize("name", ["Flood.qgz", "plain.qgs"])
def test_a_qgis_project_names_its_data(folder: Path, name: str) -> None:
    found = read(folder / "work" / name, "QGIS project")
    assert (found.kind, found.placement, found.facts["title"]) == (
        "project",
        "placed",
        "Flood study",
    )
    layers = {layer["name"]: layer for layer in found.facts["layers"]}
    data = folder / "data"
    assert layers["Parcels"]["path"] == str(data / "town.gpkg")
    assert layers["Parcels"]["inside"] == "parcels"
    assert layers["Heights"]["path"] == str(data / "heights.tif")
    assert layers["Stations"]["path"] == str(data / "with space.csv")
    assert (layers["Owners"]["where"], layers["Owners"]["inside"]) == ("db.example.org/gis",
                                                                      "public.owners")  # fmt: skip
    assert layers["Photo"]["where"] == "https://maps.example.org/wms"
    assert layers["Notes"]["path"] is None


def test_arcgis_projects_of_both_generations(folder: Path) -> None:
    found = read(folder / "work/Pro.aprx", "ArcGIS project")
    assert (found.placement, found.crs_code, found.facts["maps"]) == ("placed", "EPSG:3763", 1)
    layers = {layer["name"]: layer for layer in found.facts["layers"]}
    assert len(layers) == 4
    assert layers["Roads"]["path"] == str(folder / "data/roads.shp")
    assert (layers["Trees"]["path"], layers["Trees"]["inside"]) == (
        str(folder / "work/own.gdb"), "trees",
    )  # fmt: skip
    assert layers["Tax"]["where"] == "sql.example.org/city"
    assert layers["Dem"]["path"] == r"C:\far\away\dem.tif"
    (old,) = read(folder / "work/Older.aprx", "ArcGIS project").facts["layers"]
    assert (old["name"], old["path"]) == ("Roads", str(folder / "data/roads.shp"))


def test_paths_in_an_arcmap_document(folder: Path) -> None:
    found = read(folder / "work/Arc.mxd", "ArcMap document")
    assert {layer["path"] for layer in found.facts["layers"]} == {
        r"D:\GIS\roads.shp", r"\\NAS\maps\dem.tif",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("written", "expected"),
    [("../a/b.shp", r"D:\x\a\b.shp"), ("./c.tif", r"D:\x\y\c.tif"), ("E:/q.tif", r"E:\q.tif"),
     ("file:///E:/my%20data/q.csv", r"E:\my data\q.csv"), (r"\\NAS\a\..\b.tif", r"\\NAS\a\b.tif")],
)  # fmt: skip
def test_paths_are_made_whole(written: str, expected: str) -> None:
    assert projects.absolute(Path(r"D:\x\y"), written) == expected


def test_a_building_model_says_where_it_stands(folder: Path) -> None:
    found = read(folder / "school.ifc", "IFC")
    assert (found.kind, found.placement, found.crs_code) == ("cad", "placed", "EPSG:3763")
    assert found.facts["title"] == "Escola Básica"
    assert found.facts["software"] == "Revit (PT), 2024"
    assert found.facts["version"] == "IFC4"
    assert {"name": "walls", "count": 2} in found.facts["kinds"]
    by_degrees = read(folder / "site.ifc", "IFC")
    west, south, east, north = by_degrees.shape().bounds  # type: ignore[union-attr]
    assert west < -9.14 < east
    assert south < 38.70847 < north
    assert drawings.degrees("(-9,-8,-24,0)") == pytest.approx(-9.14)
    with pytest.raises(NoPreview):
        draw_preview(folder / "school.ifc", "IFC", "", "cad", Output(), False)


def test_drawings(folder: Path) -> None:
    found = read(folder / "plan.dxf", "DXF")
    assert (found.kind, found.placement, found.feature_count) == ("cad", "no-crs", 2)
    assert {k["name"] for k in found.facts["kinds"]} == {"WALLS", "DOORS"}
    assert found.facts["extent"] == [0, 0, 10, 8]
    assert draw_preview(folder / "plan.dxf", "DXF", "", "cad", Output(), False).data
    for name in ("plan.dwg", "bitmap.dwg"):
        assert read(folder / name, "DWG").facts["version"] == "AutoCAD 2018"
        made = draw_preview(folder / name, "DWG", "", "cad", Output(200, "png"), False)
        red, green, _ = Image.open(io.BytesIO(made.data)).convert("RGB").getpixel((20, 15))  # type: ignore[misc]
        assert red > 150 > green


# ---------- in the catalogue ----------


@pytest.fixture(scope="module")
def desk(folder: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scanned]:
    ours = tmp_path_factory.mktemp("ours")
    settings = Settings(data_dir=ours, web_dir=ours)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(folder)}).json()["id"]
        yield Scanned(client, folder, wait_until_idle(client, source))


def test_a_project_lists_its_data_and_flags_what_is_missing(desk: Scanned) -> None:
    project = desk.get(f"datasets/{desk.item('Flood')['uid']}")
    layers = {layer["name"]: layer for layer in project["facts"]["layers"]}
    status = {name: layer["status"] for name, layer in layers.items()}
    assert status == {
        "Parcels": "known", "Heights": "known", "Gone": "missing", "Stations": "known",
        "Owners": "elsewhere", "Photo": "elsewhere", "Notes": "elsewhere",
    }  # fmt: skip
    parcels = desk.get(f"datasets/{layers['Parcels']['uid']}")
    assert parcels["name"] == "parcels"  # the right one of two layers in that file
    assert {use["name"] for use in parcels["used_in"]} == {"Flood", "plain"}
    assert desk.get(f"datasets/{desk.item('other')['uid']}")["used_in"] == []
    assert {u["name"] for u in desk.get(f"datasets/{desk.item('roads')['uid']}")["used_in"]} == {
        "Pro", "Older",
    }  # fmt: skip
    # Found by the names of its layers, too.
    assert "Flood" in [i["name"] for i in desk.search(text="field:owners")["items"]]
    assert project["preview"] == "none"


def test_paths_are_found_whatever_their_capitals(desk: Scanned) -> None:
    services = desk.client.app.state.services  # type: ignore[attr-defined]
    with services.catalogue.read() as db:
        path = str(desk.folder / "data/HEIGHTS.TIF").replace("\\", "/")
        assert uses.locate(db, path) is not None
        assert uses.locate(db, r"C:\nowhere\x.tif") is None


# ---------- through QGIS ----------

needs_qgis = pytest.mark.skipif(not borrowed.installations(), reason="QGIS is not installed")


@needs_qgis
@pytest.mark.parametrize(("ending", "name"), [("ecw", "ECW"), ("sid", "MrSID")])
def test_the_tools_of_qgis_read_for_us(tmp_path: Path, ending: str, name: str) -> None:
    """The content is a GeoTIFF, because nothing free writes these formats. It takes the same way:
    other program, its answer, the reduced copy."""
    set_up_gdal()
    fixtures.write_raster(tmp_path / "é.tif", size=(900, 700))
    path = tmp_path / f"é.{ending}"
    shutil.move(tmp_path / "é.tif", path)
    before = fixtures.snapshot(tmp_path)
    found = read(path, name)
    assert (found.kind, found.placement, found.crs_code) == ("raster", "placed", "EPSG:3763")
    assert (found.width, found.height) == (900, 700)
    made = draw_preview(path, name, "", "raster", Output(200), False, found.crs_code)
    assert len(made.corners) == 4
    assert fixtures.snapshot(tmp_path) == before


@needs_qgis
def test_a_protected_reader_may_start_them(tmp_path: Path) -> None:
    from geodacat.crawl.readers import ReaderProcess

    fixtures.write_raster(tmp_path / "x.tif")
    shutil.move(tmp_path / "x.tif", tmp_path / "x.ecw")
    reader = ReaderProcess()
    try:
        answer = reader.read(tmp_path / "x.ecw", "ECW")
        assert answer.problem is None
        drawing = reader.draw(tmp_path / "x.ecw", "ECW", "", "raster", "EPSG:3763")
        assert drawing.problem is None
        assert drawing.image
    finally:
        reader.close()


def test_without_qgis_the_message_helps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(borrowed, "installations", lambda: [])
    (tmp_path / "x.ecw").write_bytes(b"x")
    with pytest.raises(RuntimeError, match=r"needs QGIS|for Windows, with the help of QGIS"):
        read_asset(tmp_path / "x.ecw", "ECW")
