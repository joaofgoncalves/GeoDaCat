"""Bounds and titles are read once. Only copies of the saved map move."""

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel
from pyproj import Transformer

from geodacat.composer import frames, pages
from geodacat.composer import model as m
from geodacat.composer.service import Layers
from geodacat.errors import Refused


class Series(BaseModel):
    layer: str
    field: str = ""
    group: bool = False
    fixed: bool = False
    fade: bool = False


@dataclass
class Area:
    title: str
    bounds: tuple[float, float, float, float]
    ids: list[int] = field(default_factory=list)


def collect(layer: Any, crs: str | None, options: Series) -> dict[str, Any]:
    srs = layer.GetSpatialRef()
    source = srs.ExportToWkt() if srs else crs
    if not source or (options.field and layer.GetLayerDefn().GetFieldIndex(options.field) < 0):
        return {"status": "missing"}
    convert = Transformer.from_crs(source, "EPSG:4326", always_xy=True)
    areas: dict[str, Area] = {}
    for feature in layer:
        geo = feature.GetGeometryRef()
        if not geo or geo.IsEmpty():
            continue
        fid = feature.GetFID()
        title = feature.GetFieldAsString(options.field) if options.field else str(fid)
        key = title if options.group else str(fid)
        left, right, bottom, top = geo.GetEnvelope()
        bounds = convert.transform_bounds(left, bottom, right, top, errcheck=True)
        if key not in areas:
            if len(areas) >= 500:
                return {"status": "overflow"}
            areas[key] = Area(title[:300] or "(blank)", bounds)
        area = areas[key]
        west, south, east, north = area.bounds
        area.bounds = (
            min(west, bounds[0]),
            min(south, bounds[1]),
            max(east, bounds[2]),
            max(north, bounds[3]),
        )
        area.ids.append(fid)
    return {"status": "read", "areas": [vars(area) for area in areas.values()]}


def plan(doc: m.MapDocument, layers: Layers, options: Series) -> list[Area]:
    layer = next((x for x in doc.layers if x.id == options.layer), None)
    if not isinstance(layer, m.VectorLayer) or not any(
        f.role == "map" and layer in doc.shown(f) for f in doc.frames
    ):
        raise Refused("Choose a visible vector layer in a main map.")
    result = layers.describe(
        str(layer.dataset), "vector", do="series", options=options.model_dump()
    )
    if result.get("status") == "overflow":
        raise Refused("A series can have up to 500 pages.")
    if not result.get("areas"):
        raise Refused("Check the series layer, field and coordinate system.")
    return [Area(**a) for a in result["areas"]]


def page(doc: m.MapDocument, systems: list[str], options: Series, area: Area) -> m.MapDocument:
    copy = doc.model_copy(deep=True)
    for part in copy.frames:
        if part.role != "map" or all(x.id != options.layer for x in copy.shown(part)):
            continue
        west, south, east, north = area.bounds
        part.centre = ((west + east) / 2, (south + north) / 2)
        frame = pages.frame_of(part, systems)
        part.centre, scale = frames.fit(area.bounds, frame.crs, frame.width, frame.height)
        if not options.fixed and (west != east or south != north):
            part.scale = scale
            part.crs = frame.crs
    for part in copy.frames:
        for note in part.notes:
            note.text = note.text.replace("{series}", area.title)
    for item in copy.elements:
        if isinstance(item, m.TextElement):
            item.text = item.text.replace("{series}", area.title)
    return copy
