"""Layers of web services as entries of the catalogue: listed, described, drawn."""

import hashlib
import json
import math
import sqlite3
import time
from dataclasses import replace
from typing import Any

import shapely
from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry.base import BaseGeometry

from geodacat.crawl.grouping import Asset
from geodacat.crawl.readers import Answer, Drawing, ReaderProcess
from geodacat.extract.documents import Document
from geodacat.extract.model import Dataset
from geodacat.extract.services import METRE, system
from geodacat.geometry import reference
from geodacat.online import plans
from geodacat.online.address import KINDS, PICTURES, Address
from geodacat.online.client import Ask, Local, Online, Unanswered
from geodacat.online.plans import Bounds, Look, NotPossible, Record
from geodacat.preview.image import Output

SAMPLE = 200  # shapes that say which columns there are
FOR_PREVIEW = 1000
FOR_TABLE = 3000
FOR_VIEW = 2000
FOR_MAP = 10_000
FOR_COPY = 100_000
LAYER = "layer"  # its name in a GeoPackage of ours
WORLD = (-180.0, -90.0, 180.0, 90.0)
MOST_STYLES = 60


class Options(BaseModel):
    """What the user chose about a service."""

    model_config = ConfigDict(extra="ignore")

    layers: list[str] | None = None  # None: all, those of tomorrow too
    credit: str = Field(default="", max_length=500)
    title: str = ""
    provider: str = ""
    terms: str = ""
    abstract: str = ""
    # Of map tiles, which cannot say it themselves.
    from_zoom: int = Field(default=0, ge=0, le=24)
    to_zoom: int = Field(default=19, ge=0, le=24)


def options_of(db: sqlite3.Connection, root: str) -> Options:
    row = db.execute("SELECT service FROM source WHERE path = ?", (root,)).fetchone()
    return Options.model_validate_json(row[0]) if row and row[0] else Options()


def assets_of(root: str, service: Record, options: Options) -> list[Asset]:
    """The chosen layers in the place of files."""
    wanted = None if options.layers is None else set(options.layers)
    found = []
    for layer in service["layers"]:
        if wanted is not None and layer["name"] not in wanted:
            continue
        said = json.dumps([root, layer, options.credit], sort_keys=True)
        found.append(
            Asset(
                path=layer["name"], folder=layer["folder"], name=layer["title"][:300],
                format=KINDS[Address.parse(root).kind], members=(), size=0,
                modified_ns=time.time_ns(), cloud_only=False,
                signature=hashlib.blake2b(said.encode(), digest_size=16).hexdigest(),
            )
        )  # fmt: skip
    return found


# ---------- facts ----------


def outline(box: list[float] | None) -> BaseGeometry:
    west, south, east, north = box or WORLD
    if west <= east:
        return shapely.box(west, south, east, north)
    return shapely.union_all(
        [shapely.box(west, south, 180, north), shapely.box(-180, south, east, north)]
    )


def credit_of(service: Record, layer: Record, options: Options) -> str:
    own = (layer.get("credit") or {}).get("text") or ""
    return options.credit or own or service["provider"] or service["title"]


def describe(online: Online, path: str, options: Options, ask: Ask) -> Answer:
    """Like a reader answers about a file. Raises Unanswered."""
    service, layer = online.layer(path, ask)
    credit = credit_of(service, layer, options)
    known: dict[str, Any] = {
        "kind": service["kind"], "title": service["title"], "layer": layer["name"],
        "credit": credit, "credit_url": (layer.get("credit") or {}).get("url") or "",
        "terms": service["terms"] or layer.get("licence") or "", "about": layer["about"],
        "styles": [
            {"name": s["name"], "title": s["title"]} for s in layer["styles"][:MOST_STYLES]
        ],
        "time": layer["time"], "period": layer.get("period"), "from_scale": layer.get("from_scale"),
        "to_scale": layer.get("to_scale"), "queryable": bool(layer.get("queryable")),
        "from_zoom": layer.get("from_zoom"), "to_zoom": layer.get("to_zoom"),
        **for_others(service, layer),
    }  # fmt: skip
    known = {key: value for key, value in known.items() if value not in (None, "", [])}
    if service["kind"] in PICTURES:
        dataset = picture_layer(service, layer)
    else:
        dataset = shape_layer(online, path, layer, ask)
    code = dataset.crs_code
    ref = reference(code) if code else None
    dataset = replace(
        dataset, name=layer["title"], layer="", format=KINDS[service["kind"]], placement="placed",
        footprint=shapely.to_wkb(outline(layer["bbox"]), hex=True),
        crs_name=ref.name if ref else None, facts={**dataset.facts, "service": known},
    )  # fmt: skip
    return Answer("read", [dataset], [document(service, layer, credit)])


