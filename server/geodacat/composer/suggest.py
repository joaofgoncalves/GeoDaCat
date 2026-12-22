"""Choose first looks from the name, units, meaning and sampled values."""

import re
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from geodacat.composer.colours import PALETTES
from geodacat.composer.legends import official
from geodacat.composer.model import RasterStyle, Swatch
from geodacat.online.address import KINDS, PICTURES
from geodacat.preview.raster import is_elevation
from geodacat.preview.view import INDICES, Style, View

COLOURS = tuple(
    dict.fromkeys(
        (
            "#2f66cf",
            "#c2410c",
            "#15803d",
            "#7c3aed",
            "#b8326f",
            "#0e7490",
            *(
                colour
                for name in ("Catalogue", "Dark2", "Paired")
                for colour in PALETTES[name].colours
            ),
        )
    )
)


PICTURE_SERVICES = tuple(KINDS[kind] for kind in PICTURES)


def geometry(name: str | None) -> Literal["point", "line", "area", "mixed"]:
    value = (name or "").lower()
    if "point" in value:
        return "point"
    if "line" in value or "curve" in value:
        return "line"
    if "polygon" in value or "surface" in value:
        return "area"
    return "mixed"


def order(row: dict[str, Any]) -> int:
    if row["kind"] == "raster":  # what covers everything lies lowest
        return 4 if row.get("format") in PICTURE_SERVICES else 3
    return {"point": 0, "line": 1, "mixed": 1, "area": 2}[geometry(row.get("geometry_type"))]


@dataclass(frozen=True)
class Choice:
    ramp: str
    mode: Literal["stretched", "relief", "classes", "rgb", "usual"] = "stretched"
    limits: tuple[float, float] | None = None
    middle: float | None = None


def raster(
    name: str,
    low: float,
    high: float,
    *,
    table: bool = False,
    few: bool = False,
    elevation: bool = False,
    rgb: bool = False,
    radar: bool = False,
) -> Choice:
    if table:
        return Choice("Paired", "classes")
    if rgb:
        return Choice("values", "rgb")
    if radar:
        return Choice("grey", "usual")
    words = set(re.findall("[a-zà-ÿ]+", name.lower()))
    for index, _, ramp, limits in INDICES:
        if index in words:
            return Choice(ramp, limits=limits)
    if words & {"difference", "diff", "change", "anomaly", "delta", "variation", "diferença"} or (
        low < 0 < high and words & {"residual", "balance", "trend", "deviation", "offset"}
    ):
        limit = max(abs(low), abs(high)) or 1
        return Choice("vik", limits=(-limit, limit), middle=0)
    if words & {"slope", "declive", "inclination"}:
        return Choice("Purples", limits=(0, max(1, high)))
    if words & {"aspect", "orientation", "azimuth", "exposure"}:
        return Choice("romaO", limits=(0, 360))
    if words & {"temperature", "temp", "temperatura", "celsius", "kelvin"} or "°c" in name.lower():
        return Choice("Temperature")
    if words & {"precipitation", "rainfall", "rain", "depth", "precipitação"}:
        return Choice("Blues")
    if elevation or words & {"elevation", "dem", "dtm", "mdt", "altitude", "height"}:
        return Choice("land", "relief")
    if few:
        return Choice("Paired", "classes")
    return Choice("viridis")


def first(view: View, name: str, classes_band: int | None = None) -> RasterStyle | None:
    look = {"bands": [classes_band]} if classes_band else view.looks()[0]
    bands = tuple(look["bands"])
    if look.get("mode") == "log":
        return None
    number = bands[0]
    band = view.ds.GetRasterBand(number)
    table = band.GetColorTable()
    (layer,), seen = view.sample((number,))
    values = layer[seen]
    if not values.size:
        return None
    keys = np.unique(values)
    codes = [int(x) for x in keys] if len(keys) <= 256 and np.equal(keys % 1, 0).all() else []
    legend = official(codes)
    if table is not None and not codes:
        return None
    title = f"{name} {view.name} {band.GetDescription()} {band.GetUnitType()}"
    choice = raster(
        title,
        float(values.min()),
        float(values.max()),
        table=table is not None,
        rgb=len(bands) == 3,
        few=bool(legend) or 2 <= len(codes) <= 40,
        elevation=is_elevation(view.ds, band, name),
    )
    if classes_band:
        if not codes or (not legend and not table and len(codes) > 40):
            return None
        choice = Choice("Paired", "classes")
    if choice.mode == "classes":
        names = band.GetCategoryNames() or []
        row = PALETTES[choice.ramp].colours
        classes = []
        for i, k in enumerate(codes):
            colour, label = legend.get(k, (row[i % len(row)], str(k)))
            visible = True
            if table is not None and 0 <= k < table.GetCount():
                entry = table.GetColorEntry(k)
                colour = "#" + bytes(entry[:3]).hex()
                visible = entry[3] > 0
            if 0 <= k < len(names) and names[k]:
                label = names[k]
            classes.append(Swatch(value=k, name=label[:200], colour=colour, visible=visible))
        return RasterStyle(mode="classes", bands=[number], classes=classes, ramp=choice.ramp)
    limits = []
    for channel in view.statistics(Style(bands))["channels"]:
        low, high = channel["low"], channel["high"]
        limits.append((low, high if high > low else low + max(abs(low), 1) * 1e-6))
    return RasterStyle(
        mode="rgb"
        if choice.mode == "rgb"
        else "relief"
        if choice.mode == "relief"
        else "stretched",
        bands=list(bands),
        ranges=[choice.limits] if choice.limits else limits,
        middle=choice.middle,
        ramp=choice.ramp,
    )
