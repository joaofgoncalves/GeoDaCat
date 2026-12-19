"""The attribute table of a layer, read from the file when somebody looks at it."""

import json
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from geodacat.api.services import RunningCrawler

router = APIRouter(prefix="/api/datasets/{uid}", tags=["table"])
Cell = str | int | float | bool | None


class Column(BaseModel):
    name: str
    alias: str | None
    kind: Literal["text", "number", "time", "other"]
    type: str


class Row(BaseModel):
    fid: int
    cells: list[Cell]


class Rows(BaseModel):
    columns: list[Column]
    rows: list[Row]
    total: int
    partial: bool  # so large that only the beginning was searched or sorted
    has_shapes: bool


class Value(BaseModel):
    value: Cell
    count: int


class ColumnSummary(BaseModel):
    rows: int
    empty: int
    distinct: int | None  # None when there are very many
    low: Cell
    high: Cell
    mean: float | None
    top: list[Value]
    partial: bool


class RowShape(BaseModel):
    shape: dict[str, Any] | None


def ask(crawler: RunningCrawler, uid: UUID, **question: Any) -> dict[str, Any]:
    answer = crawler.ask_table(str(uid), **question)
    if answer is None:
        raise HTTPException(409, "The file cannot be reached at the moment.")
    if answer["status"] != "read":
        raise HTTPException(409, f"The table cannot be read. {answer.get('problem') or ''}".strip())
    return answer


@router.get("/rows", operation_id="listRows")
def list_rows(
    uid: UUID,
    crawler: RunningCrawler,
    sort: Annotated[int | None, Query(ge=0, description="position of the column")] = None,
    descending: bool = False,
    text: Annotated[str, Query(max_length=200)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> Rows:
    question = {"sort": sort, "descending": descending, "text": text.strip()}
    return Rows(**ask(crawler, uid, do="rows", offset=offset, count=limit, **question))


@router.get("/columns/{column}", operation_id="summariseColumn")
def summarise_column(uid: UUID, column: int, crawler: RunningCrawler) -> ColumnSummary:
    return ColumnSummary(**ask(crawler, uid, do="column", column=column))


@router.get("/rows/{fid}/shape", operation_id="getRowShape")
def get_row_shape(uid: UUID, fid: int, crawler: RunningCrawler) -> RowShape:
    """The shape of one row in degrees, to show it on the map."""
    shape = ask(crawler, uid, do="shape", fid=fid)["shape"]
    return RowShape(shape=json.loads(shape) if shape else None)
