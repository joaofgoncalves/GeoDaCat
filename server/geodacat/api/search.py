"""Searching: results with filters and their counts, the map, and place names."""

from datetime import date
from typing import Annotated, Any, Literal

import numpy as np
from fastapi import APIRouter
from fastapi import Query as Parameter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from geodacat.api.datasets import Item
from geodacat.api.services import OpenCatalogue, RunningCrawler, SearchEngine
from geodacat.catalog import queries
from geodacat.organise.selection import Selection
from geodacat.search import engine, places
from geodacat.search.query import Query, Sort

router = APIRouter(prefix="/api", tags=["search"])


class SearchRequest(BaseModel):
    query: Query = Query()
    among: Selection | None = None  # only those of the results that were picked
    sort: Sort = "name"
    descending: bool = False
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=500)
    facets: bool = False


class OverviewRequest(BaseModel):
    query: Query = Query()


class FacetValue(BaseModel):
    value: str  # empty for datasets that do not say
    count: int


class Results(BaseModel):
    total: int
    hidden: int  # pictures and models that say nothing about a place
    items: list[Item]
    facets: dict[str, list[FacetValue]] | None


class MapRequest(BaseModel):
    query: Query = Query()
    # West, south, east, north. Without a view only the bounds are answered.
    view: tuple[float, float, float, float] | None = None
    width: int = Field(default=1000, ge=50, le=10_000)
    limit: int = Field(default=1500, ge=1, le=5000)


class FootprintProperties(BaseModel):
    uid: str
    kind: str


class Footprint(BaseModel):
    type: Literal["Feature"]
    geometry: dict[str, Any]
    properties: FootprintProperties


class Cell(BaseModel):
    """Datasets too small to draw at this scale."""

    lon: float
    lat: float
    count: int
    bounds: list[float]
    uid: str | None  # when it is just one


class MapAnswer(BaseModel):
    shapes: list[Footprint]
    cells: list[Cell]
    in_view: int
    bounds: list[float] | None


class Place(BaseModel):
    name: str
    country: str
    lat: float
    lon: float


@router.post("/search", operation_id="search")
def search(
    wanted: SearchRequest, catalogue: OpenCatalogue, crawler: RunningCrawler, find: SearchEngine
) -> Results:
    with catalogue.read() as db:
        result = find.search(db, wanted.query)
        order = engine.in_order(result, wanted.sort, wanted.descending)
        ids = result.snapshot.ids[order]
        if wanted.among:
            ids = ids[np.isin(ids, wanted.among.resolve(db, find))]
        page = ids[wanted.offset : wanted.offset + wanted.limit]
        rows = queries.items(db, page.tolist())
        counts = engine.count_facets(result, wanted.query) if wanted.facets else None
    crawler.look_first_at([row["id"] for row in rows if row["to_draw"]])
    facets = None
    if counts is not None:
        facets = {
            name: [FacetValue(value=value, count=number) for value, number in values]
            for name, values in counts.items()
        }
    return Results(
        total=len(ids),
        hidden=result.hidden,
        items=[Item(**row) for row in rows],
        facets=facets,
    )


class Range(BaseModel):
    query: Query = Query()
    sort: Sort = "name"
    descending: bool = False
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=1000, ge=1, le=10_000)


@router.post("/search/uids", operation_id="searchUids")
def search_uids(wanted: Range, catalogue: OpenCatalogue, find: SearchEngine) -> list[str]:
    """Only the ids of the results between two positions, to select them."""
    with catalogue.read() as db:
        result = find.search(db, wanted.query)
    order = engine.in_order(result, wanted.sort, wanted.descending)
    uids = result.snapshot.uids
    return [uids[at] for at in order[wanted.offset : wanted.offset + wanted.limit]]


class DaysRequest(BaseModel):
    query: Query = Query()
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


@router.post("/search/days", operation_id="getDays")
def get_days(wanted: DaysRequest, catalogue: OpenCatalogue, find: SearchEngine) -> list[date]:
    """The days of a month that the results are from, for the dots in a calendar."""
    with catalogue.read() as db:
        result = find.search(db, wanted.query)
    return [
        date.fromisoformat(d) for d in engine.days_with_data(result, wanted.query, wanted.month)
    ]


class Share(BaseModel):
    value: str  # empty for datasets that do not say
    count: int
    size: int  # bytes on disk


class SourceShare(BaseModel):
    id: int
    name: str
    count: int
    size: int


class Overview(BaseModel):
    """What the results are made of."""

    datasets: int
    files: int
    size: int
    groups: dict[str, list[Share]]
    sources: list[SourceShare]
    years: list[FacetValue]
    hints: list[Share]
    spare: int  # bytes that copies of the same file take


@router.post("/search/overview", operation_id="getOverview")
def get_overview(wanted: OverviewRequest, catalogue: OpenCatalogue, find: SearchEngine) -> Overview:
    with catalogue.read() as db:
        result = find.search(db, wanted.query)
        made = engine.overview(db, result)
        names = dict(db.execute("SELECT id, name FROM source").fetchall())
    when = result.snapshot.of_data
    years = engine.count_times(when, result.matches & when.known, "Y")
    return Overview(
        datasets=int(np.count_nonzero(result.matches)),
        files=made.files,
        size=made.size,
        groups={name: [Share(**vars(g)) for g in found] for name, found in made.groups.items()},
        sources=[
            SourceShare(id=int(g.value), name=names.get(int(g.value), ""), count=g.count,
                        size=g.size)
            for g in made.sources
        ],
        years=[FacetValue(value=year, count=number) for year, number in years],
        hints=[Share(**vars(g)) for g in made.hints],
        spare=made.spare,
    )  # fmt: skip


@router.post("/search/map", operation_id="searchMap", response_model=MapAnswer)
def search_map(wanted: MapRequest, catalogue: OpenCatalogue, find: SearchEngine) -> JSONResponse:
    shapes: list[dict[str, Any]] = []
    cells: list[dict[str, Any]] = []
    in_view = 0
    with catalogue.read() as db:
        result = find.search(db, wanted.query)
        if wanted.view:
            shapes, cells, in_view = engine.draw_map(
                db, result, wanted.view, wanted.width, wanted.limit
            )
    # Thousands of shapes: skip checking each one against the model again.
    return JSONResponse(
        {
            "shapes": shapes,
            "cells": cells,
            "in_view": in_view,
            "bounds": engine.bounds_of(result),
        }
    )


@router.get("/places", operation_id="findPlaces")
def find_places(text: Annotated[str, Parameter(max_length=200)]) -> list[Place]:
    return [Place(**vars(place)) for place in places.find(text)]
