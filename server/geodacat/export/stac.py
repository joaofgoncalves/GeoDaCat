"""Datasets as STAC items, the form in which satellite archives describe their scenes.

https://github.com/radiantearth/stac-spec, version 1.1. Only datasets with a place on the map can
be items. An item must say when its data is from. Where only the year is known it says the whole
year, and where nothing is known, the date of the file, marked as such.
"""

import io
import json
import zipfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import PureWindowsPath
from typing import Any
from urllib.parse import quote

from geodacat.catalog import dates
from geodacat.databases import is_database
from geodacat.export.files import geometry
from geodacat.export.records import Listed, Record
from geodacat.scenes import FORMAT as SCENE

VERSION = "1.1.0"
PROJECTION = "https://stac-extensions.github.io/projection/v2.0.0/schema.json"
EO = "https://stac-extensions.github.io/eo/v2.0.0/schema.json"
SAT = "https://stac-extensions.github.io/sat/v1.1.0/schema.json"
VIEW = "https://stac-extensions.github.io/view/v1.0.0/schema.json"
WEB_MAPS = "https://stac-extensions.github.io/web-map-links/v1.2.0/schema.json"
FILE = "https://stac-extensions.github.io/file/v2.1.0/schema.json"
MEDIA = {
    "GeoTIFF": "image/tiff; application=geotiff",
    "JPEG 2000": "image/jp2",
    "GeoPackage": "application/geopackage+sqlite3",
    "GeoJSON": "application/geo+json",
    "GeoParquet": "application/vnd.apache.parquet",
    "FlatGeobuf": "application/vnd.flatgeobuf",
    "Shapefile": "application/vnd.shp",
    "KML": "application/vnd.google-earth.kml+xml",
    "NetCDF": "application/netcdf",
    "HDF5": "application/x-hdf5",
    "PMTiles": "application/vnd.pmtiles",
    "LAS point cloud": "application/vnd.las",
}
ROLE = {"project": "metadata"}
Json = dict[str, Any]


def when(record: Record) -> Json:
    if record.acquired and "T" in record.acquired:
        return {"datetime": record.acquired}
    if dated := record.dated:
        today = datetime.now(UTC).date().isoformat()  # of what goes on
        last = today if dated.endswith(dates.OPEN) else dates.last_day(dated)
        return {
            "datetime": None,
            "start_datetime": f"{dates.first_day(dated)}T00:00:00Z",
            "end_datetime": f"{last}T23:59:59Z",
        }
    return {"datetime": utc(record.modified), "geodacat:date_from": "file"}


def utc(moment: str) -> str:
    return moment.replace("+00:00", "Z")


def address(path: str) -> str:
    """`D:\\Maps\\a b.tif` as `file:///D:/Maps/a%20b.tif`, and shares as `file://nas/Maps/…`."""
    if is_database(path) or path.startswith(("https://", "http://")):
        return path
    if path.startswith("/"):  # from Linux
        return f"file://{quote(path)}"
    plain = PureWindowsPath(path).as_posix()
    return f"file:{quote(plain)}" if plain.startswith("//") else f"file:///{quote(plain, ':/')}"


