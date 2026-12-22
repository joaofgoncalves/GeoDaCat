"""New maps that look right from the first moment: layers in a sensible order, the map fitted
to them at a round scale, title, scale bar and north arrow in their places."""

import json
import sqlite3
from collections.abc import Callable
from typing import Any, Literal
from uuid import UUID

import shapely

from geodacat.composer import frames, suggest
from geodacat.composer.model import (
    MOST_LAYERS,
    AreaLook,
    FootprintLayer,
    LineLook,
    MapDocument,
    PointLook,
    RasterLayer,
    RasterStyle,
    VectorLayer,
    VectorStyle,
)
from geodacat.errors import Refused
from geodacat.geometry import around

DRAWN_DRAWINGS = ("DXF",)  # drawings whose content GDAL can draw; DWG and IFC only describe
PAGE = {"width": 297.0, "height": 210.0, "margin": 10.0}
MAP = {"anchor": "top-left", "dx": 0.0, "dy": 12.0, "width": 277.0, "height": 160.0}
WORLD = ((0.0, 20.0), 100_000_000.0)

ROWS = """SELECT d.id, d.uid, coalesce(nullif(e.title, ''), d.name) AS name, d.kind, d.format,
                 d.geometry_type, s.style AS remembered
          FROM dataset d LEFT JOIN layer_style s ON s.dataset_id=d.id
          LEFT JOIN edit e ON e.dataset_id = d.id WHERE d.id = ?"""


def lighter(colour: str, share: float = 0.72) -> str:
    """The same colour mixed with white, for fills under their outline."""
    value = int(colour[1:], 16)
    parts = [(value >> shift & 255) for shift in (16, 8, 0)]
    return "#" + "".join(f"{round(part + (255 - part) * share):02x}" for part in parts)


def vector_style(colour: str) -> VectorStyle:
    return VectorStyle(
        point=PointLook(fill=colour),
        line=LineLook(colour=colour, width=0.4),
        area=AreaLook(fill=lighter(colour), outline=LineLook(colour=colour, width=0.25)),
    )


def rows_of(db: sqlite3.Connection, ids: list[int]) -> list[dict[str, Any]]:
    found = (db.execute(ROWS, (number,)).fetchone() for number in ids)
    return [dict(row) for row in found if row is not None]


First = Callable[[str, str], RasterStyle | None]


def layers_for(
    rows: list[dict[str, Any]], taken: set[str], used: set[str], first: First | None = None
) -> list[Any]:
    """Layers for datasets, top first. `taken` holds ids, `used` colours already in the map."""
    made: list[Any] = []
    others: list[UUID] = []

    def new_id() -> str:
        number = 1
        while f"l{number}" in taken:
            number += 1
        taken.add(f"l{number}")
        return f"l{number}"

    if sum(row["kind"] in ("cad", "raster", "vector") for row in rows) > MOST_LAYERS:
        raise Refused(f"A map can show at most {MOST_LAYERS} layers.")
    for row in sorted(rows, key=suggest.order):
        kind, name = row["kind"], row["name"]
        if kind == "raster":
            style = first(row["uid"], name) if first and not row.get("remembered") else None
            made.append(RasterLayer(id=new_id(), dataset=row["uid"], name=name, style=style))
        elif kind == "vector" or (kind == "cad" and row["format"] in DRAWN_DRAWINGS):
            colour = next((c for c in suggest.COLOURS if c not in used), suggest.COLOURS[0])
            used.add(colour)
            made.append(
                VectorLayer(
                    id=new_id(),
                    dataset=row["uid"],
                    name=name,
                    geometry=suggest.geometry(row.get("geometry_type")),
                    style=vector_style(colour),
                )
            )
        elif kind != "table":
            others.append(UUID(row["uid"]))
    for layer in made[:-1]:
        if isinstance(layer, RasterLayer) and layer.style and layer.style.mode == "relief":
            layer.blend = "multiply"
    defaults = {r["uid"]: json.loads(r["remembered"]) for r in rows if r.get("remembered")}
    for i, layer in enumerate(made):
        kept = defaults.get(str(layer.dataset))
        if kept and kept["kind"] == layer.kind:
            made[i] = type(layer).model_validate({**layer.model_dump(), **kept})
    if others:
        made.insert(0, FootprintLayer(id=new_id(), datasets=others, name="Footprints"))
    return made


