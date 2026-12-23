"""Folders that GeoDaCat catalogues."""

import json
import re
import sys
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from geodacat import example, secrets
from geodacat.api.browse import CONNECT, FULL_PATH, check_server, local
from geodacat.api.datasets import open_in_explorer
from geodacat.api.security import AnyCaller, host_only
from geodacat.api.services import OpenCatalogue, Running, RunningCrawler
from geodacat.catalog import indexing, queries
from geodacat.catalog.database import CatalogueError
from geodacat.crawl import jobs, scan, troubles
from geodacat.crawl.readers import ReaderProcess
from geodacat.crawl.schedule import Schedule, next_due
from geodacat.databases import Address, has_files
from geodacat.errors import Refused
from geodacat.network.shares_linux import as_windows
from geodacat.online import client
from geodacat.paths import cloud_drive, extended

router = APIRouter(prefix="/api", tags=["sources"])
Activity = Literal["listing", "reading", "drawing", "paused", "idle"]


class LastScan(BaseModel):
    started_at: str
    finished_at: str | None
    outcome: str | None
    unlisted: int
    problem: str | None  # why a database or web service does not answer


class ScanRun(BaseModel):
    id: int
    started_at: str
    finished_at: str | None
    outcome: str | None
    counts: dict[str, int]  # new, changed, moved, returned, missing, held, unchanged
    unlisted: int


class Source(BaseModel):
    id: int
    uid: str
    name: str
    path: str
    is_database: bool
    service: Literal["wms", "wmts", "wfs", "features", "stac", "tiles", "arcgis"] | None
    shelf: str  # the group in which the user has put a web service
    network_path: str | None  # the same folder for other computers
    own_network_path: str | None  # where the user gave it
    online: bool
    paused: bool
    include: list[str]
    exclude: list[str]
    max_depth: int | None
    schedule: Schedule
    next_scan: str | None
    list_only: bool
    held: int  # files gone at once, waiting for the user's word
    activity: Activity
    assets: int
    datasets: int  # without those set aside
    aside: int  # plots, photos and 3D models without a position
    troubled: int  # files that need attention and were not dismissed
    unlisted: int  # folders, in the same way
    dismissed: int  # both together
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
    schedule: Schedule = Schedule()
    # Without a word from the user, files on a cloud drive are listed but not opened.
    list_only: bool | None = None


class SourceChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    paused: bool | None = None
    network_path: str | None = Field(default=None, max_length=32_000)  # empty: find it again
    schedule: Schedule | None = None
    list_only: bool | None = None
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
    dismissed: bool


class FolderProblem(BaseModel):
    source_name: str
    path: str
    problem: str
    dismissed: bool


class Dismissal(BaseModel):
    source: int
    group: troubles.Group
    one: str | None = None  # the id of a file or the path of a folder; None: the whole group
    dismissed: bool = True


class Problems(BaseModel):
    files: list[FileProblem]
    folders: list[FolderProblem]


def activity(row: queries.Row, listed: frozenset[int | None]) -> Activity:
    if row["id"] in listed:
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
    # Asked first: a scan that ends in between would otherwise be over, but with the old numbers,
    # and the interface would not ask again for a while.
    listed = crawler.being_listed()
    with catalogue.read() as db:
        rows = queries.sources(db)
    return [
        Source(**row, activity=activity(row, listed), next_scan=next_scan(row, crawler))
        for row in rows
    ]


def next_scan(row: queries.Row, crawler: RunningCrawler) -> str | None:
    run = row["last_scan"]
    last = datetime.fromisoformat(run["started_at"]) if run else None
    due = next_due(Schedule(**row["schedule"]), last, crawler.started)
    return due.isoformat(timespec="minutes") if due else None


@router.post("/sources", operation_id="addSource", status_code=201)
def add_source(
    new: NewSource, catalogue: OpenCatalogue, crawler: RunningCrawler, who: AnyCaller
) -> Source:
    path = local(new.path.strip().strip('"'))  # Windows copies paths with quotes around them
    check_server(who, path)
    if sys.platform != "win32" and path.startswith("\\\\"):
        raise HTTPException(400, f"{path} is not connected yet. {CONNECT}")
    if not Path(path).is_absolute():
        raise HTTPException(400, FULL_PATH)
    try:
        source_id = scan.add_source(catalogue, Path(path))
    except CatalogueError as error:
        raise HTTPException(400, str(error)) from error
    save_options(catalogue, source_id, new)
    list_only = new.list_only if new.list_only is not None else cloud_drive(path) is not None
    with catalogue.write() as db:
        db.execute(
            "UPDATE source SET schedule = ?, list_only = ? WHERE id = ?",
            (new.schedule.model_dump_json(), list_only, source_id),
        )
    crawler.request(source_id)
    return one(source_id, catalogue, crawler)


