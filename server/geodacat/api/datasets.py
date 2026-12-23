"""Datasets: lists, details, previews, footprints, and opening their location."""

import subprocess
import sys
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from geodacat import desktop_linux
from geodacat.api.security import host_only
from geodacat.api.services import OpenCatalogue, RunningCrawler
from geodacat.catalog import queries
from geodacat.crawl import jobs
from geodacat.databases import has_files, joined
from geodacat.network.shares import network_path
from geodacat.organise.edits import Edit
from geodacat.paths import extended
from geodacat.preview.image import LARGEST, Format, Output
from geodacat.preview.layout import Layout

router = APIRouter(prefix="/api", tags=["datasets"])
Kind = Literal["vector", "raster", "table", "pointcloud", "mesh", "cad", "project"]
WINDOWS_LIMIT = 259  # Explorer cannot select a file with a longer path


class Item(BaseModel):
    """One line of the results."""

    uid: str
    asset_uid: str
    name: str
    title: str | None  # a better name that a user gave it
    tags: list[str]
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
    position: Literal["located", "doubtful", "missing", "picture", "none"]
    own_place: bool  # a user said where it is
    theme: str | None
    # yours: a user chose it. taught: recognised by a word of a user. stated: the metadata name
    # it. The others are guesses.
    theme_certainty: Literal["yours", "taught", "stated", "likely", "unsure"] | None
    year: int | None
    dated: str | None  # a day, month, year or period, as ISO: 2005-03-14, 2005-03, 2005, 2001/2010
    acquired: str | None  # a date, or a moment in UTC
    mission: str | None
    level: str | None
    tile: str | None
    cloud: float | None  # per cent
    state: str
    size: int
    modified_at: str
    path: str
    source_id: int
    source_name: str
    online: bool
    preview: Literal["none", "waiting", "ready", "failed"]
    preview_version: str | None


class Reason(BaseModel):
    where: Literal["name", "metadata", "folder", "columns", "mission"]
    word: str


class ThemeWhy(BaseModel):
    """Why a theme was recognised."""

    theme: str
    certainty: Literal["taught", "stated", "likely", "unsure"]
    because: list[Reason]
    other: str | None  # nearly as likely


class Sibling(BaseModel):
    uid: str
    name: str
    kind: Kind


class Copy(BaseModel):
    """The same content in another place."""

    uid: str
    source_name: str
    path: str


class Document(BaseModel):
    id: int
    file: str
    standard: str
    content: dict[str, list[str]]


class Membership(BaseModel):
    """A project the dataset is in."""

    id: int
    trail: list[str]


class Use(BaseModel):
    """A GIS project that uses the dataset."""

    uid: str
    name: str
    path: str


class SceneFacts(BaseModel):
    """What is known about an image taken from above."""

    acquired: str | None = None
    mission: str | None = None
    satellite: str | None = None
    sensor: str | None = None
    level: str | None = None
    cloud: float | None = None
    tile: str | None = None
    orbit: int | None = None
    direction: str | None = None
    sun_elevation: float | None = None
    sun_azimuth: float | None = None
    mode: str | None = None
    product: str | None = None


class Details(Item):
    full_path: str
    network_path: str | None  # the same for other computers
    members: list[str]
    problem: str | None
    read_at: str | None
    crs_wkt: str | None
    bounds: list[float] | None
    facts: dict[str, Any]
    year_from: Literal["name", "metadata", "folder"] | None
    acquired_from: Literal["name", "metadata"] | None
    scene: SceneFacts | None
    hints: list[Literal["no-pyramids", "not-compressed", "empty"]]
    drawn_place: bool  # as an area on the map, not as a coordinate system
    scanned_position: str
    aside: bool  # stays out of the results until somebody asks
    scanned_theme: str | None
    theme_why: ThemeWhy | None  # of the scanned one
    scanned_dated: str | None
    own: Edit  # what users said themselves
    projects: list[Membership]
    used_in: list[Use]
    outlined: bool
    siblings: list[Sibling]
    copies: list[Copy]
    documents: list[Document]
    preview_partial: bool
    corners: list[list[float]] | None
    preview_problem: str | None


def full_path(source: str, path: str) -> str:
    return joined(source, path)


@router.get("/datasets/{uid}", operation_id="getDataset")
def get_dataset(uid: UUID, catalogue: OpenCatalogue) -> Details:
    with catalogue.read() as db:
        row = queries.dataset(db, str(uid))
    if row is None:
        raise HTTPException(404, "This dataset is no longer in the catalogue.")
    row["preview_partial"] = bool(row["preview_partial"])
    root = row["source_network_path"] or network_path(row["source_path"])
    if not has_files(row["source_path"]):
        root = row["source_path"]  # the same for everybody
    return Details(
        **row,
        full_path=full_path(row["source_path"], row["path"]),
        network_path=full_path(root, row["path"]) if root else None,
    )


# Of a point cloud; its facts say which ones it has. Empty for the usual one.
Look = Literal["", "colours", "heights", "classes", "intensity", "side", "above"]


