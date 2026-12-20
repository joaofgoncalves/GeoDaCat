"""Searching: results with filters and their counts, the map, and place names."""

from typing import Annotated, Any, Literal

import numpy as np
from fastapi import APIRouter
from fastapi import Query as Parameter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from geodacat.api.datasets import Item
from geodacat.api.services import OpenCatalogue, RunningCrawler, SearchEngine
from geodacat.catalog import queries
from geodacat.search import engine, places
from geodacat.search.query import Query, Sort

router = APIRouter(prefix="/api", tags=["search"])


class SearchRequest(BaseModel):
    query: Query = Query()
    sort: Sort = "name"
    descending: bool = False
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=500)
    facets: bool = False


class FacetValue(BaseModel):
    value: str  # empty for datasets that do not say
    count: int


class Results(BaseModel):
    total: int
    hidden_pictures: int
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
        page = result.snapshot.ids[order[wanted.offset : wanted.offset + wanted.limit]]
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
        total=int(np.count_nonzero(result.matches)),
        hidden_pictures=result.hidden_pictures,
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
