"""Makes layers ready for a map: pixels of rasters and shapes of vectors in millimetres.

Runs only in a reader process (ADR 9). The results go into files in the folder of the readers,
because they can be large; `service.py` hands them on to the drawing.
"""

import math
import time
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial as partial_of
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from numpy.typing import NDArray
from osgeo import ogr
from pyproj import CRS, Transformer
from pyproj.enums import TransformDirection

from geodacat.composer import rasters
from geodacat.composer.frames import Frame
from geodacat.composer.model import RasterStyle
from geodacat.preview.view import View

Array = NDArray[Any]
INCH = 25.4
ROWS = 160  # of a raster, read and coloured at a time
BATCH = 5000  # shapes read at a time
MARGIN = 2.0  # millimetres around the frame, so that lines do not end at its edge
THIN = {True: 0.1, False: 0.02}  # millimetres a shape may be thinned, for drafts and exports
DRAFT_SHAPES = 100_000
DRAFT_SECONDS = 2.0
# Shapely's numbers of the kinds of shapes, after collections were taken apart.
KINDS = {"point": (0,), "line": (1, 2), "area": (3,)}


class NotDrawable(Exception):
    """The message is fit to show to the user."""


@dataclass(frozen=True)
class Order:
    """What a map wants of a layer."""

    frame: Frame
    dpi: float
    part: tuple[float, float, float, float] | None = None  # left, top, width, height in mm
    draft: bool = True

    @classmethod
    def from_task(cls, task: dict[str, Any]) -> "Order":
        frame = task["frame"]
        return cls(
            Frame(frame["crs"], tuple(frame["centre"]), frame["scale"], frame["width"],
                  frame["height"]),
            task["dpi"], tuple(task["part"]) if task.get("part") else None, task["draft"],
        )  # fmt: skip

    @property
    def box(self) -> tuple[float, float, float, float]:
        return self.part or (0.0, 0.0, self.frame.width, self.frame.height)

    def size(self) -> tuple[int, int]:
        """Columns and rows of pixels."""
        _, _, width, height = self.box
        return max(1, round(width / INCH * self.dpi)), max(1, round(height / INCH * self.dpi))


# ---------- rasters ----------


def styled(view: View, order: Order, out: str, style: RasterStyle) -> dict[str, Any]:
    """Drafts keep the bands and mask for recolouring. Exports keep only the final pixels."""
    columns, rows = order.size()
    bands = tuple(style.bands)
    if max(bands) > view.ds.RasterCount:
        raise NotDrawable("Choose bands that exist in this image.")
    left, top, width, height = order.box
    metres = order.frame.scale / 1000 * width / columns
    draft = order.draft
    pixels = None
    for first in range(0, rows, ROWS):
        count = min(ROWS, rows - first)
        bounds = order.frame.bounds_of(
            left, top + height * first / rows, width, height * count / rows
        )
        data = view.warp(bands, style.mode == "classes", order.frame.crs, bounds, columns, count, 1)
        if not (data[-1, 1:-1, 1:-1] > 0).any():
            continue
        physical = np.stack(
            [
                *(
                    view.physical(b, np.asarray(np.abs(v) if np.iscomplexobj(v) else v, np.float32))
                    for b, v in zip(bands, data[:-1], strict=True)
                ),
                data[-1] > 0,
            ]
        ).astype(np.float32)
        if pixels is None:
            shape = (len(bands) + 1, rows + 2, columns + 2) if draft else (rows, columns, 4)
            pixels = np.lib.format.open_memmap(out, "w+", np.float32 if draft else np.uint8, shape)
        if draft:
            pixels[:, first : first + count + 2] = physical
        else:
            pixels[first : first + count] = rasters.rgba(style, physical, metres)[1:-1, 1:-1]
    if pixels is not None:
        pixels.flush()
    return {"status": "read", "empty": pixels is None}


def raster(view: View, order: Order, out: str) -> dict[str, Any]:
    """Writes the colours as a NumPy file of rows, columns and four channels."""
    style = view.usual_style()
    columns, rows = order.size()
    left, top, width, height = order.box
    metres = order.frame.scale / 1000 * INCH / order.dpi
    pixels = None
    for first in range(0, rows, ROWS):
        count = min(ROWS, rows - first)
        bounds = order.frame.bounds_of(left, top + height * first / rows, width,
                                       height * count / rows)  # fmt: skip
        found = view.pixels(style, order.frame.crs, bounds, columns, count, metres)
        if found is None:
            continue
        if pixels is None:
            pixels = np.lib.format.open_memmap(out, "w+", np.uint8, (rows, columns, 4))
        pixels[first : first + count] = found
    if pixels is None:
        return {"status": "read", "empty": True}
    pixels.flush()
    del pixels
    return {"status": "read", "empty": False}