def for_others(service: Record, layer: Record) -> dict[str, Any]:
    """What other programs need to be told to open the same layer."""
    if service["kind"] == "wms":
        return {"format": plans.picture_format(service["formats"])}
    if service["kind"] == "arcgis":
        return {"format": "JPGPNG" if service["images"] else "PNG32", "single": is_single(service)}
    if service["kind"] != "wmts" or not (names := layer["sets"]):
        return {}
    sets = service["sets"]
    name = min(names, key=lambda n: (sets[n]["crs"] != plans.WEB, -len(sets[n]["matrices"])))
    return {
        "format": plans.picture_format(layer["formats"]), "matrix_set": name,
        "matrix_crs": sets[name]["crs"],
    }  # fmt: skip


def is_single(service: Record) -> bool:
    """Whether an ArcGIS server has one picture, and no layers with numbers."""
    return bool(service["images"] or service["matrices"])


def picture_layer(service: Record, layer: Record) -> Dataset:
    if service["kind"] == "tiles":
        offered = [plans.WEB]
    elif service["kind"] == "arcgis":
        code = service["crs"] or plans.WEB
        return Dataset("", "", "raster", "", "placed", crs_code=code, facts={"systems": [code]})
    elif service["kind"] == "wmts":
        offered = [service["sets"][name]["crs"] for name in layer["sets"]]
    else:
        offered = service["systems"][layer["systems"]] if service["systems"] else []
    code = plans.WEB if plans.WEB in offered else next(
        (code for code in offered if system(code) is not None), None
    )  # fmt: skip
    code = "EPSG:4326" if code == "CRS:84" else code
    facts = {"systems": list(dict.fromkeys(offered))[:30]}
    return Dataset("", "", "raster", "", "placed", crs_code=code, facts=facts)


def shape_layer(online: Online, path: str, layer: Record, ask: Ask) -> Dataset:
    """A few of its shapes say what all of them are like."""
    local = online.shapes(path, None, SAMPLE, ask)
    code = layer["crs"] if layer["crs"] and system(layer["crs"]) else "EPSG:4326"
    if local.path is None:
        return Dataset("", "", "vector", "", "placed", crs_code=code, feature_count=0)
    found = ask(
        {"do": "read", "path": str(local.path), "format": local.format, "members": []}
    )  # fmt: skip
    if found["status"] != "read" or not found["datasets"]:
        raise Unanswered(found.get("problem") or "The service hands over no shapes.")
    sample = Dataset(**found["datasets"][0])
    count = local.matched if local.matched is not None else sample.feature_count
    if local.partial and local.matched is None:
        count = None
    facts = {key: value for key, value in sample.facts.items() if key in ("fields", "geometry")}
    return replace(
        sample, crs_code=code, crs_wkt=None, feature_count=count, facts=facts,
        kind="vector" if sample.geometry_type else "table",
    )  # fmt: skip


def document(service: Record, layer: Record, credit: str) -> Document:
    """In the place of a metadata file, so that its words are found."""
    period = layer.get("period") or []
    days = [day[:10] for day in period if day]
    if time_ := layer.get("time"):
        days = [str(time_["default"])[:10]]
    said = {
        "title": [layer["title"]], "abstract": [layer["abstract"] or service["abstract"]],
        "keywords": layer["keywords"], "organisations": [service["provider"] or credit],
        "dates": days, "licence": [service["terms"], layer.get("licence") or ""],
    }  # fmt: skip
    content = {key: [v for v in values if v] for key, values in said.items()}
    original = json.dumps(layer, ensure_ascii=False, indent=1)[:200_000]
    return Document(
        service["title"][:200], "Web service", original, {k: v for k, v in content.items() if v}
    )