def item(one: Listed, links: list[Json] | None = None, collection: str | None = None) -> Json:
    record = one.record
    assert one.shape is not None
    extensions = [FILE]
    asset: Json = {"href": address(record.path), "roles": [ROLE.get(record.kind, "data")]}
    if media := MEDIA.get(record.format):
        asset["type"] = media
        if record.format == "GeoTIFF" and one.facts.get("cloud_optimized"):
            asset["type"] += "; profile=cloud-optimized"
    service = one.facts.get("service")
    if service:
        extensions = []
    else:
        asset["file:size"] = record.size_bytes
    if record.network_path and record.network_path != record.path:
        asset["alternate"] = {"network": {"href": address(record.network_path)}}
    if bands := one.facts.get("bands"):
        asset["bands"] = [band(facts, i) for i, facts in enumerate(bands, 1)]
    properties: Json = {
        **when(record),
        "title": record.title or record.name,
        "updated": utc(record.modified),
        "geodacat:kind": record.kind,
        "geodacat:format": record.format,
    }
    if record.description:
        properties["description"] = record.description
    if record.pixel_size_m:
        properties["gsd"] = round(record.pixel_size_m, 4)
    if record.crs and ":" in record.crs:
        extensions.append(PROJECTION)
        properties["proj:code"] = record.crs
        if record.width and record.height:
            properties["proj:shape"] = [record.height, record.width]
        if transform := one.facts.get("transform"):
            x, across, skew_x, y, skew_y, down = transform
            properties["proj:transform"] = [across, skew_x, x, skew_y, down, y]
    scene = one.scene
    if scene.get("satellite"):
        properties["platform"] = scene["satellite"].lower()
        properties["constellation"] = scene["mission"].lower()
    if scene.get("sensor"):
        properties["instruments"] = scene["sensor"].lower().split("/")
    if record.cloud_percent is not None:
        extensions.append(EO)
        properties["eo:cloud_cover"] = record.cloud_percent
    if "orbit" in scene or "direction" in scene:
        extensions.append(SAT)
        properties |= {f"sat:{key}": scene[name] for key, name in
                       (("relative_orbit", "orbit"), ("orbit_state", "direction"))
                       if name in scene}  # fmt: skip
    if "sun_elevation" in scene:
        extensions.append(VIEW)
        properties["view:sun_elevation"] = scene["sun_elevation"]
        properties["view:sun_azimuth"] = scene.get("sun_azimuth")
    words = [*(record.tags or "").split(", "), record.theme]
    if keywords := [word for word in words if word]:
        properties["keywords"] = keywords
    for key in (
        "level",
        "tile",
        "layer",
        "geometry",
        "features",
        "projects",
        "credit",
        "conditions",
    ):
        if (value := getattr(record, key)) is not None:
            properties[f"geodacat:{key}"] = value
    found: Json = {
        "type": "Feature",
        "stac_version": VERSION,
        "stac_extensions": extensions,
        "id": record.uid,
        "geometry": geometry(one.shape),
        "bbox": [record.west, record.south, record.east, record.north],
        "properties": properties,
        "links": links or [],
        "assets": {"data": asset, **band_assets(one)},
    }
    if service and (link := web_map(record, service)):
        extensions.append(WEB_MAPS)
        found["links"] = [*found["links"], link]
    if record.link:
        found["links"] = [*found["links"], {"rel": "about", "href": record.link}]
    if collection:
        found["collection"] = collection
    return found


def web_map(record: Record, service: Json) -> Json | None:
    """How to show a layer of a web service."""
    if (kind := service["kind"]) == "wms":
        return {
            "rel": "wms", "href": record.path, "type": service.get("format", "image/png"),
            "wms:layers": [record.layer],
        }  # fmt: skip
    if kind == "wmts":
        return {
            "rel": "wmts", "href": record.path, "type": service.get("format", "image/png"),
            "wmts:layer": record.layer,
        }  # fmt: skip
    if kind == "tiles" and "{s}" not in record.path:
        return {"rel": "xyz", "href": record.path}
    return None


def band_assets(one: Listed) -> Json:
    """The bands of a satellite scene as files, the way archives list them."""
    if one.record.format != SCENE:
        return {}
    found: Json = {}
    about = {b.get("file"): (i, b) for i, b in enumerate(one.facts.get("bands", []), 1)}
    for file, path in files_of_scene(one):
        ending = file.lower().rpartition(".")[2]
        asset: Json = {"href": path if path.startswith("/vsi") else address(path)}
        asset["type"] = MEDIA["JPEG 2000" if ending == "jp2" else "GeoTIFF"]
        if file in about:
            number, facts = about[file]
            asset |= {"roles": ["data"], "bands": [band(facts, number)]}
            found[facts.get("description") or f"band{number}"] = asset
        else:
            found["visual"] = asset | {"roles": ["visual"], "title": "Natural colours"}
    return found


