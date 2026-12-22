"""What can be asked. The API takes these models as they are."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Lon = Annotated[float, Field(ge=-540, le=540, allow_inf_nan=False)]
Lat = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Word = Annotated[str, Field(max_length=300)]
Relation = Literal["intersects", "within", "contains"]
Sort = Literal[
    "best", "name", "kind", "format", "crs", "size", "modified", "folder", "year", "acquired",
    "cloud",
]  # fmt: skip
COLUMNS = ("name", "place", "fields", "about")


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BoxArea(Frozen):
    type: Literal["box"]
    west: Lon
    south: Lat
    east: Lon
    north: Lat


class PolygonArea(Frozen):
    type: Literal["polygon"]
    points: tuple[tuple[Lon, Lat], ...] = Field(min_length=3, max_length=2000)


class CircleArea(Frozen):
    type: Literal["circle"]
    lon: Lon
    lat: Lat
    radius: float = Field(gt=0, le=5_000_000, description="metres")


class DatasetArea(Frozen):
    """The footprint of another dataset."""

    type: Literal["dataset"]
    uid: UUID


Area = Annotated[BoxArea | PolygonArea | CircleArea | DatasetArea, Field(discriminator="type")]


class Choices(Frozen):
    """Ticked filters. Several values of one filter mean "any of these"."""

    kind: frozenset[Word] = frozenset()
    theme: frozenset[Word] = frozenset()
    format: frozenset[Word] = frozenset()
    crs: frozenset[Word] = frozenset()
    geometry: frozenset[Word] = frozenset()
    resolution: frozenset[Word] = frozenset()
    position: frozenset[Word] = frozenset()
    state: frozenset[Word] = frozenset()
    tag: frozenset[Word] = frozenset()
    mission: frozenset[Word] = frozenset()
    level: frozenset[Word] = frozenset()
    tile: frozenset[Word] = frozenset()
    cloud: frozenset[Word] = frozenset()
    hint: frozenset[Word] = frozenset()
    # The dates below are those of the data, or those on which the files were changed.
    date_of: Literal["data", "file"] = "data"
    year_from: int | None = Field(default=None, ge=0, le=9999)
    year_to: int | None = Field(default=None, ge=0, le=9999)
    # Both days belong to the range. What covers a known period needs one day in common. Where only
    # the month or year is known, all of it must lie in the range.
    day_from: date | None = None
    day_to: date | None = None
    # Then too, any day in common is enough. Programs expect that which ask over STAC.
    day_touches: bool = False


class Query(Frozen):
    text: str = Field(default="", max_length=300)
    source: int | None = None
    folder: int | None = None
    project: int | None = None  # with the projects below it
    area: Area | None = None
    relation: Relation = "intersects"
    choices: Choices = Choices()
    # Plots, scans and photos that were saved as images without a position.
    pictures: bool = False


@dataclass(frozen=True)
class Term:
    text: str
    column: str | None = None
    negative: bool = False


TERM = re.compile(r'(-?)(?:(name|folder|field|about):)?(?:"([^"]+)"|(\S+))', re.IGNORECASE)
COLUMN_OF = {"name": "name", "folder": "place", "field": "fields", "about": "about"}


def terms(text: str) -> list[Term]:
    """Splits what was typed: words, "phrases", field:words and -words to leave out."""
    found = []
    for minus, column, phrase, word in TERM.findall(text.replace("“", '"').replace("”", '"')):
        where = COLUMN_OF.get(column.lower()) if column else None
        pieces = [phrase] if phrase else re.findall(r"[^\W_]+", word)
        for piece in pieces:
            cleaned = " ".join(piece.split())
            if cleaned:
                found.append(Term(cleaned, where, bool(minus)))
    return found[:20]
