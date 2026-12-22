"""Facts about vector layers and tables. Runs only in a worker process."""

import itertools
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from osgeo import ogr, osr

from geodacat.extract.crs import read_crs
from geodacat.extract.drawings import version_name
from geodacat.extract.model import MAX_ITEMS, Dataset, placed, short_metadata
from geodacat.formats import Format
from geodacat.geometry import place
from geodacat.paths import extended

MAX_LAYERS = 1000
LONGITUDE = "lon,long,longitude,lng,x_wgs84,lon_dd"
LATITUDE = "lat,latitude,y_wgs84,lat_dd"
CSV_OPTIONS = [
    f"X_POSSIBLE_NAMES={LONGITUDE},x,easting,coord_x,xcoord,este",
    f"Y_POSSIBLE_NAMES={LATITUDE},y,northing,coord_y,ycoord,norte",
    "GEOM_POSSIBLE_NAMES=wkt,geom,geometry,the_geom,wkt_geom,geometria",
    "KEEP_GEOM_COLUMNS=YES",
    "AUTODETECT_TYPE=YES",
]
SAMPLE = 1000  # features looked at when the layer does not say what it holds


def read_layers(ds: Any, path: Path, fmt: Format) -> list[Dataset]:
    layers = [ds.GetLayer(i) for i in range(min(ds.GetLayerCount(), MAX_LAYERS))]
    found = [describe(layer, path, fmt) for layer in layers]
    if fmt.name == "GPX":  # GDAL always shows five layers, used or not
        found = [d for d in found if d.feature_count]
    return found


def describe(layer: Any, path: Path, fmt: Format) -> Dataset:
    definition = layer.GetLayerDefn()
    common = {
        "layer": layer.GetName() if fmt.container else "",
        "name": layer.GetName() if fmt.container else path.stem,
        "format": fmt.name,
        "feature_count": layer.GetFeatureCount(),
    }
    fields = [definition.GetFieldDefn(i) for i in range(definition.GetFieldCount())]
    facts: dict[str, Any] = {
        "fields": [
            {"name": f.GetName(), "type": f.GetFieldTypeName(f.GetType()).lower()}
            for f in fields[:MAX_ITEMS]
        ],
        "field_count": len(fields),
        "metadata": short_metadata(layer.GetMetadata()),
    }
    kind = layer.GetGeomType()
    if kind == ogr.wkbNone:
        return Dataset(kind="table", placement="none", facts=facts, **common)

    crs = read_crs(layer.GetSpatialRef())
    corners = extent_corners(layer) if common["feature_count"] else []
    in_degrees = fmt.name == "TopoJSON" or (
        fmt.name == "CSV" and has_degree_columns(facts["fields"])
    )
    if crs is None and in_degrees:
        wgs84 = osr.SpatialReference()
        wgs84.ImportFromEPSG(4326)
        crs = read_crs(wgs84)
        facts["crs_assumed"] = True
    facts["extent"] = [*corners[0], *corners[2]] if corners else None
    if fmt.name == "DXF":
        facts |= about_dxf(path, layer)
    return Dataset(
        kind="cad" if fmt.name == "DXF" else "vector",
        geometry_type=geometry_name(layer, kind),
        facts=facts,
        **placed(place(corners, crs.key if crs else None), crs),
        **common,
    )


UNITS = {1: "inches", 2: "feet", 4: "millimetres", 5: "centimetres", 6: "metres", 7: "kilometres"}


def about_dxf(path: Path, layer: Any) -> dict[str, Any]:
    """The names that the drawing gives to its layers, its units, and who can open it."""
    with Path(extended(path)).open("rb") as file:
        start = file.read(200_000).decode("latin-1").replace("\r\n", "\n")

    def said(variable: str) -> str:
        found = re.search(rf"\${variable}\s*\n\s*\d+\s*\n\s*([^\n]*)", start)
        return found[1].strip() if found else ""

    names: Counter[str] = Counter()
    layer.ResetReading()
    for feature in itertools.islice(iter(layer.GetNextFeature, None), 100_000):
        names[feature.GetFieldAsString("Layer")] += 1
    layer.ResetReading()
    units = said("INSUNITS")
    return {
        "version": version_name(said("ACADVER")) or None,
        "units": UNITS.get(int(units)) if units.isdigit() else None,
        "kinds": [{"name": name, "count": n} for name, n in names.most_common(200)],
    }


def extent_corners(layer: Any) -> list[tuple[float, float]]:
    try:
        west, east, south, north = layer.GetExtent()
    except RuntimeError:  # every feature has an empty geometry
        return []
    if not all(map(math.isfinite, (west, east, south, north))):
        return []
    return [(west, south), (east, south), (east, north), (west, north)]


def has_degree_columns(fields: list[dict[str, str]]) -> bool:
    names = {f["name"].lower() for f in fields}
    return bool(names & set(LONGITUDE.split(","))) and bool(names & set(LATITUDE.split(",")))


def geometry_name(layer: Any, kind: int) -> str:
    """KML, CSV and others do not declare a type, so the first features decide."""
    if ogr.GT_Flatten(kind) == ogr.wkbUnknown:
        seen = set()
        layer.ResetReading()
        for _ in range(SAMPLE):
            feature = layer.GetNextFeature()
            if feature is None:
                break
            shape = feature.GetGeometryRef()
            if shape is not None:
                seen.add(shape.GetGeometryType())
        if len(seen) != 1:
            return "Mixed"
        kind = seen.pop()
    name: str = ogr.GeometryTypeToName(ogr.GT_Flatten(kind))
    return f"{name}{' Z' if ogr.GT_HasZ(kind) else ''}"
