"""Opens one asset and returns its datasets. Runs only in a worker process."""

import hashlib
import io
import locale
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import shapely
from osgeo import gdal, osr
from PIL import Image

from geodacat.databases import is_database
from geodacat.extract import (
    borrowed,
    clouds,
    drawings,
    handing,
    meshes,
    postgis,
    projects,
    scenes,
)
from geodacat.extract.model import Dataset, NotSpatial
from geodacat.extract.offline import OFFLINE
from geodacat.extract.raster import open_subdataset, read_rasters
from geodacat.extract.table import NoTable, Table
from geodacat.extract.vector import CSV_OPTIONS, read_layers
from geodacat.formats import BY_NAME, Format
from geodacat.paths import extended, openable
from geodacat.preview.cloud import draw as draw_cloud
from geodacat.preview.image import NoPreview, Output, Picture, encode
from geodacat.preview.raster import draw as draw_raster
from geodacat.preview.solid import draw as draw_solid
from geodacat.preview.vector import draw as draw_vector
from geodacat.preview.view import View
from geodacat.scenes import PRODUCT_FOLDERS

# A file in a scanned folder may point to the internet. The catalogue must not follow it.
NETWORK_DRIVERS = (
    "AmigoCloud", "Carto", "CSW", "DAAS", "EEDA", "EEDAI", "Elasticsearch", "ESRIC", "HTTP",
    "MSSQLSpatial", "NGW", "OAPIF", "ODBC", "PLMOSAIC", "PLSCENES", "PostgreSQL", "STACIT",
    "STACTA", "WCS", "WFS", "WMS", "WMTS",
)  # fmt: skip
SAMPLE = 64 * 1024
SQLITE_FORMATS = ("GeoPackage", "SpatiaLite", "MBTiles")


def set_up_gdal() -> None:
    if sys.platform == "win32":
        # The HDF4 library opens files by the C runtime's character set. Without this it finds
        # no path with letters such as "ã". Only LC_CTYPE: decimal points must stay points.
        locale.setlocale(locale.LC_CTYPE, ".UTF8")
    gdal.UseExceptions()
    osr.UseExceptions()
    # The libraries misread accents in environment variables, for example when GeoDaCat is
    # installed below C:/Users/José. Their own functions take the same folders correctly.
    if folder := os.environ.get("PROJ_DATA"):
        osr.SetPROJSearchPaths([folder])
    if folder := os.environ.get("GDAL_DATA"):
        gdal.SetConfigOption("GDAL_DATA", folder)
    for name, value in {
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".internet-access-is-off",
        **OFFLINE,
        "GDAL_VRT_ENABLE_PYTHON": "NO",  # a VRT can hold program code
        "GDAL_VRT_ENABLE_RAWRASTERBAND": "NO",
        "GDAL_CACHEMAX": "64",
        "OGR_CSV_MAX_LINE_SIZE": "1000000",
    }.items():
        gdal.SetConfigOption(name, value)
    postgis.remember_driver()
    for name in NETWORK_DRIVERS:
        driver = gdal.GetDriverByName(name)
        if driver:
            driver.Deregister()


# The attributes of a shapefile are in another file. Equal shapes alone are not the same data.
SECOND_HALF = {".shp": ".dbf", ".tab": ".dat", ".mif": ".mid"}


def fingerprint(path: Path) -> str | None:
    """Recognises the same content elsewhere: its size, a hash of both ends and one of places in
    between. Rasters of one series often begin and end alike, with the same header and "no data".
    """
    path = Path(extended(path))
    other = SECOND_HALF.get(path.suffix.lower())
    if other and path.with_suffix(other).is_file():
        return f"{of_file(path)}+{of_file(path.with_suffix(other))}"
    if path.suffix.lower() in PRODUCT_FOLDERS:
        # Two dates of one place have files of the same names and often of the same sizes.
        parts = [of_file(p, places=0) for p in sorted(path.iterdir()) if p.is_file()]
        return "product:" + hashlib.blake2b(repr(parts).encode(), digest_size=16).hexdigest()
    if path.is_dir():
        files = sorted((p.name.lower(), p.stat().st_size) for p in path.iterdir() if p.is_file())
        files = [f for f in files if not f[0].endswith(".lock")]
        return "folder:" + hashlib.blake2b(repr(files).encode(), digest_size=16).hexdigest()
    return of_file(path)


PLACES, PIECE = 8, 4096