# ---------- pictures of layers ----------


def flat(box: list[float] | None) -> Bounds:
    """In the units of web maps. Of a layer on both sides of the antimeridian, the larger part."""
    west, south, east, north = box or WORLD
    if west > east:
        west, east = (west, 180.0) if 180 - west >= east + 180 else (-180.0, east)
    limit = plans.DEEPEST
    south, north = max(-limit, min(limit, south)), max(-limit, min(limit, north))
    found = plans.between("EPSG:4326", plans.WEB).transform_bounds(west, south, east, north)
    x0, y0, x1, y1 = found
    least = 200.0  # metres, for a layer with a single point
    if x1 - x0 < least:
        x0, x1 = (x0 + x1 - least) / 2, (x0 + x1 + least) / 2
    if y1 - y0 < least:
        y0, y1 = (y0 + y1 - least) / 2, (y0 + y1 + least) / 2
    return x0, y0, x1, y1


def draw(online: Online, path: str, output: Output, reader: ReaderProcess) -> Drawing:
    """A preview. Raises Unanswered."""
    service, layer = online.layer(path, reader.ask)
    try:
        if service["kind"] not in PICTURES:
            local = online.shapes(path, None, FOR_PREVIEW, reader.ask)
        else:
            bounds = flat(layer["bbox"])
            wide, high = bounds[2] - bounds[0], bounds[3] - bounds[1]
            pixel = max(wide, high) / output.size
            if (limit := layer.get("to_scale")) and pixel / METRE > limit:
                nice = f"{round(limit, -max(0, int(math.log10(limit)) - 1)):,.0f}"
                return Drawing(None, problem=f"This layer shows nothing until 1 : {nice}.")
            size = max(1, round(wide / pixel)), max(1, round(high / pixel))
            local = online.picture(path, plans.WEB, bounds, size, Look(), reader.ask)
    except NotPossible as error:
        return Drawing(None, problem=str(error))
    if local.path is None:
        return Drawing(None, problem="The service shows nothing for the whole of this layer.")
    made = draw_local(local, output, reader)
    # The outline of a few shapes would be drawn as that of all of them.
    return replace(made, outline=None, facts={}, partial=local.partial)


def draw_local(local: Local, output: Output, reader: ReaderProcess) -> Drawing:
    assert local.path
    is_picture = local.format == "GeoTIFF"
    layer, kind = ("", "raster") if is_picture else (LAYER, "vector")
    return reader.draw(local.path, local.format, layer, kind, local.crs, output)


# ---------- shapes of layers ----------


def around_view(view: Bounds) -> Bounds:
    """A little more than what is looked at, the same for views that lie close to each other, so
    that moving the map a little asks the service for nothing."""
    size = max(view[2] - view[0], view[3] - view[1], 1e-6)
    step = 2.0 ** math.ceil(math.log2(size)) / 2
    return (
        max(-180.0, math.floor(view[0] / step) * step),
        max(-90.0, math.floor(view[1] / step) * step),
        min(180.0, math.ceil(view[2] / step) * step),
        min(90.0, math.ceil(view[3] / step) * step),
    )


# What a table without rows answers to any question.
NOTHING: dict[str, Any] = {
    "columns": [], "rows": [], "total": 0, "partial": False, "has_shapes": False,
    "features": [], "in_view": 0, "shape": None, "cells": [],
}  # fmt: skip


def table_task(online: Online, question: dict[str, Any], ask: Ask) -> dict[str, Any] | None:
    """The question about a table, for a file with the shapes. None when there are no shapes.
    Raises Unanswered."""
    path, view = question["path"], question.get("view")
    local = (
        online.shapes(path, around_view(view), FOR_VIEW, ask)
        if view else online.shapes(path, None, FOR_TABLE, ask)
    )  # fmt: skip
    if local.path is None:
        return None
    return {
        **question, "path": str(local.path), "format": local.format, "layer": LAYER,
        "crs": local.crs, "is_part": local.partial,
    }  # fmt: skip
