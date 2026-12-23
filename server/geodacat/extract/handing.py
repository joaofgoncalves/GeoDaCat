"""Copies data into a new file: cut to an area, in another projection or format.

Runs only in a worker process. Writes only where the task says, which is GeoDaCat's own folder.
"""

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import shapely
from osgeo import gdal, ogr
from pyproj import CRS
from shapely.geometry.base import BaseGeometry

from geodacat.geometry import reference
from geodacat.preview.view import View

VECTOR_DRIVERS = {
    "gpkg": "GPKG", "geojson": "GeoJSON", "shp": "ESRI Shapefile", "fgb": "FlatGeobuf",
    "csv": "CSV",
}  # fmt: skip
# Only around writing a file of our own, never while a file of the user is opened: SQLite would
# change that one. GDAL saves each row by itself when it may skip faulty ones, and waiting for the
# disk every time takes hours on a slow one. After a power cut the file is made anew anyway.
OWN_FILE = {"OGR_SQLITE_SYNCHRONOUS": "OFF", "OGR_SQLITE_JOURNAL": "MEMORY"}
BLOCK = 512
WHOLE_NUMBERS = (gdal.GDT_Byte, gdal.GDT_Int8, gdal.GDT_Int16, gdal.GDT_UInt16, gdal.GDT_Int32,
                 gdal.GDT_UInt32, gdal.GDT_Int64, gdal.GDT_UInt64)  # fmt: skip


class NothingThere(Exception):
    """The data does not reach into the area. No reason for an error message."""


@dataclass(frozen=True)
class Order:
    out: str
    crs: str | None  # of the data, as the catalogue knows it
    to_crs: str | None
    clip: BaseGeometry | None  # WGS84
    pixel: float | None  # in the units of the result


def brought(shape: BaseGeometry, crs: str) -> BaseGeometry:
    """From the globe into a coordinate system. Straight edges become the curves they are."""
    ref = reference(crs)
    if ref is None:
        raise RuntimeError("The coordinate system of this data is not known.")
    west, south, east, north = shape.bounds
    dense = shapely.segmentize(shape, max((east - west + north - south) / 200, 1e-6))

    def change(x: Any, y: Any) -> Any:
        return ref.to_wgs84.transform(x, y, direction="INVERSE")

    found = shapely.make_valid(shapely.transform(dense, change, interleaved=False))
    if not shapely.is_valid(found) or not all(map(math.isfinite, found.bounds)):
        raise RuntimeError("The area lies outside of what the coordinate system can show.")
    return found


# ---------- rasters ----------


def nearest(ds: Any, view: View | None) -> bool:
    """Classes must not be averaged: between forest and water there is no town."""
    band = ds.GetRasterBand(1)
    if band.GetColorTable() is not None:
        return True
    if view is None or band.DataType not in WHOLE_NUMBERS or ds.RasterCount > 1:
        return False
    return bool(view.classes(1))


def convert_raster(ds: Any, name: str, order: Order) -> None:
    crs = order.crs
    if (order.clip is not None or order.to_crs) and not crs:
        raise RuntimeError("The coordinate system of this data is not known.")
    options = [
        "COMPRESS=DEFLATE", "PREDICTOR=YES", "BIGTIFF=IF_SAFER", f"BLOCKSIZE={BLOCK}",
        "NUM_THREADS=2", "OVERVIEWS=AUTO",
    ]  # fmt: skip
    if crs and (order.clip is not None or order.to_crs):
        ds = unrolled(ds, crs)
    transform = ds.GetGeoTransform(can_return_null=True)
    same = not order.to_crs or (crs is not None and CRS(order.to_crs) == CRS(crs))
    square = transform is not None and transform[2] == transform[4] == 0
    near = nearest(ds, View(ds, name, crs) if crs and transform else None)
    if near:
        options.append("RESAMPLING=NEAREST")
    if same and square and not order.pixel:
        source = keep_pixels(ds, order)
    else:
        where: dict[str, Any] = {}
        if order.clip is not None:
            target = order.to_crs or crs
            assert target
            where = {
                "cutlineWKT": shapely.to_wkt(order.clip), "cutlineSRS": "EPSG:4326",
                "outputBounds": overlap_of(ds, order, target),
            }  # fmt: skip
        source = gdal.Warp(
            "", ds, format="VRT", srcSRS=crs, dstSRS=order.to_crs or crs,
            resampleAlg="near" if near else "bilinear", xRes=order.pixel, yRes=order.pixel,
            dstAlpha=needs_alpha(ds, order), **where,
        )  # fmt: skip
    if source is None or source.RasterXSize < 1 or source.RasterYSize < 1:
        raise NothingThere
    made = gdal.GetDriverByName("COG").CreateCopy(order.out, source, options=options)
    if made is None:
        raise RuntimeError("The file could not be written.")


