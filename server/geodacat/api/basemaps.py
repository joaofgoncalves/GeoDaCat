"""The backgrounds of the map of the catalogue. Its window asks the services itself."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from geodacat.composer.basemaps import fetch

router = APIRouter(prefix="/api/basemaps", tags=["maps"])


class Styles(BaseModel):
    """Addresses of ready-made looks for MapLibre."""

    light: str
    dark: str


class Tiles(BaseModel):
    id: Literal["satellite", "satellite-2016", "marble", "night", "relief"]
    url: str
    size: int
    zoom: int  # the last one that is there
    credit: str
    link: str  # where the terms stand


class Basemaps(BaseModel):
    quiet: Styles
    streets: Styles
    tiles: list[Tiles]


@router.get("", operation_id="listBasemaps")
def list_basemaps() -> Basemaps:
    def styles(name: str) -> Styles:
        light, dark = fetch.STYLES[name]
        return Styles(light=light, dark=dark)

    return Basemaps(
        quiet=styles("quiet"), streets=styles("streets"),
        tiles=[
            Tiles.model_validate({"id": name, **vars(fetch.SOURCES[name])})
            for name in (*fetch.PICTURES, "relief")
        ],
    )  # fmt: skip