@router.get("/datasets/{uid}/preview", operation_id="getPreview", response_class=FileResponse)
def get_preview(
    uid: UUID, crawler: RunningCrawler, large: bool = False, look: Look = ""
) -> FileResponse:
    """The preview. A large one, and the other looks of a point cloud, are drawn when somebody
    asks for them, which can take a while."""
    if large or look:
        file = crawler.other_picture(str(uid), look, large)
    else:
        file = jobs.thumb_file(crawler.thumbs, str(uid))
    if file is None or not file.is_file():
        raise HTTPException(404, "There is no preview of this dataset yet.")
    # The address carries the version, so a browser may keep the picture for good.
    headers = {"Cache-Control": "private, max-age=31536000, immutable"}
    return FileResponse(file, media_type="image/webp", headers=headers)


def name_of_crs(row: Details) -> str:
    if row.crs_name and row.crs_code:
        return f"{row.crs_name} ({row.crs_code})"
    return row.crs_name or row.crs_code or ""


@router.get("/datasets/{uid}/image", operation_id="exportImage", response_class=Response)
def export_image(
    uid: UUID,
    catalogue: OpenCatalogue,
    crawler: RunningCrawler,
    size: Annotated[int, Query(ge=50, le=LARGEST, description="pixels, longer side")] = 1600,
    format: Format = "png",
    quality: Annotated[int, Query(ge=1, le=100)] = 90,
    dpi: Annotated[int, Query(ge=30, le=1200)] = 300,
    transparent: bool = False,
    title: Annotated[str, Query(max_length=300)] = "",
    scale_bar: bool = False,
    north_arrow: bool = False,
    coordinate_system: Annotated[bool, Query(description="its name, below the map")] = False,
    draft: Annotated[bool, Query(description="at once, from the small preview")] = False,
    look: Look = "",
) -> Response:
    """A picture of the dataset as a file, in exactly the size that was asked for.

    Scale bar and north arrow are left out where nobody knows the position on Earth.
    """
    row = get_dataset(uid, catalogue)
    layout = Layout(
        title="".join(c for c in " ".join(title.split()) if c.isprintable()),
        scale_bar=scale_bar,
        north_arrow=north_arrow,
        note=name_of_crs(row) if coordinate_system else "",
    )
    output = Output(size, format, quality, dpi, transparent, exact=True, layout=layout, look=look)
    make = crawler.draft_picture if draft else crawler.export_picture
    made = make(str(uid), output)
    if made is None:
        raise HTTPException(409, "The file cannot be reached at the moment.")
    if made.image is None:
        raise HTTPException(409, f"The picture cannot be drawn. {made.problem or ''}".strip())
    ending = {"jpeg": "jpg", "tiff": "tif"}.get(format, format)
    name = quote(f"{row.name}.{ending}", safe="")
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{name}",
        "Cache-Control": "no-store",
    }
    return Response(made.image, media_type=f"image/{format}", headers=headers)


@router.get("/documents/{number}", operation_id="getDocument", response_class=PlainTextResponse)
def get_document(number: int, catalogue: OpenCatalogue) -> PlainTextResponse:
    """The original text of a metadata file. Never sent as XML or HTML a browser would run."""
    with catalogue.read() as db:
        row = db.execute("SELECT original FROM document WHERE id = ?", (number,)).fetchone()
    if row is None:
        raise HTTPException(404, "This document is no longer in the catalogue.")
    return PlainTextResponse(row[0], headers={"X-Content-Type-Options": "nosniff"})


@router.post("/assets/{uid}/reveal", operation_id="revealAsset", status_code=204,
             dependencies=[Depends(host_only)])  # fmt: skip
def reveal_asset(uid: UUID, catalogue: OpenCatalogue) -> None:
    """Shows the file selected in Explorer or the file manager of this computer."""
    with catalogue.read() as db:
        found = queries.location(db, str(uid))
    if found is None:
        raise HTTPException(404, "This file is no longer in the catalogue.")
    path = Path(full_path(*found[:2]))
    if not Path(extended(path)).exists():
        if not Path(extended(found[0])).exists():
            raise HTTPException(409, f"{found[0]} cannot be reached at the moment.")
        raise HTTPException(409, "The file is no longer there. Scan the folder again.")
    show_in_explorer(path)


def show_in_explorer(path: Path) -> None:
    if sys.platform != "win32":
        desktop_linux.select(path)
        return
    if len(str(path)) <= WINDOWS_LIMIT:
        # Explorer reads its own command line and needs exactly these quotes. The path comes
        # from a folder listing, where Windows allows no quotes in names.
        subprocess.Popen(f'explorer.exe /select,"{path}"')
        return
    open_in_explorer(path.parent)


def open_in_explorer(folder: Path) -> None:
    if sys.platform != "win32":
        desktop_linux.open_folder(folder)
        return
    while len(str(folder)) > WINDOWS_LIMIT:
        folder = folder.parent
    subprocess.Popen(explorer(folder))


def explorer(folder: Path) -> str:
    """Explorer runs a program when it is given one, and a file server can say "folder" first and
    show a program afterwards. So a folder on a share is selected, not opened."""
    is_far = str(folder).startswith("\\\\") and folder != Path(folder.anchor)
    return f'explorer.exe {"/select," if is_far else ""}"{folder}"'
