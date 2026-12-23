"""What is in the catalogue, and erasing all of it. Only for the computer GeoDaCat runs on."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from geodacat.api.security import host_only
from geodacat.api.services import OpenCatalogue, Running, RunningBackups
from geodacat.backup.service import Contents, Fate, contents_of

router = APIRouter(prefix="/api/catalogue", tags=["backups"], dependencies=[Depends(host_only)])
PATIENCE = 60  # seconds for a scan to end that waits for a drive


class CatalogueContents(Contents):
    described: int  # datasets with a title, description, theme or date of the user's own
    searches: int
    maps: int
    backups: int
    backup_folders: list[str]


class Erasure(BaseModel):
    """Nothing here has a standard, so that no half-made request erases anything."""

    sure: Literal[True]
    backups: Fate


class Erased(BaseModel):
    left: list[str]  # files that were to be deleted, but are in use or cannot be reached


@router.get("", operation_id="getCatalogueContents")
def get_contents(catalogue: OpenCatalogue, backups: RunningBackups) -> CatalogueContents:
    copies = backups.listed()
    with catalogue.read() as db:

        def count(table: str) -> int:
            return int(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])

        return CatalogueContents(
            **contents_of(db).model_dump(),
            described=count("edit"),
            searches=count("saved_search"),
            maps=count("map"),
            backups=len(copies),
            backup_folders=list(dict.fromkeys(str(copy.file.parent) for copy in copies)),
        )


@router.post("/erase", operation_id="eraseCatalogue")
def erase_catalogue(wanted: Erasure, backups: RunningBackups, services: Running) -> Erased:
    """Everything GeoDaCat knows goes. Data files and the settings of this computer stay."""
    left = backups.erase(wanted.backups, lambda: services.pause(PATIENCE), services.resume)
    return Erased(left=left)