# ---------- vectors ----------


Bounds = tuple[float, float, float, float]
SPARE = 0.05  # of the width and height, around what the map shows
ALL_ROUND = -720.0  # where a window begins that shows all longitudes
PIECES = 64  # of a long edge, so that it bends as the map does


def windows(
    to_map: Transformer, wide: Bounds, data: Bounds | None = None
) -> list[tuple[Bounds | None, float]]:
    """The parts of the source's own coordinates that lie in `wide`, a rectangle of the map, each
    with what has to be taken off its longitudes. Over the antimeridian there are two parts.
    None when that cannot be said, as for maps that show more than the whole Earth."""
    everything: list[tuple[Bounds | None, float]] = [(None, 0.0)]
    west, south, east, north = wide
    x, y = np.meshgrid(np.linspace(west, east, 21), np.linspace(south, north, 21))
    if not np.isfinite(to_map.transform(x, y, direction=TransformDirection.INVERSE)).all():
        return everything
    west, south, east, north = to_map.transform_bounds(
        *wide, densify_pts=21, direction=TransformDirection.INVERSE
    )
    if not all(map(math.isfinite, (west, south, east, north))):
        return everything
    source = to_map.source_crs
    turns = bool(source and source.is_geographic and source.axis_info[0].unit_name == "degree")
    if turns and east < west:
        east += 360
    more_x, more_y = (east - west) * SPARE, (north - south) * SPARE
    if turns and east - west + 2 * more_x >= 360:
        return [((ALL_ROUND, south - more_y, -ALL_ROUND, north + more_y), 0.0)]
    first, last = (data[0], data[2]) if data else (-180.0, 180.0)
    found: list[tuple[Bounds | None, float]] = []
    for turn in (0.0, 360.0, -360.0) if turns else (0.0,):
        left, right = west - more_x + turn, east + more_x + turn
        if turn == 0 or (left < last and right > first):
            found.append(((left, south - more_y, right, north + more_y), turn))
    return found


def cut(shapes: Array, box: Bounds) -> Array:
    """Without what lies far outside the map. Places on the other side of the Earth have none in
    most systems, and a shape that holds one would be drawn inside out, or not at all."""
    west, south, east, north = shapely.bounds(shapes).T
    beyond = (west < box[0]) | (south < box[1]) | (east > box[2]) | (north > box[3])
    if beyond.any():
        shapes = shapes.copy()
        longest = max(min(box[2] - box[0], 360.0), box[3] - box[1]) / PIECES
        shapes[beyond] = shapely.segmentize(shapely.clip_by_rect(shapes[beyond], *box), longest)
    return shapes


def moved(xy: Array, to_map: Transformer, turn: float, frame: Frame, box: Bounds | None) -> Array:
    """Places in a window, in the coordinates of the map."""
    x, y = to_map.transform(xy[:, 0] - turn, xy[:, 1])
    target = to_map.target_crs
    if box is not None and box[0] != ALL_ROUND and target and target.is_geographic:
        # The map may go on beyond 180 degrees, but coordinates begin again there.
        x = x + 360 * np.round((frame.middle[0] - x) / 360)
    return np.column_stack([x, y])


def joined(shapes: Array, numbers: Array) -> tuple[Array, Array]:
    """One shape for each feature, also when it was read in two parts. Returns the shapes and
    which rows they are from."""
    _, first, which = np.unique(numbers, return_index=True, return_inverse=True)
    if len(first) == len(numbers):
        return shapes, np.arange(len(numbers))
    for row in np.flatnonzero(first[which] != np.arange(len(numbers))):
        home = first[which[row]]
        both = [*shapely.get_parts(shapes[home]), *shapely.get_parts(shapes[row])]
        shapes[home] = shapely.GeometryCollection(both)
    kept = np.sort(first)
    return shapes[kept], kept