def of_file(path: Path, places: int = PLACES) -> str:
    size = path.stat().st_size
    digest = hashlib.blake2b(digest_size=16)
    between = hashlib.blake2b(digest_size=8)
    with path.open("rb") as file:
        digest.update(file.read(SAMPLE))
        if size > 2 * SAMPLE:
            for i in range(1, places + 1):
                file.seek(size * i // (places + 1))
                between.update(file.read(PIECE))
            file.seek(-SAMPLE, 2)
        digest.update(file.read(SAMPLE))
    ends = f"{size}:{digest.hexdigest()}"  # all that versions before 1.0 kept
    return f"{ends}:{between.hexdigest()}" if places and size > 2 * SAMPLE else ends


def looks_unrelated(path: Path, fmt: Format) -> bool:
    """A cheap look that spares GDAL the many .json files that have nothing to do with maps."""
    if fmt.name != "GeoJSON" or path.suffix.lower() != ".json":
        return False
    with Path(extended(path)).open("rb") as file:
        start = file.read(SAMPLE)
    return not any(
        word in start for word in (b'"Feature', b'"coordinates"', b'"geometries"', b'"rings"',
                                   b'"paths"', b'"Topology"', b'"geometryType"')
    )  # fmt: skip


def uses_wal(path: str) -> bool:
    with Path(path).open("rb") as file:
        header = file.read(20)
    return header.startswith(b"SQLite format 3") and 2 in header[18:20]


def without_wal(path: str, suffix: str) -> str:
    """A view of an SQLite file in GDAL's memory with a corrected header and the original content.

    Opening a file in WAL mode creates two files beside it. The header alone decides that.
    """
    size = Path(path).stat().st_size
    with Path(path).open("rb") as file:
        header = bytearray(file.read(100))
    if len(header) < 100:
        raise RuntimeError("The file is empty or cut off.")
    header[18:20] = b"\x01\x01"
    start, view = "/vsimem/header.bin", f"/vsimem/view{suffix}"
    regions = ((start, 0, len(header)), (escape(path), len(header), size - len(header)))
    parts = "".join(
        f"<SubfileRegion><Filename relative='0'>{name}</Filename>"
        f"<DestinationOffset>{offset}</DestinationOffset><SourceOffset>{offset}</SourceOffset>"
        f"<RegionLength>{length}</RegionLength></SubfileRegion>"
        for name, offset, length in regions
    )
    text = f"<VSISparseFile><Length>{size}</Length>{parts}</VSISparseFile>"
    gdal.FileFromMemBuffer(start, bytes(header))
    gdal.FileFromMemBuffer(view, text.encode("utf-8"))
    return f"/vsisparse/{view}"


def open_dataset(path: Path, fmt: Format) -> Any:
    flags = gdal.OF_READONLY | gdal.OF_VERBOSE_ERROR
    if fmt.reads in ("raster", "both"):
        flags |= gdal.OF_RASTER
    if fmt.reads in ("vector", "both"):
        flags |= gdal.OF_VECTOR
    options = CSV_OPTIONS if fmt.name == "CSV" else list(fmt.options)
    address = openable(path)
    # SQLite also has a path limit of its own, which the view avoids.
    if fmt.name in SQLITE_FORMATS and (uses_wal(address) or address != str(path)):
        address = without_wal(address, path.suffix.lower())
    if fmt.name == "HDF5":
        # Many HDF5 files follow the NetCDF rules, and only that driver finds their position.
        try:
            return gdal.OpenEx(f'NETCDF:"{address}"', flags)
        except RuntimeError:
            pass
    return gdal.OpenEx(address, flags, open_options=options)


# Formats that GDAL does not read.
OWN_READERS: dict[str, Callable[[Path, Format], list[Dataset]]] = {
    "LAS point cloud": clouds.read_las,
    "E57": clouds.read_e57,
    "CityJSON": meshes.read_city,
    "3D Tiles": meshes.read_tiles,
    "QGIS project": projects.read_project,
    "ArcGIS project": projects.read_project,
    "ArcMap document": projects.read_project,
    "Satellite scene": scenes.read_scene,
    "DWG": drawings.read_dwg,
    "IFC": drawings.read_ifc,
    "ECW": borrowed.read_borrowed,
    "MrSID": borrowed.read_borrowed,
    **dict.fromkeys(("Wavefront OBJ", "PLY", "STL", "glTF"), meshes.read_mesh),
}


def read_asset(path: Path, format_name: str) -> list[Dataset]:
    """Raises NotSpatial when there is nothing for the catalogue, RuntimeError when unreadable."""
    fmt = BY_NAME[format_name]
    if fmt.reads == "own":
        return OWN_READERS[format_name](path, fmt)
    if looks_unrelated(path, fmt):
        raise NotSpatial
    try:
        ds = open_dataset(path, fmt)
    except RuntimeError as error:
        if fmt.ambiguous and "not recognized" in str(error):
            raise NotSpatial from error
        raise
    found: list[Dataset] = []
    if fmt.reads != "vector":
        found += read_rasters(ds, path, fmt)
    if fmt.reads != "raster":
        found += read_layers(ds, path, fmt)
    ds = None
    # A .csv or .parquet with nothing but a table is not for this catalogue. A geodatabase is.
    if fmt.ambiguous and all(d.kind == "table" for d in found):
        raise NotSpatial
    # Programs also write .xml files beside pictures that show no map.
    if fmt.name == "Image with position" and found[0].position == "picture":
        raise NotSpatial
    return found


def draw_preview(
    path: Path,
    format_name: str,
    layer: str,
    kind: str,
    output: Output,
    on_network: bool,
    crs: str | None = None,
) -> Picture:
    """Raises NoPreview when there is nothing to draw, RuntimeError when unreadable."""
    fmt = BY_NAME[format_name]
    if format_name == "E57":
        raise NoPreview("GeoDaCat reads the description of E57 files, but not their points.")
    if format_name == "LAS point cloud":
        return draw_cloud(path, output, crs)
    if kind in ("pointcloud", "mesh"):
        return draw_solid(path, format_name, output, crs)
    if format_name in borrowed.PLUGINS:
        small, file = borrowed.reduced(path, format_name, output)
        try:
            return draw_raster(small, path.stem, output, on_network=False, crs=crs)
        finally:
            small = None  # or Windows does not let the file go
            file.unlink(missing_ok=True)
    if format_name == scenes.FORMAT:
        if found_radar := scenes.radar_picture(path):
            picture, corners = found_radar
            image = Image.open(io.BytesIO(picture)).convert("RGBA")
            return Picture(encode(image, output, corners, "EPSG:4326"), corners=corners)
        try:
            return draw_raster(scenes.open_scene(path), path.stem, output, on_network, crs)
        except NoPreview:
            if found := scenes.quicklook(path):
                image = Image.open(io.BytesIO(found)).convert("RGBA")
                return Picture(encode(image, output))
            raise
    if format_name == "DWG":
        return Picture(encode(drawings.dwg_picture(path), output))
    if fmt.reads == "own":
        raise NoPreview("GeoDaCat reads the description of this file, but cannot draw it.")
    ds = open_dataset(path, fmt)
    if kind in ("vector", "cad"):
        source = ds.GetLayerByName(layer) if layer else ds.GetLayer(0)
        if source is None:
            raise NoPreview("The layer is no longer in the file.")
        return draw_vector(source, output, crs)
    if ds.RasterCount == 0:
        part = open_subdataset(ds, layer, fmt)
        if part is None:
            raise NoPreview("The raster is no longer in the file.")
        return draw_raster(part, layer, output, on_network, crs)
    return draw_raster(ds, path.stem, output, on_network, crs)


def open_table(path: Path, format_name: str, layer: str) -> Table:
    """Raises NoTable when the layer is gone, RuntimeError when the file is unreadable."""
    ds = open_dataset(path, BY_NAME[format_name])
    source = ds.GetLayerByName(layer) if layer else ds.GetLayer(0)
    if source is None:
        raise NoTable("The layer is no longer in the file.")
    return Table(ds, source)


def open_view(path: Path, format_name: str, layer: str, crs: str | None) -> View:
    """A raster to look into. Raises NoPreview when that is not possible."""
    fmt = BY_NAME[format_name]
    if format_name == scenes.FORMAT:
        ds = scenes.open_scene(path)
    elif fmt.reads == "own":
        raise NoPreview("GeoDaCat can only show the preview of this format.")
    else:
        ds = open_dataset(path, fmt)
        if ds.RasterCount == 0 and layer:
            whole, ds = ds, open_subdataset(ds, layer, fmt)
            del whole
        if ds is None:
            raise NoPreview("The raster is no longer in the file.")
    return View(ds, layer or path.stem, crs)


def convert(task: dict[str, Any]) -> str | None:
    """Writes a dataset into a new file. Raises NothingThere, or RuntimeError when it fails.

    Returns what is missing in the copy, if anything.
    """
    order = handing.Order(
        task["out"], task["crs"], task["to_crs"],
        shapely.from_wkb(task["clip"]) if task["clip"] else None, task["pixel"],
    )  # fmt: skip
    name, format_name, layer = task["name"], task["format"], task["layer"]
    if is_database(task["path"]):
        source, found = postgis.open_layer(task["path"], task["password"], layer)
        return handing.convert_vector(source, found, task["to"], name, order)
    path, fmt = Path(task["path"]), BY_NAME[format_name]
    if task["kind"] == "raster":
        if format_name in borrowed.PLUGINS:
            raise RuntimeError("Only QGIS can convert this format.")
        if format_name == scenes.FORMAT:
            # One file holds one type of number, and classes cannot be resampled like the rest.
            ds = scenes.open_scene(path, with_classes=False)
        else:
            ds = open_dataset(path, fmt)
        if ds.RasterCount == 0 and layer:
            whole, ds = ds, open_subdataset(ds, layer, fmt)
            del whole
        if ds is None:
            raise RuntimeError("The raster is no longer in the file.")
        handing.convert_raster(ds, layer or path.stem, order)
        return None
    ds = open_dataset(path, fmt)
    found = ds.GetLayerByName(layer) if layer else ds.GetLayer(0)
    if found is None:
        raise RuntimeError("The layer is no longer in the file.")
    return handing.convert_vector(ds, found, task["to"], name, order)
