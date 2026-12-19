"""Folders that GeoDaCat catalogues."""

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from geodacat.api.services import OpenCatalogue, RunningCrawler
from geodacat.catalog import indexing, queries
from geodacat.catalog.database import CatalogueError
from geodacat.crawl import jobs, scan

router = APIRouter(prefix="/api", tags=["sources"])
Activity = Literal["listing", "reading", "drawing", "paused", "idle"]


class LastScan(BaseModel):
    started_at: str
    finished_at: str | None
    outcome: str | None
    unlisted: int


class Source(BaseModel):
    id: int
    name: str
    path: str
    online: bool
    paused: bool
    include: list[str]
    exclude: list[str]
    max_depth: int | None
    activity: Activity
    assets: int
    datasets: int  # without pictures
    pictures: int  # plots, scans and photos without a position
    unreadable: int
    missing: int
    cloud_only: int
    to_read: int
    to_draw: int
    last_scan: LastScan | None


class SourceOptions(BaseModel):
    include: list[str] = Field(default=[], max_length=100)
    exclude: list[str] = Field(default=[], max_length=100)
    max_depth: int | None = Field(default=None, ge=0, le=100)


class NewSource(SourceOptions):
    path: str = Field(min_length=1, max_length=32_000)


class SourceChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    paused: bool | None = None
    options: SourceOptions | None = None


class Folder(BaseModel):
    id: int
    name: str
    path: str
    has_children: bool
    datasets: int


class FileProblem(BaseModel):
    asset_uid: str
    source_name: str
    path: str
    format: str
    state: Literal["unreadable", "missing", "cloud-only"]
    problem: str | None


class FolderProblem(BaseModel):
    source_name: str
    path: str
    problem: str


class Problems(BaseModel):
    files: list[FileProblem]
    folders: list[FolderProblem]


def activity(row: queries.Row, crawler: RunningCrawler) -> Activity:
    if crawler.is_listing(row["id"]):
        return "listing"
    if not row["online"]:
        return "idle"
    if row["to_read"] or row["to_draw"]:
        if row["paused"]:
            return "paused"
        return "reading" if row["to_read"] else "drawing"
    return "idle"


@router.get("/sources", operation_id="listSources")
def list_sources(catalogue: OpenCatalogue, crawler: RunningCrawler) -> list[Source]:
    with catalogue.read() as db:
        rows = queries.sources(db)
    return [Source(**row, activity=activity(row, crawler)) for row in rows]


@router.post("/sources", operation_id="addSource", status_code=201)
def add_source(new: NewSource, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Source:
    path = new.path.strip().strip('"')  # Windows copies paths with quotes around them
    if not Path(path).is_absolute():
        raise HTTPException(400, r"Please give the full path, for example D:\GIS or \\NAS\GIS.")
    try:
        source_id = scan.add_source(catalogue, Path(path))
    except CatalogueError as error:
        raise HTTPException(400, str(error)) from error
    save_options(catalogue, source_id, new)
    crawler.request(source_id)
    return one(source_id, catalogue, crawler)


@router.patch("/sources/{source_id}", operation_id="changeSource")
def change_source(
    source_id: int, change: SourceChange, catalogue: OpenCatalogue, crawler: RunningCrawler
) -> Source:
    one(source_id, catalogue, crawler)
    with catalogue.write() as db:
        if change.name is not None:
            db.execute("UPDATE source SET name = ? WHERE id = ?", (change.name, source_id))
            indexing.forget(db, source_id)
        if change.paused is not None:
            db.execute("UPDATE source SET paused = ? WHERE id = ?", (change.paused, source_id))
    if change.options is not None:
        save_options(catalogue, source_id, change.options)
        crawler.request(source_id)
    crawler.wake()
    return one(source_id, catalogue, crawler)


@router.delete("/sources/{source_id}", operation_id="removeSource", status_code=204)
def remove_source(source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler) -> None:
    """Forgets a folder. The data itself is not touched."""
    one(source_id, catalogue, crawler)
    with catalogue.write() as db:
        uids = db.execute(
            """SELECT d.uid FROM dataset d JOIN asset a ON a.id = d.asset_id
               WHERE a.source_id = ?""",
            (source_id,),
        ).fetchall()
        db.execute("DELETE FROM source WHERE id = ?", (source_id,))
    for (uid,) in uids:
        jobs.thumb_file(crawler.thumbs, uid).unlink(missing_ok=True)
        jobs.large_file(crawler.thumbs, uid).unlink(missing_ok=True)


@router.post("/sources/{source_id}/scan", operation_id="scanSource", status_code=202)
def scan_source(source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Source:
    one(source_id, catalogue, crawler)
    crawler.request(source_id)
    return one(source_id, catalogue, crawler)


@router.get("/sources/{source_id}/folders", operation_id="listFolders")
def list_folders(
    source_id: int, catalogue: OpenCatalogue, parent: int | None = None
) -> list[Folder]:
    with catalogue.read() as db:
        return [Folder(**row) for row in queries.folders(db, source_id, parent)]


@router.get("/problems", operation_id="listProblems")
def list_problems(catalogue: OpenCatalogue, source: int | None = None) -> Problems:
    with catalogue.read() as db:
        files, folders = queries.problems(db, source, limit=1000)
    return Problems(
        files=[FileProblem(**row) for row in files],
        folders=[FolderProblem(**row) for row in folders],
    )


def save_options(catalogue: OpenCatalogue, source_id: int, options: SourceOptions) -> None:
    def clean(patterns: list[str]) -> str:
        kept = [p.strip().replace("\\", "/") for p in patterns if p.strip()]
        return json.dumps(kept, ensure_ascii=False)

    with catalogue.write() as db:
        db.execute(
            "UPDATE source SET include = ?, exclude = ?, max_depth = ? WHERE id = ?",
            (clean(options.include), clean(options.exclude), options.max_depth, source_id),
        )


def one(source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Source:
    for source in list_sources(catalogue, crawler):
        if source.id == source_id:
            return source
    raise HTTPException(404, "This folder is no longer in the catalogue.")
