"""Choose first looks from the name, units, meaning and sampled values."""

import re
from dataclasses import dataclass
from typing import Any, Literal

from geodacat.composer.colours import PALETTES
from geodacat.preview.view import INDICES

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
    if row["kind"] == "raster":
        return 3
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
