"""Looking into a raster on the map: bands, tiles, statistics and single values."""

import base64
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

from geodacat.api.services import RunningCrawler

router = APIRouter(prefix="/api/datasets/{uid}", tags=["views"])
Number = Annotated[float, Query(allow_inf_nan=False)]
Ramp = Literal["values", "grey", "land", "heat", "health", "water"]
Mode = Literal["plain", "log", "classes", "relief"]


class ViewBand(BaseModel):
    number: int
    name: str | None
    meaning: str | None  # its colour, in the words of the STAC standard
    unit: str | None
    wavelength: float | None  # micrometres


class Look(BaseModel):
    """A sensible way to look at a raster. Three bands, one, or two for an index."""

    id: str
    bands: list[int]
    index: bool = False
    ramp: Ramp = "values"
    mode: Mode = "plain"
    range: tuple[float, float] | None = None  # the usual one, where there is one


class ImageView(BaseModel):
    bands: list[ViewBand]
    looks: list[Look]
    ramps: dict[str, list[tuple[float, list[int]]]]
    bounds: list[float]
    min_zoom: int
    max_zoom: int


class Channel(BaseModel):
    """Estimated from a small version of the raster."""

    low: float  # 2 of 100 values are lower
    high: float  # 2 of 100 are higher
    first: float  # the range of the histogram
    last: float
    min: float
    max: float
    mean: float
    deviation: float
    counts: list[int]


class ClassShare(BaseModel):
    value: float
    name: str | None
    colour: list[int]
    share: float


class Statistics(BaseModel):
    channels: list[Channel]
    classes: list[ClassShare]
    covered: float | None = None  # share of the area that holds data


class BandValue(BaseModel):
    raw: float | None  # as stored; None where there is no data
    value: float | None  # after scale and offset


class Values(BaseModel):
    inside: bool
    column: int | None = None
    row: int | None = None
    x: float | None = None  # in the coordinate system of the file
    y: float | None = None
    bands: list[BandValue] = []


def ask(crawler: RunningCrawler, uid: UUID, **question: Any) -> dict[str, Any]:
    answer = crawler.lookers.ask(str(uid), **question)
    if answer is None:
        raise HTTPException(409, "The file cannot be reached at the moment.")
    if answer["status"] != "read":
        raise HTTPException(409, answer.get("problem") or "The raster cannot be read.")
    return answer


def style_of(bands: str, index: bool, ramp: Ramp, mode: Mode, ranges: str = "") -> dict[str, Any]:
    """`bands` as `4,3,2` and `ranges` as `0:0.3,0:0.3,0:0.3`."""
    try:
        numbers = [int(part) for part in bands.split(",")]
        pairs = [tuple(map(float, part.split(":"))) for part in ranges.split(",") if part]
    except ValueError as error:
        raise HTTPException(422, "These are no bands or ranges.") from error
    wanted = 2 if index else len(numbers)
    if wanted != len(numbers) or wanted not in ((2,) if index else (1, 3)) or min(numbers) < 1:
        raise HTTPException(422, "Choose one band, three, or two for an index.")
    if any(len(pair) != 2 for pair in pairs):
        raise HTTPException(422, "A range needs two numbers.")
    return {"bands": numbers, "ranges": pairs, "index": index, "ramp": ramp, "mode": mode}


@router.get("/view", operation_id="getView")
def get_view(uid: UUID, crawler: RunningCrawler) -> ImageView:
    return ImageView(**ask(crawler, uid, do="view"))


@router.get("/statistics", operation_id="getStatistics")
def get_statistics(
    uid: UUID, crawler: RunningCrawler, bands: str, index: bool = False, mode: Mode = "plain"
) -> Statistics:
    style = style_of(bands, index, "values", mode)
    return Statistics(**ask(crawler, uid, do="statistics", style=style))


@router.get("/values", operation_id="getValues")
def get_values(uid: UUID, crawler: RunningCrawler, lon: Number, lat: Number) -> Values:
    return Values(**ask(crawler, uid, do="values", lon=lon, lat=lat))


@router.get("/tiles/{z}/{x}/{y}", operation_id="getTile", response_class=Response)
def get_tile(
    uid: UUID, z: int, x: int, y: int, crawler: RunningCrawler, bands: str, ranges: str = "",
    index: bool = False, ramp: Ramp = "values", mode: Mode = "plain",
) -> Response:  # fmt: skip
    if not (0 <= z <= 24 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(422, "There is no such tile.")
    style = style_of(bands, index, ramp, mode, ranges)
    channels = 0 if mode == "classes" else 1 if index else len(style["bands"])
    if len(style["ranges"]) != channels:
        raise HTTPException(422, "Each channel needs a range.")
    answer = ask(crawler, uid, do="tile", z=z, x=x, y=y, style=style)
    # The address holds everything that the picture depends on, and the version of the file.
    headers = {"Cache-Control": "private, max-age=3600"}
    if answer["image"] is None:
        return Response(status_code=204, headers=headers)
    return Response(base64.b64decode(answer["image"]), media_type="image/webp", headers=headers)
