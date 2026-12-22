"""Reads the attribute table of a layer, page by page. Runs only in a worker process."""

import math
import time
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from osgeo import ogr, osr

from geodacat.catalog.themes import plain
from geodacat.extract.clean import readable

MAX_TEXT = 1000  # characters of one cell
MAX_COLUMNS = 500
PATIENCE = 25.0  # seconds for looking through a whole table
MOST_DISTINCT = 50_000
TOP = 12
MOST_POINTS = 5000  # of one shape on the map
MOST_LOOKED_AT = 60_000  # features for one view of the map
MOST_DRAWN = 4000
EXACT = 2**53  # larger whole numbers lose digits in a browser

TEXT, NUMBER, TIME, OTHER = "text", "number", "time", "other"
TYPES = {
    ogr.OFTString: TEXT, ogr.OFTInteger: NUMBER, ogr.OFTInteger64: NUMBER, ogr.OFTReal: NUMBER,
    ogr.OFTDate: TIME, ogr.OFTDateTime: TIME, ogr.OFTTime: TIME,
}  # fmt: skip

Cell = str | int | float | bool | None


class NoTable(Exception):
    """The question does not fit the file. The message is fit to show to the user."""


@dataclass(frozen=True)
class Order:
    """Which rows to show and in which order. `column` is a position, or None for the file's own."""

    column: int | None = None
    descending: bool = False
    text: str = ""

    @property
    def is_natural(self) -> bool:
        return self.column is None and not self.text.strip()


@dataclass
class Found:
    fids: list[int]
    partial: bool  # the table is so large that only its beginning was looked through