def vector(
    layer: Any,
    crs: str | None,
    order: Order,
    out: str,
    field: str | None = None,
    label: str | None = None,
) -> dict[str, Any]:
    """Writes the shapes in the frame as arrays of millimetres from its top left corner."""
    frame = order.frame
    srs = layer.GetSpatialRef()
    source = CRS.from_wkt(srs.ExportToWkt()) if srs is not None else None
    if source is None and crs:
        source = CRS.from_user_input(crs)
    if source is None:
        raise NotDrawable(
            "GeoDaCat does not know where these shapes lie. "
            "A coordinate system is needed to reproject them."
        )
    to_map = Transformer.from_crs(source, frame.crs, always_xy=True)
    across, down = frame.unit
    west, south, east, north = frame.bounds
    wide = (west - MARGIN * across, south - MARGIN * down, east + MARGIN * across,
            north + MARGIN * down)  # fmt: skip
    tolerance = THIN[order.draft] * min(across, down)
    most = DRAFT_SHAPES if order.draft else None
    started, partial, total = time.monotonic(), False, 0
    found: list[Any] = []
    fids: list[Any] = []
    values: list[Array] = []
    labels: list[Array] = []
    fields = list(dict.fromkeys(f for f in (field, label) if f))
    parts = windows(to_map, wide, extent_of(layer))
    try:
        for (box, turn), (numbers, shapes, batch) in (
            (part, one) for part in parts for one in within(layer, part[0], fields)
        ):
            if box is not None:
                shapes = cut(shapes, box)
            shapes = shapely.transform(
                shapes, partial_of(moved, to_map=to_map, turn=turn, frame=frame, box=box)
            )
            shapes = shapely.clip_by_rect(shapes, *wide)
            thin = shapely.simplify(shapes, tolerance)
            gone = shapely.is_empty(thin) & ~shapely.is_empty(shapes)  # tiny ones stay as they are
            shapes = np.where(gone, shapes, thin)
            keep = ~shapely.is_empty(shapes) & np.isfinite(shapely.bounds(shapes)).all(axis=1)
            found.append(shapes[keep])
            fids.append(numbers[keep])
            if field:
                values.append(batch[field][keep])
            if label:
                labels.append(batch[label][keep])
            total += int(keep.sum())
            # One more than the draft may hold shows that something is left out.
            if most and (total > most or time.monotonic() - started > DRAFT_SECONDS):
                partial = True
                break
    finally:
        layer.SetSpatialFilter(None)
        layer.ResetReading()
    shapes = np.concatenate(found) if found else np.array([], dtype=object)
    numbers = np.concatenate(fids) if fids else np.array([], dtype=np.int64)
    if len(parts) > 1:
        shapes, kept = joined(shapes, numbers)
        numbers = numbers[kept]
        values, labels = ([np.concatenate(v)[kept]] if v else v for v in (values, labels))
    if most:
        shapes, numbers = shapes[:most], numbers[:most]
    # Millimetres from the top left corner, with y downwards as on paper.
    shapes = shapely.transform(shapes, lambda xy: (xy - (west, north)) / (across, -down))
    save(
        out,
        shapes,
        numbers,
        np.concatenate(values)[:most] if values else None,
        np.concatenate(labels)[:most] if labels else None,
    )
    return {"status": "read", "count": len(shapes), "partial": partial}


def extent_of(layer: Any) -> Bounds | None:
    """As far as the file says it at once."""
    try:
        found = layer.GetExtent(force=0, can_return_null=1)
    except RuntimeError:
        return None
    return (found[0], found[2], found[1], found[3]) if found else None


def within(
    layer: Any, box: Bounds | None, fields: list[str]
) -> Iterator[tuple[Array, Array, dict[str, Array]]]:
    if box is None:
        layer.SetSpatialFilter(None)
    else:
        layer.SetSpatialFilterRect(*box)
    yield from batches(layer, fields)


def save(
    out: str | Path,
    shapes: Array,
    numbers: Array,
    values: Array | None = None,
    labels: Array | None = None,
) -> None:
    data = arrays(shapes, numbers, values, labels)
    np.savez(out, **data)  # type: ignore[arg-type]  # names, not options


def text_of(value: Any) -> str:
    if value is None or value is np.ma.masked:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf8", "replace")[:1024]
    return str(value)[:1024]


