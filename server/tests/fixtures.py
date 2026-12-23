"""Generates a small folder with every format and the awkward cases, and what to expect of it."""

import hashlib
import locale
import os
import re
import sqlite3
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from osgeo import gdal, ogr, osr

on_windows = pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has this")
on_linux = pytest.mark.skipif(sys.platform != "linux", reason="Only Linux has this")

gdal.UseExceptions()
if os.name == "nt":
    locale.setlocale(locale.LC_CTYPE, ".UTF8")  # lets HDF4 write below accented folders

LISBON = (-87000.0, -100000.0)  # EPSG:3763, Portugal's national grid
LISBON_BOX = (-9.16, 38.75, -9.11, 38.78)  # west, south, east, north; everything there is inside


@dataclass(frozen=True)
class Expected:
    """One dataset that must be found."""

    path: str  # relative to the folder, with forward slashes
    layer: str = ""
    format: str = "GeoTIFF"
    kind: str = "raster"
    crs: str | None = "EPSG:3763"
    placement: str = "placed"
    box: tuple[float, float, float, float] | None = LISBON_BOX
    count: int | None = None
    geometry: str | None = None


# A national grid as other programs write it: own names and no official code.
OWN_GRID = (
    'PROJCS["Own_grid",GEOGCS["own",DATUM["own",SPHEROID["International_1924",6378388,297]],'
    'PRIMEM["Greenwich",0],UNIT["Degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
    'PARAMETER["False_Easting",200000],PARAMETER["False_Northing",300000],'
    'PARAMETER["Central_Meridian",-8.13190611111111],PARAMETER["Scale_Factor",1],'
    'PARAMETER["Latitude_Of_Origin",39.6666666666667],UNIT["Meter",1]]'
)


def srs(system: int | str) -> Any:
    result = osr.SpatialReference()
    if isinstance(system, str):
        result.ImportFromWkt(system)
    else:
        result.ImportFromEPSG(system)
    result.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return result


def memory_raster(
    origin: tuple[float, float] = LISBON,
    pixel: float = 50,
    epsg: int | str | None = 3763,
    size: tuple[int, int] = (20, 10),
    bands: int = 1,
    cells: int = gdal.GDT_Float32,
) -> Any:
    ds = gdal.GetDriverByName("MEM").Create("", *size, bands, cells)
    if epsg:
        ds.SetSpatialRef(srs(epsg))
        ds.SetGeoTransform((origin[0], pixel, 0, origin[1], 0, -pixel))
    for band in range(bands):
        values = np.arange(size[0] * size[1]).reshape(size[1], size[0]) % 250
        ds.GetRasterBand(band + 1).WriteArray(values)
    return ds


