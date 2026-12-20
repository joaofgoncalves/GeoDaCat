"""What a reader returns. Plain data, so that it can travel between processes."""

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import shapely
from shapely.geometry.base import BaseGeometry

from geodacat.geometry import Place, Status, reference

MAX_ITEMS = 200
MAX_TEXT = 2000


Position = Literal["located", "doubtful", "missing", "picture", "none"]


class NotSpatial(Exception):
    """The file is readable but holds no spatial data."""


@dataclass(frozen=True)
class Dataset:
    layer: str  # '' when the asset holds one nameless dataset
    name: str
    kind: str  # raster, vector, table, pointcloud or mesh
    format: str
    placement: Status
    footprint: str | None = None  # WGS84 as hexadecimal WKB
    crs_code: str | None = None
    crs_name: str | None = None
    crs_wkt: str | None = None
    geometry_type: str | None = None
    feature_count: int | None = None
    width: int | None = None
    height: int | None = None
    band_count: int | None = None
    pixel_size: float | None = None
    facts: dict[str, Any] = field(default_factory=dict)

    @property
    def position(self) -> Position:
        """What to tell the user about its place."""
        if self.placement == "placed":
            return "located"
        if self.placement in ("doubtful", "implausible"):
            return "doubtful"
        if self.placement == "no-crs":
            return "picture" if self.facts.get("is_picture") else "missing"
        return "none"

    def shape(self) -> BaseGeometry | None:
        return shapely.from_wkb(self.footprint) if self.footprint else None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Crs:
    """The coordinate system as written in the file, and its official code if it has one."""

    wkt: str
    code: str | None

    @property
    def key(self) -> str:
        # The official definition also says in which area it is meant to be used.
        return self.code or self.wkt


def placed(place: Place, crs: Crs | None) -> dict[str, Any]:
    """The fields of a Dataset that describe where it is."""
    ref = reference(crs.key) if crs else None
    return {
        "placement": place.status,
        "footprint": shapely.to_wkb(place.shape, hex=True) if place.shape else None,
        "crs_code": crs.code if crs else None,
        "crs_name": ref.name if ref else None,
        "crs_wkt": crs.wkt if crs else None,
    }


def number(value: float | None) -> float | str | None:
    """JSON has no NaN or infinity, yet both are common as "no data" values."""
    if value is None or math.isfinite(value):
        return value
    return str(value)


def short_metadata(items: dict[str, str] | None) -> dict[str, str]:
    """Some files carry megabytes of metadata. The catalogue keeps the beginning."""
    return {
        str(k)[:MAX_TEXT]: str(v)[:MAX_TEXT] for k, v in list((items or {}).items())[:MAX_ITEMS]
    }