def area_of(db: sqlite3.Connection, uids: list[str]) -> tuple[float, float, float, float] | None:
    """West, south, east, north of the footprints, in degrees."""
    if not uids:
        return None
    rows = db.execute(
        f"""SELECT f.shape FROM footprint_part f JOIN dataset d ON d.id = f.dataset_id
            WHERE d.uid IN ({",".join("?" * len(uids))})""",
        uids,
    ).fetchall()
    if not rows:
        return None
    return around(shapely.bounds(shapely.from_wkb([row[0] for row in rows])))


def own_data(db: sqlite3.Connection, uids: list[str]) -> list[str]:
    """Without layers of web services, which often cover the world, unless there is nothing else."""
    rows = db.execute(
        """SELECT uid FROM dataset WHERE uid IN (SELECT value FROM json_each(?))
             AND facts ->> '$.service' IS NULL""",
        (json.dumps(uids),),
    )
    return [row[0] for row in rows] or uids


def starting(
    db: sqlite3.Connection, ids: list[int], systems: list[str], first: First | None = None
) -> tuple[str, MapDocument]:
    """A name and a first document for these datasets, which may be none."""
    rows = rows_of(db, ids)
    layers = layers_for(rows, set(), set(), first)
    if len(layers) > MOST_LAYERS:
        raise Refused(f"A map can show at most {MOST_LAYERS} layers.")
    name = rows[0]["name"] if len(rows) == 1 else "New map"
    document = MapDocument.model_validate({
        "page": PAGE,
        "layers": [layer.model_dump() for layer in layers],
        "frames": [{"id": "main", "box": MAP, "centre": WORLD[0], "scale": WORLD[1]}],
        "elements": [
            {"id": "title", "kind": "title", "text": name, "size": 16, "bold": True,
             "box": {"anchor": "top-left"}},
            {"id": "scale_bar", "kind": "scale_bar", "frame": "main",
             "box": {"anchor": "bottom-left"}},
            {"id": "scale", "kind": "scale", "frame": "main", "box": {"anchor": "bottom"}},
            {"id": "north", "kind": "north_arrow", "frame": "main",
             "box": {"anchor": "bottom-right", "height": 12}},
        ],
    })  # fmt: skip
    if explains(document):
        document = arrange(document, "column")  # with a legend beside the map
    return name, fitted(db, document, systems)


def explains(document: MapDocument) -> bool:
    """Whether a reader needs a legend: several layers, or colours that stand for something."""
    if len(document.layers) > 1:
        return True
    for layer in document.layers:
        if isinstance(layer, RasterLayer) and layer.style and layer.style.mode != "rgb":
            return True
        if isinstance(layer, VectorLayer) and layer.style.by:
            return True
    return False


def fitted(db: sqlite3.Connection, document: MapDocument, systems: list[str]) -> MapDocument:
    """The first map centred on all its layers, at a round scale."""
    uids = document.datasets()
    area = area_of(db, own_data(db, uids))
    if area is None or not document.frames:
        return document
    first = document.frames[0]
    centre, width = frames.middle_of(area)
    crs = first.crs or frames.automatic(centre, width, systems)
    found, scale = frames.fit(area, crs, first.box.width, first.box.height)
    moved = first.model_copy(update={"centre": found, "scale": scale})
    return document.model_copy(update={"frames": [moved, *document.frames[1:]]})


def added(
    db: sqlite3.Connection, document: MapDocument, ids: list[int], first: First | None = None
) -> MapDocument:
    """The same map with layers for more datasets on top. Those it shows already are left out."""
    there = set(document.datasets())
    rows = [row for row in rows_of(db, ids) if row["uid"] not in there]
    taken = {part.id for part in (*document.layers, *document.frames, *document.elements)}
    used = {layer.style.line.colour for layer in document.layers if isinstance(layer, VectorLayer)}
    new = layers_for(rows, taken, used, first)
    kept = {r["uid"] for r in rows if r.get("remembered")}
    if any(isinstance(old, RasterLayer) for old in document.layers):
        for layer in new:
            if isinstance(layer, RasterLayer) and str(layer.dataset) in kept:
                continue
            if isinstance(layer, RasterLayer) and layer.style and layer.style.mode == "relief":
                layer.blend = "multiply"
    layers = [*new, *document.layers]
    if len(layers) > MOST_LAYERS:
        raise Refused(f"A map can show at most {MOST_LAYERS} layers.")
    return document.model_copy(update={"layers": layers})


Preset = Literal["map", "strip", "column", "boxes", "two", "three", "four"]