def unrolled(ds: Any, crs: str) -> Any:
    """Grids of the climate and the oceans often run from 0 to 360 degrees. The same pixels from
    -180 to 180, where areas are given."""
    transform = ds.GetGeoTransform(can_return_null=True)
    if transform is None or transform[2] or transform[4] or not CRS(crs).is_geographic:
        return ds
    x, across, _, y, _, down = transform
    columns, rows = ds.RasterXSize, ds.RasterYSize
    if across <= 0 or x + across * columns <= 180 + across:
        return ds
    first = min(columns, max(0, round((180 - x) / across)))  # the first that lies in the west
    parts = []
    for start, end, turn in ((first, columns, -360), (0, first, 0)):
        if start < end:
            west, east = x + across * start + turn, x + across * end + turn
            parts.append(
                gdal.Translate(
                    "", ds, format="VRT", srcWin=[start, 0, end - start, rows], outputSRS=crs,
                    outputBounds=[west, y, east, y + down * rows],
                )
            )  # fmt: skip
    return parts[0] if len(parts) == 1 else gdal.BuildVRT("", parts)


def needs_alpha(ds: Any, order: Order) -> bool:
    """Without a value for "nothing", what lies outside of the area would be black."""
    return ds.GetRasterBand(1).GetNoDataValue() is None and ds.RasterCount in (1, 3)


def overlap_of(ds: Any, order: Order, target: str) -> tuple[float, float, float, float]:
    """The part of the area where there is data, in the target system."""
    assert order.clip is not None
    asked = brought(order.clip, target).bounds
    whole = gdal.Warp("", ds, format="VRT", srcSRS=order.crs, dstSRS=target)
    x, across, _, y, _, down = whole.GetGeoTransform()
    there = (x, y + down * whole.RasterYSize, x + across * whole.RasterXSize, y)
    found = (max(asked[0], there[0]), max(asked[1], there[1]),
             min(asked[2], there[2]), min(asked[3], there[3]))  # fmt: skip
    if found[0] >= found[2] or found[1] >= found[3]:
        raise NothingThere
    return found


def keep_pixels(ds: Any, order: Order) -> Any:
    """The same pixels with the same values, only fewer of them."""
    x0, across, _, y0, _, down = ds.GetGeoTransform()
    if order.clip is None:
        return gdal.Translate("", ds, format="VRT", outputSRS=order.crs)
    assert order.crs
    shape = brought(order.clip, order.crs)
    west, south, east, north = shape.bounds
    columns = sorted(((west - x0) / across, (east - x0) / across))
    rows = sorted(((north - y0) / down, (south - y0) / down))
    left, right = max(0, math.floor(columns[0])), min(ds.RasterXSize, math.ceil(columns[1]))
    top, bottom = max(0, math.floor(rows[0])), min(ds.RasterYSize, math.ceil(rows[1]))
    if left >= right or top >= bottom:
        raise NothingThere
    window = [left, top, right - left, bottom - top]
    if is_box(order.clip):
        return gdal.Translate("", ds, format="VRT", outputSRS=order.crs, srcWin=window)
    corners = [(x0 + across * c, y0 + down * r) for c, r in ((left, top), (right, bottom))]
    return gdal.Warp(
        "", ds, format="VRT", srcSRS=order.crs, dstSRS=order.crs, resampleAlg="near",
        xRes=abs(across), yRes=abs(down), dstAlpha=needs_alpha(ds, order),
        cutlineWKT=shapely.to_wkt(shape), cutlineSRS=order.crs,
        outputBounds=(min(corners[0][0], corners[1][0]), min(corners[0][1], corners[1][1]),
                      max(corners[0][0], corners[1][0]), max(corners[0][1], corners[1][1])),
    )  # fmt: skip


