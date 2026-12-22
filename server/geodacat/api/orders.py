"""Copies of data to take along. Only for the computer GeoDaCat runs on, because the copies use
its drive, and because looking at data is not the same as taking it away."""

from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from geodacat.api.security import host_only
from geodacat.api.services import OpenCatalogue, RunningOrders, SearchEngine
from geodacat.export.orders import Progress, Wishes
from geodacat.geometry import reference
from geodacat.organise.selection import Selection
from geodacat.search.engine import area_shape
from geodacat.search.query import Area, Query

router = APIRouter(prefix="/api/orders", tags=["orders"], dependencies=[Depends(host_only)])


class OrderRequest(BaseModel):
    what: Selection
    wishes: Wishes = Wishes()
    clip: Area | None = None


class Failure(BaseModel):
    name: str
    reason: str


class OrderState(BaseModel):
    uid: str
    state: Literal["running", "ready", "failed", "cancelled"]
    total: int
    done: int
    name: str  # of the dataset that is being written
    problem: str | None
    skipped: list[str]  # outside of the area
    failed: list[Failure]
    incomplete: list[Failure]  # copied, but not all of it
    file: str | None
    size: int | None


def state_of(progress: Progress) -> OrderState:
    file = progress.file if progress.state == "ready" else None
    return OrderState(
        uid=progress.uid, state=progress.state, total=progress.total, done=progress.done,
        name=progress.name, problem=progress.problem, skipped=progress.skipped,
        failed=[Failure(name=name, reason=reason) for name, reason in progress.failed],
        incomplete=[Failure(name=name, reason=reason) for name, reason in progress.incomplete],
        file=file.name if file else None, size=file.stat().st_size if file else None,
    )  # fmt: skip


@router.post("", operation_id="orderData", status_code=202)
def order_data(
    wanted: OrderRequest, catalogue: OpenCatalogue, find: SearchEngine, orders: RunningOrders
) -> OrderState:
    """Begins to write the copy. The answer has the number to ask for its progress."""
    if wanted.wishes.crs and reference(wanted.wishes.crs) is None:
        raise HTTPException(422, f"{wanted.wishes.crs} is no coordinate system GeoDaCat knows.")
    with catalogue.read() as db:
        ids = wanted.what.resolve(db, find)
        clip = None
        if wanted.clip is not None:
            clip, _ = area_shape(db, find.snapshot(db), Query(area=wanted.clip))
    return state_of(orders.begin(ids, wanted.wishes, clip))


@router.get("/{uid}", operation_id="getOrder")
def get_order(uid: UUID, orders: RunningOrders) -> OrderState:
    return state_of(orders.get(str(uid)))


@router.delete("/{uid}", operation_id="cancelOrder", status_code=204)
def cancel_order(uid: UUID, orders: RunningOrders) -> None:
    orders.cancel(str(uid))


@router.get("/{uid}/file", operation_id="fetchOrder", response_class=FileResponse)
def fetch_order(uid: UUID, orders: RunningOrders) -> FileResponse:
    progress = orders.get(str(uid))
    if progress.state != "ready" or progress.file is None:
        raise HTTPException(409, "The copy is not ready yet.")
    name = quote(progress.file.name, safe="")
    return FileResponse(
        progress.file,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )
