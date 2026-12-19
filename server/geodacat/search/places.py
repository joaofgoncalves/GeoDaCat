"""Finds towns by name, without the internet. Data: GeoNames, CC BY 4.0."""

import gzip
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from geodacat.catalog.themes import plain

FILE = Path(__file__).parent / "places.tsv.gz"
MOST = 8
NUMBER = r"([-+]?\d{1,3}(?:\.\d+)?)\s*°?\s*"
COORDINATES = re.compile(rf"^\s*{NUMBER}([NSEW]?)\s*[,;\s]\s*{NUMBER}([NSEW]?)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Place:
    name: str
    country: str  # two letters, or empty for coordinates
    lat: float
    lon: float


@lru_cache(maxsize=1)
def table() -> str:
    """One line per place, largest first, beginning with its names without accents."""
    lines = []
    with gzip.open(FILE, "rt", encoding="utf-8") as file:
        for line in file:
            name, other, rest = line.rstrip("\n").split("\t", 2)
            names = " | ".join(plain(n).lower() for n in (name, other) if n)
            lines.append(f"{names}\t{name}\t{rest}")
    return "\n".join(lines)


def find(text: str) -> list[Place]:
    if place := coordinates(text):
        return [place]
    wanted = " ".join(plain(text).lower().split())
    if len(wanted) < 2:
        return []
    found: list[Place] = []
    # Names that begin with the text first, then those with a later word that does.
    for start in (r"^(?:[^\t]* \| )?", r"^[^\t]+[ -]"):
        pattern = re.compile(f"{start}{re.escape(wanted)}[^\t]*\t([^\n]*)", re.MULTILINE)
        for match in pattern.finditer(table()):
            name, country, lat, lon = match[1].split("\t")
            place = Place(name, country, float(lat), float(lon))
            if place not in found:
                found.append(place)
            if len(found) == MOST:
                return found
    return found


def coordinates(text: str) -> Place | None:
    """`38.72, -9.14` or `38.72 N 9.14 W`; latitude first unless the letters say otherwise."""
    match = COORDINATES.match(text)
    if match is None:
        return None
    values = [float(match[1]), float(match[3])]
    letters = [match[2].upper(), match[4].upper()]
    signed = [-v if a in ("S", "W") else v for v, a in zip(values, letters, strict=True)]
    lat, lon = reversed(signed) if letters[0] in ("E", "W") else signed
    if abs(lat) > 90 or abs(lon) > 180:
        return None
    north, east = "S" if lat < 0 else "N", "W" if lon < 0 else "E"
    return Place(f"{abs(lat):g}° {north}, {abs(lon):g}° {east}", "", lat, lon)