@router.post("/sources/example", operation_id="addExample", status_code=201,
             dependencies=[Depends(host_only)])  # fmt: skip
def add_example(catalogue: OpenCatalogue, crawler: RunningCrawler, services: Running) -> Source:
    """Makes the invented island, unless it is there, and adds it like any other folder."""
    try:
        source_id = scan.add_source(catalogue, example.make(services.settings.data_dir))
    except CatalogueError as error:
        raise HTTPException(400, str(error)) from error
    crawler.request(source_id)
    return one(source_id, catalogue, crawler)


class NewDatabase(BaseModel):
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=255)
    user: str = Field(min_length=1, max_length=255)
    password: str = Field(default="", max_length=1000)
    schedule: Schedule = Schedule()


@router.post("/sources/database", operation_id="addDatabase", status_code=201,
             dependencies=[Depends(host_only)])  # fmt: skip
def add_database(new: NewDatabase, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Source:
    """Adds a PostGIS database, after trying it. Windows keeps the password, not the catalogue.
    Adding one again gives it another password."""
    address = Address.checked(new.host, new.port, new.database, new.user)
    # Left empty for a database that is known already, the password stays as it is.
    password = new.password or secrets.load(str(address)) or ""
    reader = ReaderProcess(in_front=True)
    try:
        answer = reader.ask({"do": "tables", "path": str(address), "password": password})
    finally:
        reader.close()
    if answer["status"] != "read":
        raise Refused(answer.get("problem") or "The database does not answer.")
    secrets.save(str(address), password)
    source_id = scan.add_database(catalogue, address)
    with catalogue.write() as db:
        db.execute(
            "UPDATE source SET schedule = ? WHERE id = ?",
            (new.schedule.model_dump_json(), source_id),
        )
    crawler.request(source_id)
    return one(source_id, catalogue, crawler)


@router.patch("/sources/{source_id}", operation_id="changeSource")
def change_source(
    source_id: int, change: SourceChange, catalogue: OpenCatalogue, crawler: RunningCrawler,
    who: AnyCaller,
) -> Source:  # fmt: skip
    one(source_id, catalogue, crawler)
    address = checked_share(change.network_path or "")
    check_server(who, address or "")  # others open this path on their computers
    with catalogue.write() as db:
        if change.name is not None:
            db.execute("UPDATE source SET name = ? WHERE id = ?", (change.name, source_id))
            indexing.forget(db, source_id)
        if change.paused is not None:
            db.execute("UPDATE source SET paused = ? WHERE id = ?", (change.paused, source_id))
        if change.network_path is not None:
            db.execute("UPDATE source SET network_path = ? WHERE id = ?", (address, source_id))
        if change.schedule is not None:
            schedule = change.schedule.model_dump_json()
            db.execute("UPDATE source SET schedule = ? WHERE id = ?", (schedule, source_id))
        if change.list_only is not None:
            db.execute(
                "UPDATE source SET list_only = ? WHERE id = ?", (change.list_only, source_id)
            )
    if change.options is not None:
        save_options(catalogue, source_id, change.options)
    if change.options is not None or change.list_only is not None:
        crawler.request(source_id)  # after saving, or the scan may still see the old settings
    crawler.wake()
    return one(source_id, catalogue, crawler)


def checked_share(text: str) -> str | None:
    text = as_windows(text.strip().strip('"')).replace("/", "\\").rstrip("\\")
    if not text:
        return None
    if not re.fullmatch(r"\\\\[\w.-]+(\\[^\\:*?\"<>|]+)+", text):
        raise HTTPException(400, r"Please give a network path such as \\NAS\GIS.")
    return text


@router.post("/sources/{source_id}/reveal", operation_id="revealSource", status_code=204,
             dependencies=[Depends(host_only)])  # fmt: skip
def reveal_source(source_id: int, catalogue: OpenCatalogue, folder: int | None = None) -> None:
    """Opens a source, or a folder in it, in Windows Explorer on this computer."""
    with catalogue.read() as db:
        row = db.execute(
            """SELECT s.path, coalesce(f.path, '') FROM source s
               LEFT JOIN folder f ON f.source_id = s.id AND f.id = ? WHERE s.id = ?""",
            (folder, source_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "This folder is no longer in the catalogue.")
    if not has_files(row[0]):
        raise HTTPException(409, "There is no folder, because this is on a server.")
    path = Path(row[0]) / row[1]
    if not Path(extended(path)).is_dir():
        raise HTTPException(409, f"{path} cannot be reached at the moment.")
    open_in_explorer(path)


@router.delete("/sources/{source_id}", operation_id="removeSource", status_code=204)
def remove_source(
    source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler, later: BackgroundTasks
) -> None:
    """Forgets a folder. The data itself is not touched."""
    source = one(source_id, catalogue, crawler)
    if not has_files(source.path):
        secrets.forget(source.path)
    if source.service:
        client.of(catalogue).forget(source.path)
    with catalogue.write() as db:
        uids = db.execute(
            """SELECT d.uid FROM dataset d JOIN asset a ON a.id = d.asset_id
               WHERE a.source_id = ?""",
            (source_id,),
        ).fetchall()
        db.execute("DELETE FROM source WHERE id = ?", (source_id,))
    later.add_task(remove_pictures, crawler, [uid for (uid,) in uids])


def remove_pictures(crawler: RunningCrawler, uids: list[str]) -> None:
    """After the answer, because there may be a hundred thousand."""
    for uid in uids:
        with suppress(OSError):  # in use at this moment. The next start removes it.
            jobs.thumb_file(crawler.thumbs, uid).unlink(missing_ok=True)
            for other in jobs.other_files(crawler.thumbs, uid):
                other.unlink(missing_ok=True)


@router.post("/sources/{source_id}/scan", operation_id="scanSource", status_code=202)
def scan_source(
    source_id: int,
    catalogue: OpenCatalogue,
    crawler: RunningCrawler,
    accept_missing: bool = False,
) -> Source:
    """`accept_missing` confirms that files which are gone were really deleted."""
    one(source_id, catalogue, crawler)
    crawler.request(source_id, accept_missing)
    return one(source_id, catalogue, crawler)


@router.post("/sources/{source_id}/retry", operation_id="retryUnreadable", status_code=202)
def retry_unreadable(source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Source:
    """Reads the files again that could not be read."""
    one(source_id, catalogue, crawler)
    with catalogue.write() as db:
        jobs.retry_unreadable(db, source_id)
    crawler.wake()
    return one(source_id, catalogue, crawler)


@router.get("/sources/{source_id}/scans", operation_id="listScans")
def list_scans(source_id: int, catalogue: OpenCatalogue) -> list[ScanRun]:
    """What the last scans found, newest first."""
    with catalogue.read() as db:
        rows = db.execute(
            """SELECT id, started_at, finished_at, outcome, counts,
                      json_array_length(problems) AS unlisted
               FROM scan_run WHERE source_id = ? ORDER BY id DESC LIMIT 50""",
            (source_id,),
        ).fetchall()
    return [ScanRun(**{**dict(row), "counts": json.loads(row["counts"])}) for row in rows]


@router.delete("/sources/{source_id}/missing", operation_id="forgetMissing", status_code=204)
def forget_missing(
    source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler, later: BackgroundTasks
) -> None:
    """Removes the entries of files that are gone. There is no file left to touch."""
    with catalogue.write() as db:
        uids = db.execute(
            """SELECT d.uid FROM dataset d JOIN asset a ON a.id = d.asset_id
               WHERE a.source_id = ? AND a.state = 'missing'""",
            (source_id,),
        ).fetchall()
        db.execute("DELETE FROM asset WHERE source_id = ? AND state = 'missing'", (source_id,))
    later.add_task(remove_pictures, crawler, [uid for (uid,) in uids])


@router.get("/sources/{source_id}/folders", operation_id="listFolders")
def list_folders(
    source_id: int, catalogue: OpenCatalogue, parent: int | None = None
) -> list[Folder]:
    with catalogue.read() as db:
        return [Folder(**row) for row in queries.folders(db, source_id, parent)]


@router.get("/problems", operation_id="listProblems")
def list_problems(catalogue: OpenCatalogue, source: int | None = None) -> Problems:
    with catalogue.read() as db:
        files, folders = troubles.listed(db, source, limit=1000)
    return Problems(
        files=[FileProblem(**row) for row in files],
        folders=[FolderProblem(**row) for row in folders],
    )


@router.post("/problems/dismiss", operation_id="dismissProblems", status_code=204)
def dismiss_problems(wanted: Dismissal, catalogue: OpenCatalogue) -> None:
    """Stops warning about files or folders, until something about them changes."""
    with catalogue.write() as db:
        troubles.dismiss(db, wanted.source, wanted.group, wanted.one, wanted.dismissed)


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