def arrange(document: MapDocument, preset: Preset) -> MapDocument:
    """Replace the page furniture in one undoable step. Keep layer styles and the main view."""
    from geodacat.composer import model as m

    page = document.page
    w, h = page.width - 2 * page.margin, page.height - 2 * page.margin
    count = {"two": 2, "three": 3, "four": 4}.get(preset, 1)
    cols, rows = 2 if count == 4 else count, 2 if count == 4 else 1
    gap = min(4, w / 12, h / 12)
    head = min(12, h * 0.14) if preset in ("strip", "column", "two", "three", "four") else 0
    foot = min(18, h * 0.19) if preset in ("strip", "column", "two", "three", "four") else 0
    if count > 1:
        foot = min(26, h * 0.245)
    side = min(60, w * 0.32) if preset == "column" else 0
    width = (w - side - gap * (cols - 1)) / cols
    height = (h - head - foot - gap * (rows - 1)) / rows
    source = document.frames[0] if document.frames else None
    ids = {layer.id for layer in document.layers}

    def unique(key: str) -> str:
        while key in ids:
            key += "_"
        ids.add(key)
        return key

    panels: list[m.MapFrame] = []
    rasters = [
        layer.id for layer in document.layers if isinstance(layer, RasterLayer) and layer.visible
    ]
    for number in range(count):
        bottom = count == 4 and number >= 2
        box = m.MapBox(
            anchor=("bottom-right" if number % 2 else "bottom-left")
            if bottom
            else ("top-right" if number % 2 else "top-left"),
            dy=foot if bottom else head,
            width=width,
            height=height,
        )
        if count == 3:
            box.anchor = "top-left" if number == 0 else "top" if number == 1 else "top-right"
        hidden = (
            [key for index, key in enumerate(rasters) if index != number]
            if len(rasters) == count and count > 1
            else []
        )
        panels.append(
            m.MapFrame(
                id=unique("main" if not number else f"map{number + 1}"),
                box=box,
                hidden_layers=hidden,
                place_names=source.place_names if source else True,
                basemap=source.basemap if source else "none",
                linked_to=panels[0].id if number else None,
                letter="abcd"[number] if count > 1 else "",
                lock_scale=source.lock_scale if source else False,
                lock_centre=source.lock_centre if source else False,
                centre=source.centre if source else WORLD[0],
                scale=source.scale if source else WORLD[1],
                crs=source.crs if source else None,
            )
        )
    elements: list[m.Element] = []
    key = panels[0].id
    overlay = preset == "boxes"
    pad = gap if overlay else 0
    if preset != "map" and min(w, h) >= 30:
        title = next(
            (
                e.text
                for e in document.elements
                if isinstance(e, m.TextElement) and e.kind == "title"
            ),
            document.layers[0].name if document.layers else "Map",
        )
        elements.append(
            m.TextElement(
                id=unique("title"),
                kind="title",
                text=title,
                bold=True,
                size=11 if w < 120 else 16,
                panel=overlay,
                box=m.Box(
                    dx=pad, dy=pad, width=w - 2 * pad, height=(head or min(12, h * 0.2)) * 0.9
                ),
            )
        )
        elements.append(
            m.NorthArrow(
                id=unique("north"),
                frame=key,
                panel=overlay,
                box=m.Box(
                    anchor="bottom-right",
                    dx=pad,
                    dy=pad,
                    height=min(12, foot * 0.85 if foot else h * 0.22),
                ),
            )
        )
        if w >= 60 and h >= 50:
            elements.append(
                m.ScaleBar(
                    id=unique("scale_bar"),
                    frame=key,
                    panel=overlay,
                    size=6 if w < 95 else 8,
                    box=m.Box(
                        anchor="bottom-left",
                        dx=pad,
                        dy=pad,
                        width=min(40, w * (0.18 if count > 1 else 0.32)),
                    ),
                )
            )
        if preset in ("strip", "column") and w >= 130:
            elements.append(m.ScaleText(id=unique("scale"), frame=key, box=m.Box(anchor="bottom")))
        if preset in ("boxes", "column", "two", "three", "four"):
            top = (head or min(12, h * 0.2)) + pad + 1
            elements.append(
                m.Legend(
                    id=unique("legend"),
                    size=7 if w < 130 else 8,
                    columns=2 if count > 1 else 1,
                    box=m.Box(anchor="bottom", height=max(foot * 0.5, foot - 4.5), width=w * 0.48)
                    if count > 1
                    else m.Box(
                        anchor="top-right",
                        dx=pad,
                        dy=top,
                        width=(side - gap if side else min(60, w * 0.36)),
                        height=h - top - (foot or h * 0.25) - pad,
                    ),
                )
            )
    return m.MapDocument(
        page=page, font=document.font, layers=document.layers, frames=panels, elements=elements
    )
