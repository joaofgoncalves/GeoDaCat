"""GIS projects: which data they use. Runs only in a worker process.

Connections can hold passwords. Nothing of them is kept but the names of server, database and
table.
"""

import json
import os
import re
import zipfile
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from geodacat.extract.clouds import corners_of, from_code
from geodacat.extract.meshes import identify_text
from geodacat.extract.model import MAX_TEXT, Dataset, placed
from geodacat.formats import Format
from geodacat.geometry import place
from geodacat.paths import extended

MOST_LAYERS = 2000
LARGEST = 250_000_000  # bytes, unpacked
DATA = (
    "shp|gdb|mdb|gpkg|sqlite|tif|tiff|img|jp2|ecw|sid|asc|dem|nc|hdf|vrt|dxf|dwg|dgn|csv|dbf|kml|kmz|"
    "las|lasd|jpg|png"
)

SERVICES = (
    "wms", "WFS", "wcs", "arcgismapserver", "arcgisfeatureserver", "vectortile", "OAPIF",
)  # fmt: skip

# `NETCDF:"file.nc":temperature` names a part of a file.
INSIDE = re.compile(r'^(?:NETCDF|HDF5|HDF4_\w+:\w+|GPKG|SENTINEL2_\w+):"?(.+?)"?(?::([^:"]+))?$')


@dataclass(frozen=True)
class Layer:
    name: str
    kind: str  # vector, raster, service, database, ...
    path: str | None = None  # of the file, in full
    inside: str | None = None  # the layer or table in that file
    where: str | None = None  # server and database, or the address of a service


@dataclass(frozen=True)
class Project:
    title: str | None
    version: str | None
    layers: list[Layer]
    extent: tuple[float, float, float, float] | None = None
    crs: Any = None
    maps: int | None = None


def read_project(path: Path, fmt: Format) -> list[Dataset]:
    readers = {
        "QGIS project": read_qgis,
        "ArcGIS project": read_arcgis,
        "ArcMap document": read_mxd,
    }
    found = readers[fmt.name](path)
    unique = list(dict.fromkeys(found.layers))[:MOST_LAYERS]
    corners = corners_of(found.extent[:2], found.extent[2:]) if found.extent else []
    status = (
        placed(place(corners, found.crs.key), found.crs)
        if corners and found.crs
        else {"placement": "none"}
    )
    return [
        Dataset(
            layer="", name=path.stem, kind="project", format=fmt.name,
            feature_count=len(unique),
            facts={
                "title": (found.title or "")[:MAX_TEXT] or None,
                "version": found.version,
                "maps": found.maps,
                "extent": list(found.extent) if found.extent else None,
                "layers": [asdict(layer) for layer in unique],
            },
            **status,
        )
    ]  # fmt: skip


def absolute(folder: Path, written: str) -> str:
    """A path as the project writes it, from the folder of the project if it is relative."""
    text = unquote(written) if written.startswith("file:") else written
    text = re.sub(r"^file:/{2,3}(?=[A-Za-z]:|\\)", "", text)
    if str(folder).startswith("/"):  # on Linux
        text = re.sub(r"^file://(localhost)?(?=/)", "", text)
    text = text.removeprefix("file:")
    place_ = PureWindowsPath(text)
    if str(folder).startswith("/") and not place_.drive:
        # A project may come from Windows.
        return os.path.normpath(folder / text.replace("\\", "/"))
    if not place_.drive:
        place_ = PureWindowsPath(folder) / place_
    parts: list[str] = []
    for part in place_.parts:
        if part == ".." and len(parts) > 1:
            parts.pop()
        elif part not in (".", ".."):
            parts.append(part)
    return str(PureWindowsPath(*parts))


def without_secrets(address: str) -> str:
    """`https://me:secret@host/wms?key=1` becomes `https://host/wms`."""
    found = urlsplit(address if "//" in address else f"//{address}")
    return f"{found.scheme + '://' if found.scheme else ''}{found.hostname or ''}{found.path}"[:500]


# ---------- QGIS ----------