@dataclass
class Table:
    """An open layer. Kept for the next page, because opening and sorting can take long."""

    dataset: Any
    layer: Any
    orders: dict[Order, Found] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.definition = self.layer.GetLayerDefn()
        count = min(self.definition.GetFieldCount(), MAX_COLUMNS)
        self.fields = [self.definition.GetFieldDefn(i) for i in range(count)]
        self.kinds = [TYPES.get(f.GetType(), OTHER) for f in self.fields]
        self.random = bool(self.layer.TestCapability(ogr.OLCRandomRead))

    def columns(self) -> list[dict[str, Any]]:
        return [
            {
                "name": f.GetName(),
                "alias": f.GetAlternativeName() or None,
                "kind": kind,
                "type": f.GetFieldTypeName(f.GetType()).lower(),
            }
            for f, kind in zip(self.fields, self.kinds, strict=True)
        ]

    def page(self, order: Order, offset: int, limit: int) -> dict[str, Any]:
        if order.is_natural:
            total = self.layer.GetFeatureCount()
            rows = list(self._from(offset, limit))
            partial = False
        else:
            found = self._find(order)
            total, partial = len(found.fids), found.partial
            rows = self._fetch(found.fids[offset : offset + limit])
        return {
            "columns": self.columns(),
            "total": total,
            "partial": partial,
            "has_shapes": self.layer.GetGeomType() != ogr.wkbNone,
            "rows": [
                {"fid": feature.GetFID(), "cells": [self.cell(feature, i) for i in self._all()]}
                for feature in rows
            ],
        }

    def _all(self) -> range:
        return range(len(self.fields))

    def cell(self, feature: Any, index: int) -> Cell:
        if not feature.IsFieldSetAndNotNull(index):
            return None
        kind = self.fields[index].GetType()
        if kind == ogr.OFTReal:
            number = feature.GetFieldAsDouble(index)
            return number if math.isfinite(number) else str(number)
        if kind in (ogr.OFTInteger, ogr.OFTInteger64):
            if self.fields[index].GetSubType() == ogr.OFSTBoolean:
                return bool(feature.GetFieldAsInteger(index))
            whole = int(feature.GetFieldAsInteger64(index))
            return whole if abs(whole) < EXACT else str(whole)
        if kind == ogr.OFTBinary:
            return f"({len(feature.GetFieldAsBinary(index)):,} bytes)"
        text = readable(feature.GetFieldAsString(index))
        return text if len(text) <= MAX_TEXT else f"{text[:MAX_TEXT]}…"

    # ---------- walking through the layer ----------

    def _from(self, offset: int, limit: int) -> Iterator[Any]:
        self.layer.ResetReading()
        if offset and not self._skip_to(offset):
            return
        for _ in range(limit):
            feature = self.layer.GetNextFeature()
            if feature is None:
                return
            yield feature

    def _skip_to(self, offset: int) -> bool:
        if offset >= self.layer.GetFeatureCount():
            return False
        return bool(self.layer.SetNextByIndex(offset) == ogr.OGRERR_NONE)

    def _fetch(self, fids: list[int]) -> list[Any]:
        if self.random:
            found = {fid: self._feature(fid) for fid in fids}
        else:
            wanted, found = set(fids), {}
            self.layer.ResetReading()
            for feature in iter(self.layer.GetNextFeature, None):
                if feature.GetFID() in wanted:
                    found[feature.GetFID()] = feature
                    if len(found) == len(wanted):
                        break
        return [found[fid] for fid in fids if found.get(fid) is not None]

    def _feature(self, fid: int) -> Any | None:
        try:
            return self.layer.GetFeature(fid)
        except RuntimeError:
            return None

    def _scan(self, columns: list[int]) -> Iterator[Any]:
        """All features with only some columns, which is much faster for wide tables."""
        keep = {self.fields[i].GetName() for i in columns}
        names = [self.definition.GetFieldDefn(i).GetName() for i in
                 range(self.definition.GetFieldCount())]  # fmt: skip
        if self.layer.TestCapability(ogr.OLCIgnoreFields):
            self.layer.SetIgnoredFields([n for n in names if n not in keep] + ["OGR_GEOMETRY"])
        try:
            self.layer.ResetReading()
            yield from iter(self.layer.GetNextFeature, None)
        finally:
            if self.layer.TestCapability(ogr.OLCIgnoreFields):
                self.layer.SetIgnoredFields([])
            self.layer.ResetReading()

    def _find(self, order: Order) -> Found:
        if order in self.orders:
            return self.orders[order]
        column = order.column
        if column is not None and not 0 <= column < len(self.fields):
            raise NoTable("This column is no longer in the table.")
        words = plain(order.text).casefold().split()
        needed = list(self._all()) if words else [column] if column is not None else []
        started = time.monotonic()
        partial = False
        keyed: list[tuple[Any, int]] = []
        for number, feature in enumerate(self._scan(needed)):
            if number % 2000 == 0 and time.monotonic() - started > PATIENCE:
                partial = True
                break
            if words and not self._matches(feature, words):
                continue
            value = self.cell(feature, column) if column is not None else None
            keyed.append((value, feature.GetFID()))
        if column is not None:
            present = [entry for entry in keyed if entry[0] is not None]
            present.sort(key=lambda entry: sort_key(entry[0]), reverse=order.descending)
            # Rows without a value come last in both directions.
            keyed = present + [entry for entry in keyed if entry[0] is None]
        if len(self.orders) >= 4:
            self.orders.pop(next(iter(self.orders)))
        self.orders[order] = Found([fid for _, fid in keyed], partial)
        return self.orders[order]

    def _matches(self, feature: Any, words: list[str]) -> bool:
        text = " ".join(
            feature.GetFieldAsString(i) for i in self._all() if feature.IsFieldSetAndNotNull(i)
        )
        folded = text.casefold() if text.isascii() else plain(text).casefold()
        return all(word in folded for word in words)

    # ---------- one column, one shape ----------

    def values(self, column: int) -> Iterator[Any]:
        """Whole column for classifying a map once, including features outside the frame."""
        for feature in self._scan([column]):
            yield feature.GetField(column)

    def summary(self, column: int) -> dict[str, Any]:
        if not 0 <= column < len(self.fields):
            raise NoTable("This column is no longer in the table.")
        started = time.monotonic()
        counts: Counter[Cell] = Counter()
        empty = number = summed = 0
        total: float | None = None
        low: Any = None
        high: Any = None
        partial = many = False
        for number, feature in enumerate(self._scan([column]), 1):
            if number % 2000 == 0 and time.monotonic() - started > PATIENCE:
                partial = True
                break
            value = self.cell(feature, column)
            if value is None or value == "":
                empty += 1
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                total = value if total is None else total + value
                summed += 1
                low = value if low is None or value < low else low
                high = value if high is None or value > high else high
            elif self.kinds[column] == TIME and isinstance(value, str):
                low = value if low is None or value < low else low
                high = value if high is None or value > high else high
            if not many:
                counts[value] += 1
                many = len(counts) > MOST_DISTINCT
        return {
            "rows": number,
            "empty": empty,
            "distinct": None if many else len(counts),
            "low": low,
            "high": high,
            "mean": total / summed if total is not None else None,
            "top": [] if many else [{"value": v, "count": n} for v, n in counts.most_common(TOP)],
            "partial": partial,
        }

    def shape(self, fid: int, crs: str | None = None) -> str | None:
        """One feature as GeoJSON in degrees, light enough to send to a browser.

        `crs` is what the catalogue knows, for files that do not say it themselves.
        """
        (feature,) = self._fetch([fid]) or [None]
        if feature is None:
            raise NoTable("This row is no longer in the table.")
        shape = feature.GetGeometryRef()
        to_globe = self.transformation(crs)
        if shape is None or shape.IsEmpty() or to_globe is None:
            return None
        shape = flat(shape)
        if count_points(shape) > MOST_POINTS:
            west, east, south, north = shape.GetEnvelope()
            shape = shape.SimplifyPreserveTopology(max(east - west, north - south) / 2000)
        shape.Transform(to_globe)
        text: str = shape.ExportToJson(["COORDINATE_PRECISION=7"])
        return text

    def transformation(self, crs: str | None, back: bool = False) -> Any | None:
        """From the layer to longitude and latitude, or back."""
        srs = self.layer.GetSpatialRef()
        if srs is None and crs:
            srs = osr.SpatialReference()
            srs.SetFromUserInput(crs)
        if srs is None:
            return None
        srs, wgs84 = srs.Clone(), osr.SpatialReference()
        wgs84.ImportFromEPSG(4326)
        for system in (srs, wgs84):
            system.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        ends = (wgs84, srs) if back else (srs, wgs84)
        return osr.CoordinateTransformation(*ends)

    def row(self, fid: int) -> dict[str, Any]:
        (feature,) = self._fetch([fid]) or [None]
        if feature is None:
            raise NoTable("This row is no longer in the table.")
        return {"columns": self.columns(), "cells": [self.cell(feature, i) for i in self._all()]}

    def features(
        self, view: tuple[float, float, float, float], pixel: float, column: int | None,
        crs: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """The shapes in a part of the world, as light as the map can show them.

        `view` and `pixel` are in degrees. Where there are too many, the largest are drawn, and of
        points an even selection.
        """
        if column is not None and not 0 <= column < len(self.fields):
            raise NoTable("This column is no longer in the table.")
        to_globe, back = self.transformation(crs), self.transformation(crs, back=True)
        if to_globe is None or back is None:
            raise NoTable("GeoDaCat does not know where these shapes lie.")
        west, south, east, north = view
        box = back.TransformBounds(west, south, east, north, 21)
        here = back.TransformBounds(
            (west + east) / 2, (south + north) / 2,
            (west + east) / 2 + pixel, (south + north) / 2 + pixel, 2,
        )  # fmt: skip
        step = max(abs(here[2] - here[0]), 1e-12)  # a pixel in the units of the layer
        started = time.monotonic()
        partial = False
        seen: list[tuple[float, int, Any, Cell]] = []
        self.layer.SetSpatialFilterRect(*box)
        try:
            self.layer.ResetReading()
            for number, feature in enumerate(iter(self.layer.GetNextFeature, None)):
                if number >= MOST_LOOKED_AT or time.monotonic() - started > PATIENCE / 3:
                    partial = True
                    break
                shape = feature.GetGeometryRef()
                if shape is None or shape.IsEmpty():
                    continue
                x0, x1, y0, y1 = shape.GetEnvelope()
                value = self.cell(feature, column) if column is not None else None
                shape = flat(shape)
                if max(x1 - x0, y1 - y0) > 2 * step:
                    shape = shape.SimplifyPreserveTopology(step / 2)
                seen.append((max(x1 - x0, y1 - y0), feature.GetFID(), shape, value))
        finally:
            self.layer.SetSpatialFilter(None)
            self.layer.ResetReading()
        total = len(seen)
        if total > MOST_DRAWN:
            if all(size == 0 for size, *_ in seen):
                every = total / MOST_DRAWN
                seen = [seen[int(i * every)] for i in range(MOST_DRAWN)]
            else:
                seen = sorted(seen, key=lambda one: -one[0])[:MOST_DRAWN]
        found = []
        for _, fid, shape, value in seen:
            try:
                shape.Transform(to_globe)
            except RuntimeError:
                continue  # outside of what the projection can show
            found.append({"fid": fid, "value": value, "shape": shape.ExportToJson(
                ["COORDINATE_PRECISION=6"])})  # fmt: skip
        return {"features": found, "in_view": total, "partial": partial}


def flat(shape: Any) -> Any:
    """Without heights and curves, which neither the map nor the browser knows."""
    shape = shape.GetLinearGeometry() if shape.HasCurveGeometry() else shape.Clone()
    shape.FlattenTo2D()
    return shape


def count_points(shape: Any) -> int:
    parts = shape.GetGeometryCount()
    if parts == 0:
        return int(shape.GetPointCount())
    return sum(count_points(shape.GetGeometryRef(i)) for i in range(parts))


def sort_key(value: Any) -> tuple[int, Any]:
    """Numbers before texts, for columns that hold both."""
    if isinstance(value, (int, float)):
        return 0, value
    return 1, plain(str(value)).casefold()
