"""Datasets: lists, details, previews, footprints, and opening their location."""

import subprocess
import sys
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from geodacat.api.services import OpenCatalogue, RunningCrawler
from geodacat.catalog import queries
from geodacat.crawl import jobs
from geodacat.paths import extended

router = APIRouter(prefix="/api", tags=["datasets"])
Kind = Literal["vector", "raster", "table"]
WINDOWS_LIMIT = 259  # Explorer cannot select a file with a longer path


class Item(BaseModel):
    """One line of the results."""

    uid: str
    asset_uid: str
    name: str
    kind: Kind
    format: str
    layer: str
    geometry_type: str | None
    feature_count: int | None
    width: int | None
    height: int | None
    band_count: int | None
    pixel_size: float | None
    crs_code: str | None
    crs_name: str | None
    placement: Literal["placed", "doubtful", "no-crs", "implausible", "empty", "none"]
    state: str
    size: int
    modified_at: str
    path: str
    source_id: int
    source_name: str
    online: bool
    preview: Literal["none", "waiting", "ready", "failed"]
    preview_version: str | None


class Page(BaseModel):
    total: int
    kinds: dict[str, int]
    items: list[Item]


class Sibling(BaseModel):
    uid: str
    name: str
    kind: Kind


class Document(BaseModel):
    id: int
    file: str
    standard: str
    content: dict[str, list[str]]


class Details(Item):
    full_path: str
    members: list[str]
    problem: str | None
    read_at: str | None
    crs_wkt: str | None
    bounds: list[float] | None
    facts: dict[str, Any]
    siblings: list[Sibling]
    documents: list[Document]
    preview_partial: bool
    preview_problem: str | None


class FootprintProperties(BaseModel):
    uid: str
    name: str
    kind: Kind


class Footprint(BaseModel):
    type: Literal["Feature"]
    geometry: dict[str, Any]
    properties: FootprintProperties


class Footprints(BaseModel):
    type: Literal["FeatureCollection"]
    features: list[Footprint]
    total: int
    bounds: list[float] | None


def filters(
    source: int | None = None,
    folder: int | None = None,
    kind: Annotated[list[Kind] | None, Query()] = None,
    text: Annotated[str, Query(max_length=200)] = "",
) -> queries.Filters:
    return queries.Filters(source, folder, tuple(kind or ()), text)


Wanted = Annotated[queries.Filters, Depends(filters)]


def full_path(source: str, path: str) -> str:
    return str(Path(source) / path)


@router.get("/datasets", operation_id="listDatasets")
def list_datasets(
    wanted: Wanted,
    catalogue: OpenCatalogue,
    crawler: RunningCrawler,
    sort: queries.Sort = "name",
    descending: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> Page:
    with catalogue.read() as db:
        kinds = queries.count(db, wanted)
        rows = queries.datasets(db, wanted, sort, descending, offset, limit)
    crawler.look_first_at([row["id"] for row in rows if row["preview"] == "waiting"])
    total = sum(n for kind, n in kinds.items() if not wanted.kinds or kind in wanted.kinds)
    return Page(total=total, kinds=kinds, items=[Item(**row) for row in rows])


@router.get("/datasets/{uid}", operation_id="getDataset")
def get_dataset(uid: UUID, catalogue: OpenCatalogue) -> Details:
    with catalogue.read() as db:
        row = queries.dataset(db, str(uid))
    if row is None:
        raise HTTPException(404, "This dataset is no longer in the catalogue.")
    row["preview_partial"] = bool(row["preview_partial"])
    return Details(**row, full_path=full_path(row["source_path"], row["path"]))


@router.get("/datasets/{uid}/preview", operation_id="getPreview", response_class=FileResponse)
def get_preview(uid: UUID, crawler: RunningCrawler) -> FileResponse:
    file = jobs.thumb_file(crawler.thumbs, str(uid))
    if not file.is_file():
        raise HTTPException(404, "There is no preview of this dataset yet.")
    # The address carries the version, so a browser may keep the picture for good.
    headers = {"Cache-Control": "private, max-age=31536000, immutable"}
    return FileResponse(file, media_type="image/webp", headers=headers)


@router.get("/documents/{number}", operation_id="getDocument", response_class=PlainTextResponse)
def get_document(number: int, catalogue: OpenCatalogue) -> PlainTextResponse:
    """The original text of a metadata file. Never sent as XML or HTML a browser would run."""
    with catalogue.read() as db:
        row = db.execute("SELECT original FROM document WHERE id = ?", (number,)).fetchone()
    if row is None:
        raise HTTPException(404, "This document is no longer in the catalogue.")
    return PlainTextResponse(row[0], headers={"X-Content-Type-Options": "nosniff"})


@router.get("/footprints", operation_id="listFootprints", response_model=Footprints)
def list_footprints(
    wanted: Wanted,
    catalogue: OpenCatalogue,
    view: Annotated[str | None, Query(description="west,south,east,north in degrees")] = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 2000,
) -> JSONResponse:
    box = None
    if view:
        try:
            box = queries.Box(*(float(v) for v in view.split(",")))
        except (TypeError, ValueError) as error:
            raise HTTPException(400, "The view needs four numbers.") from error
    with catalogue.read() as db:
        features, total, bounds = queries.footprints(db, wanted, box, limit)
    # Thousands of shapes: skip checking each one against the model again.
    return JSONResponse(
        {"type": "FeatureCollection", "features": features, "total": total, "bounds": bounds}
    )


@router.post("/assets/{uid}/reveal", operation_id="revealAsset", status_code=204)
def reveal_asset(uid: UUID, catalogue: OpenCatalogue) -> None:
    """Shows the file selected in Windows Explorer on this computer."""
    with catalogue.read() as db:
        found = queries.location(db, str(uid))
    if found is None:
        raise HTTPException(404, "This file is no longer in the catalogue.")
    path = Path(full_path(*found))
    if not Path(extended(path)).exists():
        if not Path(extended(found[0])).exists():
            raise HTTPException(409, f"{found[0]} cannot be reached at the moment.")
        raise HTTPException(409, "The file is no longer there. Scan the folder again.")
    show_in_explorer(path)


def show_in_explorer(path: Path) -> None:
    if sys.platform != "win32":
        raise HTTPException(501, "Opening folders works on Windows only.")
    if len(str(path)) <= WINDOWS_LIMIT:
        # Explorer reads its own command line and needs exactly these quotes. The path comes
        # from a folder listing, where Windows allows no quotes in names.
        subprocess.Popen(f'explorer.exe /select,"{path}"')
        return
    folder = path.parent
    while len(str(folder)) > WINDOWS_LIMIT:
        folder = folder.parent
    subprocess.Popen(f'explorer.exe "{folder}"')