def read_qgis(path: Path) -> Project:
    if path.suffix.lower() == ".qgz":
        with zipfile.ZipFile(extended(path)) as pack:
            name = next((n for n in pack.namelist() if n.lower().endswith(".qgs")), None)
            if name is None or pack.getinfo(name).file_size > LARGEST:
                raise RuntimeError("There is no project in this file.")
            root = ElementTree.fromstring(pack.read(name))
    else:
        file = Path(extended(path))
        if file.stat().st_size > LARGEST:
            raise RuntimeError("The project is too large to be read.")
        root = ElementTree.fromstring(file.read_bytes())
    if root.tag != "qgis":
        raise RuntimeError("This is not a QGIS project.")
    layers = []
    for node in root.iterfind("projectlayers/maplayer"):
        name = (node.findtext("layername") or "").strip()
        layers.append(qgis_layer(path.parent, name, node.get("type", ""),
                                 node.findtext("provider") or "",
                                 (node.findtext("datasource") or "").strip()))  # fmt: skip
    canvas = root.find("mapcanvas/extent")
    extent = None
    if canvas is not None:
        x1, y1, x2, y2 = (float(canvas.findtext(k) or 0) for k in ("xmin", "ymin", "xmax", "ymax"))
        extent = (x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None
    srs = root.find("projectCrs/spatialrefsys")
    crs = None
    if srs is not None:
        crs = identify_text(srs.findtext("authid") or "") or identify_text(
            srs.findtext("wkt") or ""
        )
    title = (root.findtext("title") or root.get("projectname") or "").strip()
    version = root.get("version", "").split("-")[0]
    return Project(title, f"QGIS {version}".strip(), layers, extent, crs)


def qgis_layer(folder: Path, name: str, kind: str, provider: str, source: str) -> Layer:
    if provider in ("postgres", "mssql", "oracle", "hana", "postgresraster"):
        parts = dict(re.findall(r"(\w+)='?((?:[^'\s]|(?<=\\)')+)'?", source))
        table = (
            "".join(re.findall(r'table="([^"]*)"(\."[^"]*")?', source)[0])
            if "table=" in source
            else ""
        )
        server = f"{parts.get('host', '')}/{parts.get('dbname', '')}".strip("/")
        return Layer(name, "database", inside=table.replace('"', "") or None, where=server or None)
    if provider in SERVICES:
        address = re.search(r"url='?([^'&\s]+)", source)
        text = unquote(address[1]) if address else source
        if text.startswith("file:"):
            return Layer(name, kind or "raster", absolute(folder, text))
        return Layer(name, "service", where=without_secrets(text))
    if provider in ("memory", "virtual", "") or not source:
        return Layer(name, provider or kind or "unknown")
    if provider == "spatialite":
        file = re.search(r"dbname='([^']+)'", source)
        table_ = re.search(r'table="([^"]+)"', source)
        return Layer(name, "vector", absolute(folder, file[1]) if file else None,
                     table_[1] if table_ else None)  # fmt: skip
    if inner := INSIDE.match(source):
        return Layer(name, kind, absolute(folder, inner[1]), inner[2])
    if "://" in source and not source.startswith("file:"):
        return Layer(name, "service", where=without_secrets(source))
    file_, *options = (source.split("?")[0] if provider == "delimitedtext" else source).split("|")
    inside = next((o.split("=", 1)[1] for o in options if o.startswith("layername=")), None)
    return Layer(name, kind or "vector", absolute(folder, file_), inside)


# ---------- ArcGIS Pro ----------


def read_arcgis(path: Path) -> Project:
    """A project is a ZIP of descriptions: JSON since Pro 3, XML before."""
    layers: list[Layer] = []
    maps = 0
    extent = crs = version = None
    for name, node in descriptions(path):
        for item in walk(node):
            kind = str(item.get("type", ""))
            if kind == "CIMMap":
                maps += 1
                if extent is None:
                    extent, crs = arcgis_extent(item)
            if kind == "CIMGISProject" or "productVersion" in item:
                version = version or str(item.get("version") or item.get("productVersion") or "")
            connection = item.get("dataConnection")
            if isinstance(connection, dict):
                layers.append(arcgis_layer(path.parent, str(named(item, name)), connection))
            table = item.get("featureTable")
            if isinstance(table, dict) and isinstance(table.get("dataConnection"), dict):
                layers.append(
                    arcgis_layer(path.parent, str(named(item, name)), table["dataConnection"])
                )
                table["dataConnection"] = None  # or it would be counted once more below
    return Project(None, f"ArcGIS Pro {version or ''}".strip(), layers, extent, crs, maps or None)


def named(item: dict[str, Any], otherwise: str) -> Any:
    return item.get("name") or item.get("displayName") or Path(otherwise).stem


def descriptions(path: Path) -> Iterator[tuple[str, Any]]:
    file = Path(extended(path))
    if path.suffix.lower() in (".mapx", ".lyrx"):
        if file.stat().st_size > LARGEST:
            raise RuntimeError("The file is too large to be read.")
        yield path.name, json.loads(file.read_text(encoding="utf-8-sig"))
        return
    left = LARGEST
    with zipfile.ZipFile(file) as pack:
        for info in pack.infolist():
            if not info.filename.lower().endswith((".json", ".xml")) or info.file_size > left:
                continue
            left -= info.file_size
            data = pack.read(info)
            try:
                if data.lstrip()[:1] == b"<":
                    yield info.filename, from_xml(ElementTree.fromstring(data))
                else:
                    yield info.filename, json.loads(data.decode("utf-8-sig"))
            except (ValueError, ElementTree.ParseError):
                continue  # one damaged part must not hide the others


def from_xml(node: ElementTree.Element) -> Any:
    """The XML of Pro 2 in the shape of the JSON of Pro 3."""
    if len(node) == 0:
        return node.text or ""
    kind = next((v for k, v in node.attrib.items() if k.endswith("}type")), node.tag)
    found: dict[str, Any] = {"type": kind.split(":")[-1].split("}")[-1]}
    for child in node:
        tag = child.tag.split("}")[-1]
        key, value = tag[:1].lower() + tag[1:], from_xml(child)
        if key in found:
            found[key] = [*(found[key] if isinstance(found[key], list) else [found[key]]), value]
        else:
            found[key] = value
    return found


def walk(node: Any) -> Iterator[dict[str, Any]]:
    waiting = [node]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            yield item
            waiting += item.values()
        elif isinstance(item, list):
            waiting += item


def arcgis_layer(folder: Path, name: str, connection: dict[str, Any]) -> Layer:
    text = str(connection.get("workspaceConnectionString") or "")
    factory = str(connection.get("workspaceFactory") or "")
    inside = str(connection.get("dataset") or "") or None
    address = connection.get("url") or connection.get("URL")
    if address:
        return Layer(name, "service", where=without_secrets(str(address)))
    file = re.search(r"DATABASE=([^;]+)", text, re.IGNORECASE)
    if factory in ("SDE", "Sql", "OLEDB") or re.search(r"SERVER=|INSTANCE=", text, re.IGNORECASE):
        server = re.search(r"(?:SERVER|INSTANCE)=([^;]+)", text, re.IGNORECASE)
        where = "/".join(m[1] for m in (server, file) if m)
        return Layer(name, "database", inside=inside, where=where[:300] or None)
    if not file:
        return Layer(name, factory.lower() or "unknown", inside=inside)
    place_ = absolute(folder, file[1])
    kind = "raster" if factory == "Raster" else "vector"
    if factory in ("FileGDB", "Access", "SQLite") or place_.lower().endswith((".gdb", ".gpkg")):
        return Layer(name, kind, place_, inside)
    if inside:  # a folder, and the name of a file in it
        ending = "" if PureWindowsPath(inside).suffix else ".shp" if factory == "Shapefile" else ""
        between = "/" if place_.startswith("/") else "\\"
        return Layer(name, kind, f"{place_.rstrip(between)}{between}{inside}{ending}")
    return Layer(name, kind, place_)


def arcgis_extent(map_: dict[str, Any]) -> tuple[Any, Any]:
    found = map_.get("defaultExtent") or map_.get("fullExtent") or {}
    srs = map_.get("spatialReference") or found.get("spatialReference") or {}
    try:
        code = int(srs.get("latestWkid") or srs.get("wkid") or 0)
        x1, y1, x2, y2 = (float(found[key]) for key in ("xmin", "ymin", "xmax", "ymax"))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None, None
    return ((x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None), from_code(code) if code else None


# ---------- ArcMap ----------


def read_mxd(path: Path) -> Project:
    """A format that only ArcMap knows. The paths in it can be recognised all the same."""
    file = Path(extended(path))
    if file.stat().st_size > LARGEST:
        raise RuntimeError("The document is too large to be read.")
    data = file.read_bytes()
    if data[:8] != bytes.fromhex("d0cf11e0a1b11ae1"):
        raise RuntimeError("This is not an ArcMap document.")
    layers = []
    pattern = re.compile(
        rf"(?:[A-Za-z]:|\\\\[\w.$-]+)\\[^\x00-\x1f<>\"|?*:]{{1,240}}?\.(?:{DATA})\b", re.I
    )
    for start in (0, 1):  # two bytes for each letter, from an even or an odd place
        text = data[start:].decode("utf-16-le", errors="replace")
        for hit in pattern.finditer(text):
            layers.append(
                Layer(PureWindowsPath(hit[0]).stem, "vector", absolute(path.parent, hit[0]))
            )
    return Project(None, "ArcMap", layers)