def batches(layer: Any, fields: list[str]) -> Iterator[tuple[Array, Array, dict[str, Array]]]:
    """Feature ids and shapes, flat and without curves. Fast where GDAL can hand over columns."""
    definition = layer.GetLayerDefn()
    names = [definition.GetFieldDefn(i).GetName() for i in range(definition.GetFieldCount())]
    try:
        if not set(fields) <= set(names):
            raise NotDrawable("A column used by this layer is missing.")
        for field in fields:
            item = definition.GetFieldDefn(names.index(field))
            if (
                item.GetType() not in (ogr.OFTString, ogr.OFTInteger, ogr.OFTInteger64, ogr.OFTReal)
                or item.GetSubType()
            ):
                yield from one_by_one(layer, fields)
                return
        layer.SetIgnoredFields([n for n in names if n not in fields])
        stream = layer.GetArrowStreamAsNumPy(["INCLUDE_FID=YES", f"MAX_FEATURES_IN_BATCH={BATCH}"])
    except (RuntimeError, AttributeError):
        layer.SetIgnoredFields([])
        yield from one_by_one(layer, fields)
        return
    try:
        fid = layer.GetFIDColumn() or "OGC_FID"
        column = layer.GetGeometryColumn() or "wkb_geometry"
        for batch in stream:
            if column not in batch:
                return  # a table without shapes
            wkb = batch[column]
            if wkb.dtype.kind == "V":  # all of the same length
                wkb = np.array([bytes(one) for one in wkb], dtype=object)
            attrs = {
                name: np.asarray([text_of(v) for v in batch[name]], dtype=object) for name in fields
            }
            yield np.asarray(batch[fid], dtype=np.int64), from_wkb(wkb), attrs
    finally:
        del stream
        layer.SetIgnoredFields([])


def one_by_one(layer: Any, fields: list[str]) -> Iterator[tuple[Array, Array, dict[str, Array]]]:
    layer.ResetReading()
    numbers, wkb = [], []
    attrs: dict[str, list[str]] = {name: [] for name in fields}
    for feature in iter(layer.GetNextFeature, None):
        shape = feature.GetGeometryRef()
        numbers.append(feature.GetFID())
        for name in fields:
            attrs[name].append(text_of(feature.GetField(name)))
        wkb.append(bytes(shape.ExportToIsoWkb()) if shape is not None else None)
        if len(wkb) == BATCH:
            yield (
                np.asarray(numbers, dtype=np.int64),
                from_wkb(np.array(wkb, dtype=object)),
                {k: np.asarray(v, dtype=object) for k, v in attrs.items()},
            )
            numbers, wkb = [], []
            attrs = {name: [] for name in fields}
    if wkb:
        yield (
            np.asarray(numbers, dtype=np.int64),
            from_wkb(np.array(wkb, dtype=object)),
            {k: np.asarray(v, dtype=object) for k, v in attrs.items()},
        )


def from_wkb(wkb: Array) -> Array:
    try:
        shapes = shapely.from_wkb(wkb, on_invalid="ignore")
    except NotImplementedError:  # curves, which only GDAL knows
        shapes = np.array([linear(one) for one in wkb], dtype=object)
    flat: Array = shapely.force_2d(shapes)
    return flat


def linear(wkb: bytes | None) -> Any:
    if wkb is None:
        return None
    try:
        return shapely.from_wkb(wkb, on_invalid="ignore")
    except NotImplementedError:
        shape = ogr.CreateGeometryFromWkb(wkb).GetLinearGeometry()
        return shapely.from_wkb(bytes(shape.ExportToIsoWkb()), on_invalid="ignore")


def arrays(
    shapes: Array, numbers: Array, values: Array | None = None, labels: Array | None = None
) -> dict[str, Array]:
    """Points, lines and areas, each in four arrays, for example for areas:

    `area_xy`: all coordinates; `area_starts`: where each ring begins in them; `area_shapes`:
    where each shape begins in the rings; `area_fids`: the feature of each shape. Every list of
    beginnings ends with its total. Lines consist of parts, points of single places.
    """
    parts, owner = shapely.get_parts(shapes, return_index=True)
    kinds = shapely.get_type_id(parts)
    found: dict[str, Array] = {}
    for name, ids in KINDS.items():
        chosen = np.isin(kinds, ids)
        pieces, whose = parts[chosen], owner[chosen]
        if name == "area":
            pieces, of = shapely.get_rings(pieces, return_index=True)
            whose = whose[of]
        xy, index = shapely.get_coordinates(pieces, return_index=True)
        counts = np.bincount(index, minlength=len(pieces))
        firsts = np.flatnonzero(np.diff(whose, prepend=-1))
        found[f"{name}_xy"] = xy.astype(np.float32)
        found[f"{name}_starts"] = np.concatenate([[0], np.cumsum(counts)]).astype(np.int64)
        found[f"{name}_shapes"] = np.append(firsts, len(pieces)).astype(np.int64)
        for key, column in (("values", values), ("labels", labels)):
            chosen_values = column[whose[firsts]] if column is not None else []
            encoded = [v.encode("utf8") for v in chosen_values]
            found[f"{name}_{key}"] = np.frombuffer(b"".join(encoded), dtype=np.uint8)
            found[f"{name}_{key}_offsets"] = np.cumsum([0, *map(len, encoded)], dtype=np.int64)
        found[f"{name}_fids"] = numbers[whose[firsts]].astype(np.int64)
    return found
