"""Where the catalogue lies, how large it is, whether it is sound, and moving it (ADR 24)."""

import shutil
import sqlite3
from contextlib import closing, suppress
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from geodacat import place
from geodacat.api.datasets import show_in_explorer
from geodacat.api.security import host_only
from geodacat.api.services import OpenCatalogue, Running, Services
from geodacat.backup import moving
from geodacat.backup.fitness import FILE, Verdict, judge
from geodacat.databases import has_files
from geodacat.drives import drive_of
from geodacat.errors import NotThere, Refused

router = APIRouter(
    prefix="/api/catalogue/place", tags=["backups"], dependencies=[Depends(host_only)]
)
checking = Lock()
MOST_FAULTS = 20


class CatalogueMove(BaseModel):
    uid: str
    how: moving.How
    stage: moving.Stage
    total: int
    done: int
    is_over: bool
    problem: str | None


class CataloguePlace(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)
    folder: str | None  # None: the note about it cannot be read
    usual: str
    is_usual: bool
    is_away: bool
    free: int | None = None  # bytes on its drive
    drive: str = ""  # such as NTFS
    can_leave: bool = False
    problem: str | None = None  # why the catalogue is not open
    left: list[str] = []  # files of the old catalogue that could not be deleted
    move: CatalogueMove | None = None


class CataloguePart(BaseModel):
    kind: moving.Kind
    size: int
    files: int


class CatalogueCheck(BaseModel):
    faults: list[str]


class ChosenFolder(BaseModel):
    folder: Annotated[str, Field(min_length=1, max_length=32_000)]


class MoveOrder(ChosenFolder):
    """Nothing here has a standard, so that no half-made request moves anything."""

    sure: Literal[True]
    how: moving.How  # `use`: the catalogue that lies there already


@router.get("", operation_id="getCataloguePlace")
def get_place(services: Running) -> CataloguePlace:
    home, folder, progress = services.settings.data_dir, services.folder, services.progress
    answer = CataloguePlace(
        folder=str(folder) if folder else None,
        usual=str(home),
        is_usual=folder is not None and place.same(folder, home),
        is_away=services.is_away,
        problem=services.problem,
        left=services.left,
    )
    if progress:
        answer.move = CatalogueMove.model_validate(progress, from_attributes=True)
    if folder and services.catalogue:
        with suppress(OSError):
            answer.free = shutil.disk_usage(folder).free
            drive = drive_of(folder)
            answer.drive, answer.can_leave = drive.kind, drive.can_leave
    return answer


@router.get("/size", operation_id="getCatalogueSize")
def get_size(catalogue: OpenCatalogue) -> list[CataloguePart]:
    """Looks at every file, which takes a moment when there are many previews."""
    return [
        CataloguePart(kind=kind, size=moving.size_of(files), files=len(files))
        for kind, files in moving.parts_of(catalogue.path.parent).items()
    ]


@router.post("/check", operation_id="checkCatalogue")
def check_catalogue(catalogue: OpenCatalogue) -> CatalogueCheck:
    """Reads the whole database. Others can go on working meanwhile."""
    if not checking.acquire(blocking=False):
        raise Refused("The catalogue is being checked already.")
    try:
        with closing(catalogue.connect(read_only=True)) as db:
            found = [row[0] for row in db.execute(f"PRAGMA integrity_check({MOST_FAULTS})")]
            faults = [] if found == ["ok"] else found
            for table, *_ in db.execute("PRAGMA foreign_key_check"):
                if len(faults) >= MOST_FAULTS:
                    break
                faults.append(f"An entry in “{table}” belongs to something that is not there.")
    except sqlite3.DatabaseError as error:
        faults = [str(error)]
    finally:
        checking.release()
    return CatalogueCheck(faults=faults)


@router.post("/show", operation_id="showCatalogue", status_code=204)
def show_catalogue(services: Running) -> None:
    """Selects the file in Explorer or in the file manager."""
    if services.folder is None or not (services.folder / FILE).is_file():
        raise NotThere(services.problem or "The catalogue cannot be reached.")
    show_in_explorer(services.folder / FILE)


@router.post("/judge", operation_id="judgeFolder")
def judge_folder(wanted: ChosenFolder, services: Running) -> Verdict:
    """Whether the catalogue could lie in this folder, and what speaks against it. A `POST`,
    because it looks at a path of the caller's choice."""
    path = Path(wanted.folder.strip().strip('"'))
    if not path.is_absolute():
        raise Refused("Please give the full path of a folder.")
    home, current = services.settings.data_dir, services.folder
    sources: list[str] = []
    needed = 0
    if services.catalogue and current:
        with services.catalogue.read() as db:
            sources = [row[0] for row in db.execute("SELECT path FROM source") if has_files(row[0])]
        needed = sum(map(moving.size_of, moving.parts_of(current).values()))
    try:
        return judge(path, home, current or home, sources, needed)
    except OSError as error:
        raise Refused(f"This folder cannot be used: {error}") from error


@router.post("/move", operation_id="moveCatalogue", status_code=202)
def move_catalogue(wanted: MoveOrder, services: Running, request: Request) -> None:
    """Ask for the place to see how far it is."""
    verdict = judge_folder(wanted, services)  # the drive may be another one by now
    if verdict.refusal:
        raise Refused(verdict.refusal)
    folder, app = Path(verdict.folder), request.app
    if wanted.how == "use":
        if verdict.there is None:
            raise NotThere("There is no catalogue in this folder.")
        services.begin("use", lambda progress: services.use(app, folder, progress))
        return
    if verdict.there is not None:
        raise Refused("There is another catalogue in this folder.")
    if services.catalogue is None:
        raise Refused(services.problem or "The catalogue is not open yet.")
    services.begin("move", lambda progress: services.move(app, folder, progress))


@router.post("/cancel", operation_id="cancelMove", status_code=204)
def cancel_move(services: Running) -> None:
    if services.progress:
        services.progress.cancelled.set()


@router.post("/try-again", operation_id="tryCatalogueAgain", status_code=204)
def try_again(services: Running, request: Request) -> None:
    """When its drive has been connected again. GeoDaCat notices by itself a little later."""
    services.try_again(request.app)
    refuse_problem(services)


@router.post("/usual", operation_id="beginInUsualFolder", status_code=204)
def begin_in_usual_folder(services: Running, request: Request) -> None:
    """When the drive with the catalogue is lost. Only while it is away."""
    services.begin_at_home(request.app)
    refuse_problem(services)


def refuse_problem(services: Services) -> None:
    if services.problem:
        raise Refused(services.problem)