def files_of_scene(one: Listed) -> list[tuple[str, str]]:
    """Its picture and its bands, as named in the product and as a path that GDAL opens."""
    path = PureWindowsPath(one.record.path)
    ending = path.suffix.lower()
    if ending in (".zip", ".tar"):
        home = f"/vsi{ending[1:]}/{path.as_posix()}"
    elif ending in (".safe", ".sen3"):
        home = path.as_posix()
    else:
        home = path.parent.as_posix()
    names = [one.facts.get("picture"), *(b.get("file") for b in one.facts.get("bands", []))]
    return [(name, f"{home}/{name}") for name in names if name]


TYPES = {"Byte": "uint8", "Int8": "int8", "UInt16": "uint16", "Int16": "int16",
         "UInt32": "uint32", "Int32": "int32", "Float32": "float32", "Float64": "float64",
         "Float16": "float16", "Int64": "int64", "UInt64": "uint64"}  # fmt: skip


def band(facts: Json, number: int) -> Json:
    found: Json = {"name": facts.get("description") or f"band {number}"}
    if kind := TYPES.get(facts.get("type", "")):
        found["data_type"] = kind
    if facts.get("meaning"):
        found["eo:common_name"] = facts["meaning"]
    if facts.get("wavelength"):
        found["eo:center_wavelength"] = facts["wavelength"]
    if facts.get("nodata") is not None:
        found["nodata"] = facts["nodata"]
    if facts.get("unit"):
        found["unit"] = facts["unit"]
    return found


def link(rel: str, href: str, title: str | None = None, kind: str = "application/json") -> Json:
    found = {"rel": rel, "href": href, "type": kind}
    return {**found, "title": title} if title else found


def extent(items: list[Json]) -> Json:
    """The whole first, as the standard wants it."""
    boxes = [one["bbox"] for one in items]
    starts, ends = [], []
    for one in items:
        about = one["properties"]
        starts.append(about.get("start_datetime") or about["datetime"])
        ends.append(about.get("end_datetime") or about["datetime"])
    return {
        "spatial": {
            "bbox": [
                [
                    min(b[0] for b in boxes), min(b[1] for b in boxes),
                    max(b[2] for b in boxes), max(b[3] for b in boxes),
                ]
            ]
        },
        "temporal": {"interval": [[min(starts), max(ends)]]},
    }  # fmt: skip


def as_zip(datasets: Iterable[Listed]) -> bytes:
    """A catalogue of files: one collection per source, one file per dataset."""
    sources: dict[str, list[Json]] = {}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as pack:

        def put(name: str, content: Json) -> None:
            pack.writestr(name, json.dumps(content, ensure_ascii=False, indent=1))

        for one in datasets:
            if one.shape is None:
                continue
            number = list(sources).index(one.record.source) + 1 if (
                one.record.source in sources) else len(sources) + 1  # fmt: skip
            found = item(
                one,
                [
                    link("root", "../../catalog.json"),
                    link("parent", "../collection.json"),
                    link("collection", "../collection.json"),
                ],
                f"source-{number}",
            )
            put(f"source-{number}/items/{one.record.uid}.json", found)
            small = {"id": found["id"], "bbox": found["bbox"], "properties": found["properties"]}
            sources.setdefault(one.record.source, []).append(small)
        for number, (name, items) in enumerate(sources.items(), 1):
            put(
                f"source-{number}/collection.json",
                {
                    "type": "Collection",
                    "stac_version": VERSION,
                    "id": f"source-{number}",
                    "title": name,
                    "description": f"Datasets in “{name}”",
                    "license": "other",
                    "extent": extent(items),
                    "links": [
                        link("root", "../catalog.json"),
                        link("parent", "../catalog.json"),
                        *(
                            link("item", f"items/{i['id']}.json", i["properties"]["title"],
                                 "application/geo+json")
                            for i in items
                        ),
                    ],
                },
            )  # fmt: skip
        put(
            "catalog.json",
            {
                "type": "Catalog",
                "stac_version": VERSION,
                "id": "geodacat",
                "title": "GeoDaCat",
                "description": "Spatial datasets listed by GeoDaCat.",
                "links": [
                    link("root", "catalog.json"),
                    *(
                        link("child", f"source-{i}/collection.json", name)
                        for i, name in enumerate(sources, 1)
                    ),
                ],
            },
        )
    return out.getvalue()