def write_raster(
    path: Path, driver: str = "GTiff", options: tuple[str, ...] = (), **kw: Any
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    copy = gdal.GetDriverByName(driver).CreateCopy(str(path), memory_raster(**kw), options=options)
    copy.FlushCache()
    copy = None
    # Writing leaves .aux.xml files for some formats. They are part of the user's data here.


def write_vector(
    path: Path,
    driver: str,
    layers: dict[str, list[str]],
    epsg: int | None = 3763,
    options: tuple[str, ...] = (),
    table: bool = False,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ds = gdal.GetDriverByName(driver).Create(str(path), 0, 0, 0, gdal.GDT_Unknown)
    for name, shapes in layers.items():
        kind = ogr.CreateGeometryFromWkt(shapes[0]).GetGeometryType() if shapes else ogr.wkbPolygon
        layer = ds.CreateLayer(name, srs(epsg) if epsg else None, kind, options=list(options))
        if driver != "GPX":
            layer.CreateField(ogr.FieldDefn("nome", ogr.OFTString))
        for shape in shapes:
            feature = ogr.Feature(layer.GetLayerDefn())
            feature.SetGeometry(ogr.CreateGeometryFromWkt(shape))
            if driver != "GPX":
                feature.SetField("nome", "Região de Évora")
            layer.CreateFeature(feature)
        layer = feature = None
    if table:
        layer = ds.CreateLayer("tabela", None, ogr.wkbNone)
        layer.CreateField(ogr.FieldDefn("valor", ogr.OFTInteger))
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetField("valor", 3)
        layer.CreateFeature(feature)
        layer = feature = None
    ds = None


def write_sensor_scene(path: Path) -> None:
    """A scene without coordinates but with a sensor model, here a simple linear one."""
    ds = gdal.GetDriverByName("GTiff").CreateCopy(str(path), memory_raster(epsg=None))

    def terms(**values: int) -> str:
        return " ".join(str(values.get(name, 0)) for name in ("one", "lon", "lat", *"x" * 17))

    model = {
        "LINE_OFF": "5", "SAMP_OFF": "10", "LINE_SCALE": "5", "SAMP_SCALE": "10",
        "LAT_OFF": "38.76", "LONG_OFF": "-9.13", "LAT_SCALE": "0.005", "LONG_SCALE": "0.01",
        "HEIGHT_OFF": "0", "HEIGHT_SCALE": "500",
        "LINE_NUM_COEFF": terms(lat=-1), "LINE_DEN_COEFF": terms(one=1),
        "SAMP_NUM_COEFF": terms(lon=1), "SAMP_DEN_COEFF": terms(one=1),
    }  # fmt: skip
    ds.SetMetadata(model, "RPC")
    ds = None


def write_esri_grid(folder: Path) -> None:
    """GDAL reads this old binary format but cannot write it, so the bytes are laid out here."""
    folder.mkdir(parents=True)
    columns, rows, pixel = 20, 10, 50.0
    header = bytearray(308)
    header[0:8] = b"GRID1.2\0"
    struct.pack_into(">i", header, 16, 2)  # floating point cells
    struct.pack_into(">i", header, 20, 1)  # not compressed
    struct.pack_into(">dddd", header, 256, pixel, pixel, 0.0, 0.0)
    struct.pack_into(">iiii", header, 288, 1, 1, columns, 1)
    struct.pack_into(">i", header, 304, rows)
    (folder / "hdr.adf").write_bytes(header)
    west, north = LISBON
    bounds = struct.pack(">dddd", west, north - rows * pixel, west + columns * pixel, north)
    (folder / "dblbnd.adf").write_bytes(bounds)
    (folder / "sta.adf").write_bytes(struct.pack(">dddd", 0.0, 199.0, 99.5, 57.7))
    cells = struct.pack(">200f", *range(200))
    block = struct.pack(">h", len(cells) // 2 & 0x7FFF) + cells
    index = struct.pack(">ii", 50, len(cells) // 2)
    for name, content in (("w001001.adf", block), ("w001001x.adf", index)):
        start = bytearray(100)
        start[:6] = b"\x00\x00\x27\x0a\xff\xff"
        struct.pack_into(">i", start, 24, (100 + len(content)) // 2)
        (folder / name).write_bytes(bytes(start) + content)
    (folder / "prj.adf").write_text(srs(3763).ExportToWkt(["FORMAT=WKT1_ESRI"]))


def polygon(x: float, y: float, size: float = 500) -> str:
    x2, y2 = x + size, y + size
    return f"POLYGON (({x} {y},{x2} {y},{x2} {y2},{x} {y2},{x} {y}))"


SHAPE = [polygon(LISBON[0], LISBON[1] - 500)]
TILES_BOX = (-9.18, 38.75, -9.10, 38.80)
DEGREES = ["POINT (-9.14 38.76)", "POINT (-9.13 38.77)"]


def build(root: Path) -> list[Expected]:
    root.mkdir(parents=True, exist_ok=True)
    made: list[Expected] = []

    def raster(path: str, driver: str = "GTiff", options: tuple[str, ...] = (), **kw: Any) -> None:
        facts = {k: kw.pop(k) for k in list(kw) if k in Expected.__dataclass_fields__}
        write_raster(root / path, driver, options, **kw)
        made.append(Expected(path, **facts))

    def vector(path: str, driver: str, format: str, **kw: Any) -> None:
        given = {k: kw.pop(k) for k in list(kw) if k in Expected.__dataclass_fields__}
        facts: dict[str, Any] = {"count": 1, "geometry": "Polygon", "kind": "vector", **given}
        write_vector(root / path, driver, kw.pop("layers", {Path(path).stem: SHAPE}), **kw)
        made.append(Expected(path, format=format, **facts))

    # Raster formats
    raster("raster/elevação.tif")
    raster("raster/cog.tif", "COG", size=(600, 600), pixel=1)
    raster("raster/imagem.jp2", "JP2OpenJPEG", format="JPEG 2000", cells=gdal.GDT_Byte,
           options=("QUALITY=100", "REVERSIBLE=YES"))  # fmt: skip
    raster("raster/clima.nc", "netCDF", format="NetCDF")
    raster("raster/previsão.grb2", "GRIB", format="GRIB", epsg=4326, origin=(-9.15, 38.78),
           pixel=0.001, crs="EPSG:4326")  # fmt: skip
    raster("raster/grelha.asc", "AAIGrid", format="ASCII grid")
    raster("raster/erdas.img", "HFA", format="Erdas Imagine")
    raster("raster/envi.bsq", "ENVI", format="Raw raster")
    raster("raster/tiles.mbtiles", "MBTiles", format="MBTiles", epsg=3857, crs="EPSG:3857",
           origin=(-1018000, 4692000), pixel=2.388657133911758, size=(512, 512), bands=3,
           cells=gdal.GDT_Byte, box=TILES_BOX)  # fmt: skip
    write_esri_grid(root / "raster/grid_esri")
    made.append(Expected("raster/grid_esri", format="Esri grid"))
    raster("raster/foto.png", "PNG", format="Image with position", cells=gdal.GDT_Byte,
           options=("WORLDFILE=YES",))  # fmt: skip
    source = gdal.Open(str(root / "raster/elevação.tif"))
    gdal.GetDriverByName("VRT").CreateCopy(str(root / "raster/mosaico.vrt"), source)
    source = None
    made.append(Expected("raster/mosaico.vrt", format="Virtual dataset"))
    tile = (-9.1, 37.9, -7.9, 39.1)  # one degree square, with half a pixel around it
    for name, driver, label, cells in (("N38W009.hgt", "SRTMHGT", "SRTM height", 1201),
                                       ("n38.dt0", "DTED", "DTED", 121)):  # fmt: skip
        step = 1 / (cells - 1)
        raster(f"raster/{name}", driver, format=label, cells=gdal.GDT_Int16, size=(cells, cells),
               epsg=4326, pixel=step, origin=(-9 - step / 2, 39 + step / 2), crs="EPSG:4326",
               box=tile)  # fmt: skip
    raster("raster/surfer.grd", "GSBG", format="Surfer or GMT grid")
    raster("raster/cubo.nc", "netCDF", ("FORMAT=NC4",), format="NetCDF")
    (root / "raster/cubo.h5").write_bytes((root / "raster/cubo.nc").read_bytes())
    made.append(Expected("raster/cubo.h5", format="HDF5"))
    gdal.GetDriverByName("HDF4Image").CreateCopy(str(root / "raster/modis.hdf"), memory_raster())
    made.append(Expected("raster/modis.hdf", format="HDF4"))

    # Vector formats
    (root / "vector").mkdir()
    (root / "vector/limites.topojson").write_text(
        '{"type":"Topology","objects":{"limites":{"type":"GeometryCollection","geometries":'
        '[{"type":"Point","coordinates":[-9.14,38.76]}]}},"arcs":[]}'
    )
    made.append(Expected("vector/limites.topojson", format="TopoJSON", kind="vector",
                         crs="EPSG:4326", count=1, geometry="Point"))  # fmt: skip
    vector("vector/limites.pmtiles", "PMTiles", "PMTiles", epsg=3857, crs="EPSG:3857",
           layers={"limites": [polygon(-1017500, 4690000)]}, box=TILES_BOX,
           geometry="Multi Polygon")  # fmt: skip
    vector("vector/limites.shp", "ESRI Shapefile", "Shapefile", options=("ENCODING=UTF-8",))
    vector("vector/limites.geojson", "GeoJSON", "GeoJSON", epsg=4326, crs="EPSG:4326",
           layers={"limites": DEGREES}, count=2, geometry="Point")  # fmt: skip
    vector("vector/limites.json", "GeoJSON", "GeoJSON", epsg=4326, crs="EPSG:4326",
           layers={"limites": DEGREES}, count=2, geometry="Point")  # fmt: skip
    vector("vector/limites.fgb", "FlatGeobuf", "FlatGeobuf")
    vector("vector/limites.parquet", "Parquet", "GeoParquet")
    vector("vector/limites.kml", "LIBKML", "KML", epsg=4326, crs="EPSG:4326", layer="limites",
           layers={"limites": DEGREES}, count=2, geometry="Point Z")  # fmt: skip
    vector("vector/limites.kmz", "LIBKML", "KML", epsg=4326, crs="EPSG:4326", layer="limites",
           layers={"limites": DEGREES}, count=2, geometry="Point Z")  # fmt: skip
    vector("vector/limites.gml", "GML", "GML", layer="limites")
    vector("vector/percurso.gpx", "GPX", "GPX", epsg=4326, crs="EPSG:4326", layer="waypoints",
           layers={"waypoints": DEGREES}, count=2, geometry="Point")  # fmt: skip
    vector("vector/limites.tab", "MapInfo File", "MapInfo", crs=None)  # the format has no codes
    vector("vector/dados.gdb", "OpenFileGDB", "File geodatabase", layer="parcelas",
           layers={"parcelas": SHAPE}, geometry="Multi Polygon")  # fmt: skip
    layers = {"parcelas": SHAPE, "vazia": []}
    write_vector(root / "vector/dados.gpkg", "GPKG", layers, table=True)
    made += gpkg_layers("vector/dados.gpkg")
    (root / "vector/pontos.csv").write_text(
        "id;latitude;longitude\n1;38.76;-9.14\n2;38.77;-9.13\n", encoding="utf-8"
    )
    made.append(Expected("vector/pontos.csv", format="CSV", kind="vector", crs="EPSG:4326",
                         count=2, geometry="Point"))  # fmt: skip

    # GeoPackage and SpatiaLite files as QGIS leaves them: in WAL mode
    for name, driver, label, options in (
        ("wal/qgis.gpkg", "GPKG", "GeoPackage", ()),
        ("wal/spatial.sqlite", "SQLite", "SpatiaLite", ()),
    ):
        vector(name, driver, label, layer="parcelas", layers={"parcelas": SHAPE}, options=options)
        switch_to_wal(root / name)
    (root / "wal/tiles.mbtiles").write_bytes((root / "raster/tiles.mbtiles").read_bytes())
    switch_to_wal(root / "wal/tiles.mbtiles")
    made.append(Expected("wal/tiles.mbtiles", format="MBTiles", crs="EPSG:3857", box=TILES_BOX))

    # Places that need care
    raster("places/fiji.tif", epsg=3460, crs="EPSG:3460", origin=(1900000, 4000000), pixel=20000,
           box=(176.5, -20.0, -176.5, -15.0))  # fmt: skip
    raster("places/ártico.tif", epsg=3995, crs="EPSG:3995", origin=(-2000000, 2000000),
           pixel=200000, size=(20, 20), box=(-180, 60, 180, 90))  # fmt: skip
    raster("places/mundo_0_360.tif", epsg=4326, crs="EPSG:4326", origin=(0, 90), pixel=1,
           size=(360, 180), box=(-180, -90, 180, 90))  # fmt: skip
    raster("places/pacífico_170_190.tif", epsg=4326, crs="EPSG:4326", origin=(170, 10), pixel=1,
           size=(20, 20), box=(170, -10, -170, 10))  # fmt: skip
    write_sensor_scene(root / "places/sensor.tif")
    made.append(
        Expected("places/sensor.tif", crs="EPSG:4326", box=(-9.142, 38.754, -9.118, 38.766))
    )
    raster("places/sem_crs.tif", epsg=None, crs=None, placement="no-crs", box=None)
    raster("places/errado.tif", epsg=4326, crs="EPSG:4326", origin=LISBON, placement="implausible",
           box=None)  # fmt: skip
    raster("places/longe.tif", epsg=3763, origin=(3000000, 3000000), placement="doubtful", box=None)
    vector("places/sem_prj.shp", "ESRI Shapefile", "Shapefile", epsg=None, crs=None,
           placement="no-crs", box=None)  # fmt: skip

    # Names and paths
    raster("назви/ортофото_Київ.tif", epsg=32636, crs="EPSG:32636", origin=(320000, 5590000),
           box=(30.4, 50.3, 30.6, 50.5))  # fmt: skip
    vector("地図/東京 地図.gpkg", "GPKG", "GeoPackage", epsg=4326, crs="EPSG:4326", layer="点",
           layers={"点": ["POINT (139.7 35.6)"]}, geometry="Point",
           box=(139.6, 35.5, 139.8, 35.7))  # fmt: skip
    raster("names/UPPER.TIF")
    raster("names/100% #1 & more (copy).tif")
    vector("names/50% #2 & 'more'.gpkg", "GPKG", "GeoPackage", layer="a:b", layers={"a:b": SHAPE})
    switch_to_wal(root / "names/50% #2 & 'more'.gpkg")
    made += long_paths(root)

    # Not for the catalogue
    (root / "outros").mkdir()
    (root / "outros/package.json").write_text('{"name": "x", "version": "1"}')
    (root / "outros/compras.csv").write_text("artigo,preço\npão,1\n", encoding="utf-8")
    (root / "outros/notes.txt").write_text("nothing spatial")
    write_raster(root / "outros/férias.jpg", "JPEG", epsg=None, cells=gdal.GDT_Byte)
    (root / "outros/firmware.img").write_bytes(os.urandom(4096))
    return made


def switch_to_wal(path: Path) -> None:
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode = WAL")
    db.close()


def long_paths(root: Path) -> list[Expected]:
    """Paths beyond the classic Windows limit of 260 characters."""
    folder = root / "fundo"
    while len(str(folder)) < 270:
        folder = folder / "pasta_com_um_nome_muito_comprido"
    short = root / "names/UPPER.TIF"
    prefix = "\\\\?\\" if os.name == "nt" else ""
    Path(f"{prefix}{folder}").mkdir(parents=True)
    Path(f"{prefix}{folder}{os.sep}longe.tif").write_bytes(short.read_bytes())
    gpkg = root / "vector/dados.gpkg"
    Path(f"{prefix}{folder}{os.sep}longe.gpkg").write_bytes(gpkg.read_bytes())
    base = folder.relative_to(root).as_posix()
    copied = gpkg_layers(f"{base}/longe.gpkg")
    return [Expected(f"{base}/longe.tif"), *copied]


def gpkg_layers(path: str) -> list[Expected]:
    """What the GeoPackage made for `vector/dados.gpkg` holds."""
    common: dict[str, Any] = {"path": path, "format": "GeoPackage"}
    return [
        Expected(layer="parcelas", kind="vector", count=1, geometry="Polygon", **common),
        Expected(layer="vazia", kind="vector", count=0, geometry="Polygon", placement="empty",
                 box=None, **common),
        Expected(layer="tabela", kind="table", count=1, crs=None, placement="none", box=None,
                 **common),
    ]  # fmt: skip


def broken_files(root: Path) -> list[str]:
    """Files that must be reported as unreadable."""
    (root / "estragado").mkdir(parents=True, exist_ok=True)
    (root / "estragado/corrupt.tif").write_bytes(b"II*\x00" + b"\xff" * 200)
    (root / "estragado/empty.gpkg").write_bytes(b"")
    (root / "estragado/cut.shp").write_bytes(b"\x00\x00\x27\x0a" + b"\x00" * 20)
    return ["estragado/corrupt.tif", "estragado/cut.shp", "estragado/empty.gpkg"]


def snapshot(folder: Path) -> dict[str, tuple[int, int, str]]:
    """Every file and folder with size, date and content. Reading must not change any of it.

    Folder dates are included: they also reveal files that were created and deleted again.
    """
    root = Path(f"\\\\?\\{folder}") if os.name == "nt" else folder
    result: dict[str, tuple[int, int, str]] = {}
    for parent, folders, files in root.walk():
        for name in folders:
            result[str(parent / name)] = (0, (parent / name).stat().st_mtime_ns, "folder")
        for name in files:
            path = parent / name
            info = path.stat()
            digest = hashlib.blake2b(path.read_bytes()).hexdigest()
            result[str(path)] = (info.st_size, info.st_mtime_ns, digest)
    return result


def pdf_streams(pdf: bytes) -> bytes:
    """What lies compressed in a PDF. The last byte of a part may look like the end of a line."""
    parts = re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.DOTALL)
    return b"\n".join(zlib.decompressobj().decompress(p) for p in parts if p[:1] == b"x")
