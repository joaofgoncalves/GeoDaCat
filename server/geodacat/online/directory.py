"""The services that the window "Add a web service" offers (ADR 21).

They stand in the files of the folder `directory`. Nothing here asks the internet:
`scripts/check_services.py` does, before a release.
"""

import tomllib
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, get_args

from geodacat.online.address import KINDS

HOME = Path(__file__).with_name("directory")
Theme = Literal[
    "imagery", "landcover", "nature", "boundaries", "maps", "heights", "geology", "water", "sea",
    "weather", "hazards", "environment", "planning", "cadastre", "energy", "people", "scenes",
]  # fmt: skip
Use = Literal["free", "limited", "unstated"]  # limited: not for everybody or everything


@dataclass(frozen=True)
class Listed:
    """A dataset, or a set of them. It may be offered in several ways: pictures come first."""

    theme: Theme
    name: str
    ways: dict[str, str]  # kind of service, address
    original: str = ""  # as the institution calls it
    about: str = ""
    topic: str = ""  # a heading of its own, where the theme says too little
    area: str = ""
    terms: str = ""
    terms_url: str = ""
    use: Use = "unstated"
    start: bool = False  # good to begin with
    slow: bool = False
    zoom_in: bool = False  # empty from far away
    credit: str = ""  # of map tiles, which cannot say it themselves
    from_zoom: int = 0
    to_zoom: int = 19
    silent: bool = False  # did not answer when it was checked
    checked: str = ""


@dataclass(frozen=True)
class Shelf:
    """An institution, or one part of a large one."""

    file: str
    region: str
    name: str
    long: str
    about: str
    section: str = ""
    services: list[Listed] = field(default_factory=list)


FOR_ALL = ("area", "terms", "terms_url", "use", "checked")  # hold for a file, or one entry


def shelf_of(file: Path, region: str) -> Shelf:
    found: dict[str, Any] = tomllib.loads(file.read_text(encoding="utf-8"))
    common = {key: found[key] for key in FOR_ALL if key in found}
    services = []
    for one in found["service"]:
        ways = {kind: one.pop(kind) for kind in KINDS if kind in one}
        services.append(Listed(ways=ways, **{**common, **one}))
    head = {key: found.get(key, "") for key in ("name", "long", "about", "section")}
    return Shelf(file=file.stem, region=region, services=services, **head)


@lru_cache(maxsize=1)
def shelves() -> tuple[Shelf, ...]:
    """In the order of the window."""
    order = tomllib.loads((HOME / "order.toml").read_text(encoding="utf-8"))
    return tuple(
        shelf_of(HOME / f"{name}.toml", region["name"])
        for region in order["region"]
        for name in region["files"]
    )


def faults() -> list[str]:
    """What is wrong in the files, for the test and for whoever adds a service."""
    found = []
    in_order = [shelf.file for shelf in shelves()]
    on_disk = {file.stem for file in HOME.glob("*.toml")} - {"order"}
    if missing := on_disk ^ set(in_order):
        found.append(f"order.toml and the folder differ: {', '.join(sorted(missing))}")
    addresses: dict[tuple[str, str], str] = {}
    for shelf in shelves():
        names = set()
        for one in shelf.services:
            where = f"{shelf.file}: {one.name}"
            if one.name in names:
                found.append(f"{where} stands there twice")
            names.add(one.name)
            if one.theme not in get_args(Theme) or one.use not in get_args(Use):
                found.append(f"{where} has an unknown theme or use")
            if not (one.ways and one.name and one.area and one.terms):
                found.append(f"{where} lacks a way, a name, an area or its terms")
            if any(not at.startswith(("https://", "http://")) for at in one.ways.values()):
                found.append(f"{where} has an address that is not on the web")
            if "tiles" in one.ways and not one.credit:
                found.append(f"{where} has no credit line, which map tiles need")
            try:
                date.fromisoformat(one.checked)
            except ValueError:
                found.append(f"{where} has no date of its last check")
            for way in one.ways.items():
                if way in addresses:
                    found.append(f"{where} has the address of {addresses[way]}")
                addresses[way] = where
    return found
