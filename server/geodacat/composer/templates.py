"""New maps that look right from the first moment: layers in a sensible order, the map fitted
to them at a round scale, title, scale bar and north arrow in their places."""

import math
import sqlite3
from typing import Any
from uuid import UUID

import shapely

from geodacat.composer import frames
from geodacat.composer.model import (
    MOST_LAYERS,
    AreaLook,
    FootprintLayer,
    LineLook,
    MapDocument,
    PointLook,
    RasterLayer,
    VectorLayer,
    VectorStyle,
)
from geodacat.errors import Refused

# One colour for each vector layer, never the same twice while there are others. Checked for
# colour blindness with the palette of the interface (M14).
COLOURS = ("#2f66cf", "#c2410c", "#15803d", "#7c3aed", "#b8326f", "#0e7490")
DRAWN_DRAWINGS = ("DXF",)  # drawings whose content GDAL can draw; DWG and IFC only describe
ORDER = {"vector": 0, "cad": 0, "raster": 1}  # shapes above pictures
PAGE = {"width": 297.0, "height": 210.0, "margin": 10.0}
MAP = {"anchor": "top-left", "dx": 0.0, "dy": 12.0, "width": 277.0, "height": 160.0}
WORLD = ((0.0, 20.0), 100_000_000.0)

ROWS = """SELECT d.id, d.uid, coalesce(nullif(e.title, ''), d.name) AS name, d.kind, d.format
          FROM dataset d LEFT JOIN edit e ON e.dataset_id = d.id WHERE d.id = ?"""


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


def layers_for(rows: list[dict[str, Any]], taken: set[str], used: set[str]) -> list[Any]:
    """Layers for datasets, top first. `taken` holds ids, `used` colours already in the map."""
    made: list[Any] = []
    others: list[UUID] = []

    def new_id() -> str:
        number = 1
        while f"l{number}" in taken:
            number += 1
        taken.add(f"l{number}")
        return f"l{number}"

    for row in sorted(rows, key=lambda one: ORDER.get(one["kind"], 2)):
        kind, name = row["kind"], row["name"]
        if kind == "raster":
            made.append(RasterLayer(id=new_id(), dataset=row["uid"], name=name))
        elif kind == "vector" or (kind == "cad" and row["format"] in DRAWN_DRAWINGS):
            colour = next((c for c in COLOURS if c not in used), COLOURS[len(used) % len(COLOURS)])
            used.add(colour)
            made.append(VectorLayer(id=new_id(), dataset=row["uid"], name=name,
                                    style=vector_style(colour)))  # fmt: skip
        elif kind != "table":
            others.append(UUID(row["uid"]))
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
    west, south, east, north = shapely.total_bounds(shapely.from_wkb([row[0] for row in rows]))
    return float(west), float(south), float(east), float(north)


def starting(db: sqlite3.Connection, ids: list[int], systems: list[str]) -> tuple[str, MapDocument]:
    """A name and a first document for these datasets, which may be none."""
    rows = rows_of(db, ids)
    layers = layers_for(rows, set(), set())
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
    return name, fitted(db, document, systems)


def fitted(db: sqlite3.Connection, document: MapDocument, systems: list[str]) -> MapDocument:
    """The first map centred on all its layers, at a round scale."""
    uids = document.datasets()
    area = area_of(db, uids)
    if area is None or not document.frames:
        return document
    first = document.frames[0]
    west, south, east, north = area
    centre = ((west + east) / 2, (south + north) / 2)
    width = 111.32 * max(east - west, 1e-6) * max(0.05, math.cos(math.radians(centre[1])))
    crs = first.crs or frames.automatic(centre, width, systems)
    found, scale = frames.fit(area, crs, first.box.width, first.box.height)
    moved = first.model_copy(update={"centre": found, "scale": scale})
    return document.model_copy(update={"frames": [moved, *document.frames[1:]]})


def added(db: sqlite3.Connection, document: MapDocument, ids: list[int]) -> MapDocument:
    """The same map with layers for more datasets on top. Those it shows already are left out."""
    there = set(document.datasets())
    rows = [row for row in rows_of(db, ids) if row["uid"] not in there]
    taken = {part.id for part in (*document.layers, *document.frames, *document.elements)}
    used = {layer.style.line.colour for layer in document.layers if isinstance(layer, VectorLayer)}
    layers = [*layers_for(rows, taken, used), *document.layers]
    if len(layers) > MOST_LAYERS:
        raise Refused(f"A map can show at most {MOST_LAYERS} layers.")
    return document.model_copy(update={"layers": layers})