def is_box(shape: BaseGeometry) -> bool:
    return bool(shapely.equals(shape, shapely.box(*shape.bounds)))


# ---------- vectors ----------


def convert_vector(ds: Any, layer: Any, to: str, name: str, order: Order) -> str | None:
    """Says what is missing in the copy, if anything. Adds a layer when a GeoPackage is there."""
    if to == "shp" and ogr.GT_Flatten(layer.GetGeomType()) in MIXED:
        return split_by_shape(ds, layer, name, order)
    driver = VECTOR_DRIVERS[to]
    out = Path(order.out)
    exists = out.exists()
    clip = None
    if order.clip is not None:
        if not order.crs:
            raise RuntimeError("The coordinate system of this data is not known.")
        clip = brought(order.clip, order.crs)
        west, east, south, north = layer.GetExtent()
        area = shapely.box(west, south, east, north)
        if area.area > 0 and not shapely.intersects(clip, area):
            raise NothingThere
    target = order.to_crs
    if driver == "GeoJSON":
        target = target or "EPSG:4326"  # the standard knows no other
    options: dict[str, Any] = {
        "format": driver,
        "layers": [layer.GetName()],
        "layerName": name,
        "accessMode": "update" if exists else None,
        "skipFailures": True,
        "srcSRS": order.crs,
        "dstSRS": target if target and order.crs else None,
        "reproject": bool(target and order.crs),
    }
    if clip is not None:
        options["clipSrc"] = shapely.to_wkt(clip)
        options["makeValid"] = True
    if order.crs and not options["reproject"]:
        options["srcSRS"] = None
        options["dstSRS"] = order.crs  # only says what it is
    single = layer.GetGeomType()
    if driver in ("GPKG", "ESRI Shapefile", "FlatGeobuf") and single:
        options["geometryType"] = "PROMOTE_TO_MULTI"
    if driver == "GPKG":
        options["layerCreationOptions"] = columns_for(layer)
    if driver == "ESRI Shapefile":
        options["layerCreationOptions"] = ["ENCODING=UTF-8"]
    if driver == "CSV":
        options["layerCreationOptions"] = ["GEOMETRY=AS_WKT", "WRITE_BOM=YES"]
    if driver == "GeoJSON":
        options["layerCreationOptions"] = ["RFC7946=YES"] if target == "EPSG:4326" else []
    refused = translate(order.out, ds, options)
    # Asked of the finished file, because some formats cannot count while they are written.
    written = gdal.OpenEx(order.out, gdal.OF_VECTOR | gdal.OF_READONLY)
    done = written.GetLayerByName(name) or written.GetLayer(0)
    count = int(done.GetFeatureCount()) if done is not None else 0
    written = done = None
    if clip is not None:
        if count == 0 and not refused:
            if exists:
                discard_layer(out, name)
            raise NothingThere
        return f"{refused:,} rows do not fit into this format." if refused else None
    expected = int(layer.GetFeatureCount())
    if count == 0 and expected > 0:
        raise RuntimeError("Its rows do not fit into this format. Choose another one.")
    if count < expected:
        return f"{expected - count:,} of {expected:,} rows do not fit into this format."
    return None


