"""A list of layers that QGIS opens with one double-click: a layer definition file (`.qlr`)."""

import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote, urlencode
from xml.etree.ElementTree import Element, SubElement

from geodacat.databases import Address, is_database, split
from geodacat.export.records import Listed, Record
from geodacat.export.stac import files_of_scene
from geodacat.scenes import FORMAT as SCENE

UNFIT = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # not allowed in XML, but in titles
SUBDATASETS = {"NetCDF": "NETCDF", "HDF5": "NETCDF", "GeoPackage": "GPKG"}


def as_qlr(datasets: Iterable[Listed]) -> bytes:
    root = Element("qlr")
    tree = SubElement(root, "layer-tree-group", {"name": "", "expanded": "1"})
    layers = SubElement(root, "maplayers")
    number = 0

    def add(group: Element, name: str, kind: str, provider: str, source: str, crs: str | None,
            visible: bool = True) -> None:  # fmt: skip
        nonlocal number
        number += 1
        key = f"geodacat_{number}"
        SubElement(group, "layer-tree-layer", {
            "id": key, "name": name, "providerKey": provider, "source": source,
            "checked": "Qt::Checked" if visible else "Qt::Unchecked", "expanded": "0",
        })  # fmt: skip
        layer = SubElement(layers, "maplayer", {"type": kind, "autoRefreshEnabled": "0"})
        SubElement(layer, "id").text = key
        SubElement(layer, "datasource").text = source
        SubElement(layer, "layername").text = name
        SubElement(layer, "provider").text = provider
        if crs and crs.upper().startswith("EPSG:"):
            system = SubElement(SubElement(layer, "srs"), "spatialrefsys")
            SubElement(system, "authid").text = crs.upper()

    for one in datasets:
        record = one.record
        name = record.title or record.name
        if record.format == SCENE:
            group = SubElement(tree, "layer-tree-group", {
                "name": name, "checked": "Qt::Checked", "expanded": "0",
            })  # fmt: skip
            for label, address, visible in scene_files(one):
                add(group, label, "raster", "gdal", address, record.crs, visible)
        elif service := one.facts.get("service"):
            if found := from_web(record, service):
                add(tree, name, *found)
        elif is_database(record.path):
            if source := postgres(one):
                add(tree, name, "vector", "postgres", source, record.crs)
        elif record.kind in ("vector", "table", "cad") and record.format != "DWG":
            layer = f"|layername={record.layer}" if record.layer else ""
            add(tree, name, "vector", "ogr", f"{record.path}{layer}", record.crs)
        elif record.kind == "raster":
            add(tree, name, "raster", "gdal", raster_source(one), record.crs)
    ElementTree.indent(root)
    text: bytes = ElementTree.tostring(root, encoding="utf-8", xml_declaration=False)
    return b"<!DOCTYPE qgis-layer-definition>\n" + UNFIT.sub(b"", text)


def from_web(record: Record, service: dict[str, Any]) -> tuple[str, str, str, str] | None:
    """Kind, provider, address and system of a layer that QGIS asks from the same service.
    QGIS shows scenes of a STAC service in a window of its own, not as a layer."""
    kind, url = service["kind"], record.path
    if kind == "tiles":
        parts = {"type": "xyz", "url": url, "zmin": service.get("from_zoom") or 0,
                 "zmax": service.get("to_zoom") or 19}  # fmt: skip
        return "raster", "wms", urlencode(parts, quote_via=quote), "EPSG:3857"
    if kind in ("wms", "wmts"):
        styles = service.get("styles") or [{"name": ""}]
        crs = service.get("matrix_crs") or record.crs or "EPSG:3857"
        parts = {
            "crs": crs, "format": service.get("format") or "image/png", "layers": record.layer,
            "styles": styles[0]["name"] if kind == "wmts" else "", "url": url,
        }  # fmt: skip
        if kind == "wmts":
            parts["tileMatrixSet"] = service.get("matrix_set")
        return "raster", "wms", urlencode(parts, quote_via=quote), crs
    if kind == "arcgis":
        crs = record.crs or "EPSG:3857"
        said = {
            "crs": crs, "format": service.get("format") or "PNG32",
            "layer": "" if service.get("single") else record.layer, "url": url,
        }  # fmt: skip
        return "raster", "arcgismapserver", quoted(said), crs
    if kind in ("wfs", "features"):
        said = {"pagingEnabled": "true", "restrictToRequestBBOX": "1",
                "typename": record.layer, "url": url}  # fmt: skip
        if kind == "wfs":
            said["version"] = "auto"
        return "vector", "WFS" if kind == "wfs" else "OAPIF", quoted(said), "EPSG:4326"
    return None


def quoted(said: dict[str, Any]) -> str:
    return " ".join(
        "{}='{}'".format(key, str(value).replace("\\", "\\\\").replace("'", "\\'"))
        for key, value in said.items()
    )


def raster_source(one: Listed) -> str:
    record = one.record
    if not record.layer:
        return record.path
    prefix = SUBDATASETS.get(record.format)
    if prefix == "GPKG":
        return f"GPKG:{record.path}:{record.layer}"
    return f'{prefix}:"{record.path}":{record.layer}' if prefix else record.path


def scene_files(one: Listed) -> list[tuple[str, str, bool]]:
    """QGIS knows files, not scenes. So the picture comes first, then the bands one by one."""
    labels = {
        band.get("file"): " ".join(p for p in (band.get("description"), band.get("meaning")) if p)
        for band in one.facts.get("bands", [])
    }
    found: list[tuple[str, str, bool]] = []
    for file, path in files_of_scene(one):
        found.append((labels.get(file, "Natural colours"), path, not found))
    return found


def postgres(one: Listed) -> str | None:
    """Without the password. QGIS asks for it."""
    address, schema, table = split(one.record.path)
    at = Address.parse(address)
    field = one.facts.get("shape_column") or one.record.layer
    if not re.fullmatch(r"[^'\\]*", f"{at.database}{at.user}{at.host}"):
        return None
    place = f" ({field})" if field else ""
    return (
        f"dbname='{at.database}' host={at.host} port={at.port} user='{at.user}' "
        f'table="{schema}"."{table}"{place}'
    )