def translate(out: str, source: Any, options: dict[str, Any]) -> int:
    """How many rows were refused. They are skipped, so that one bad row does not end it all."""
    refused = 0

    def listen(kind: int, number: int, message: str) -> None:
        nonlocal refused
        # Why a row was refused is an error, sometimes several. That it is left out is only a
        # note, exactly one for each row.
        refused += kind == gdal.CE_Debug and "Unable to write feature" in message

    gdal.PushErrorHandler(listen)
    try:
        with gdal.config_options({**OWN_FILE, "CPL_DEBUG": "GDALVectorTranslate"}):
            made = gdal.VectorTranslate(out, source, **options)
            if made is None:
                raise RuntimeError("The file could not be written.")
            made = None
    finally:
        gdal.PopErrorHandler()
    return refused


def columns_for(layer: Any) -> list[str]:
    """A GeoPackage numbers its rows in a column of its own, `fid`. Data may have a column of
    that name with other numbers, and those must not decide which rows are kept."""
    definition = layer.GetLayerDefn()
    names = {
        definition.GetFieldDefn(i).GetName().lower() for i in range(definition.GetFieldCount())
    }

    def free(name: str) -> str:
        number = 1
        while name in names:
            name, number = f"{name.rstrip('0123456789')}{number}", number + 1
        return name

    return [f"FID={free('fid')}", f"GEOMETRY_NAME={free('geom')}"]


def discard_layer(file: Path, name: str) -> None:
    """Takes back a layer that was not written completely."""
    ds = gdal.OpenEx(str(file), gdal.OF_VECTOR | gdal.OF_UPDATE)
    for number in range(ds.GetLayerCount()):
        if ds.GetLayer(number).GetName() == name:
            ds.DeleteLayer(number)
            break


MIXED = (ogr.wkbUnknown, ogr.wkbGeometryCollection)
SHAPES = {
    "points": ("POINT", "MULTIPOINT"),
    "lines": ("LINESTRING", "MULTILINESTRING"),
    "areas": ("POLYGON", "MULTIPOLYGON"),
}


def split_by_shape(ds: Any, layer: Any, name: str, order: Order) -> str | None:
    """A shapefile holds one kind of shape, so each kind gets a file of its own."""
    out = Path(order.out)
    between = out.with_suffix(".gpkg")
    try:
        missing = convert_vector(ds, layer, "gpkg", "all", replace(order, out=str(between)))
        source = gdal.OpenEx(str(between), gdal.OF_VECTOR | gdal.OF_READONLY)
        whole = source.GetLayerByName("all")
        column = f'ST_GeometryType("{whole.GetGeometryColumn()}")'
        found = whole.GetGeometryTypes()
        numbers = {ogr.GeometryTypeToName(ogr.GT_Flatten(one)).replace(" ", "").upper(): 0
                   for one in found}  # fmt: skip
        for one, number in found.items():
            numbers[ogr.GeometryTypeToName(ogr.GT_Flatten(one)).replace(" ", "").upper()] += number
        high = "Z" if any(ogr.GT_HasZ(one) for one in found) else ""
        kinds = {word: types for word, types in SHAPES.items() if any(t in numbers for t in types)}
        for word, (single, several) in kinds.items():
            # Points stay single where they can: many programs know only those.
            kind = single if word == "points" and several not in numbers else several
            called = name if len(kinds) == 1 else f"{name} {word}"
            options = {
                "format": "ESRI Shapefile", "layers": ["all"], "layerName": called,
                "skipFailures": True, "geometryType": f"{kind}{high}",
                "layerCreationOptions": ["ENCODING=UTF-8"],
                "where": f"{column} IN ('{single}', '{several}')",
            }  # fmt: skip
            translate(str(out.with_name(f"{called}.shp")), source, options)
        whole = source = None
        left = sum(numbers.values()) - sum(numbers.get(t, 0) for two in kinds.values() for t in two)
        if not kinds:
            raise RuntimeError("Its rows do not fit into this format. Choose another one.")
        if missing is None and left:
            missing = f"{left:,} rows without a simple shape do not fit into this format."
        return missing
    finally:
        between.unlink(missing_ok=True)
