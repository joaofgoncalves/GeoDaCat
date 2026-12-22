"""Backups of the catalogue. Only for the computer GeoDaCat runs on."""

import sqlite3

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from geodacat.api.security import host_only
from geodacat.api.services import Running, RunningBackups
from geodacat.backup.service import BY_HAND, Backups, BackupSettings, Contents, Copy
from geodacat.errors import Refused

router = APIRouter(prefix="/api/backups", tags=["backups"], dependencies=[Depends(host_only)])


class Backup(BaseModel):
    name: str
    made_at: str
    reason: str
    size: int
    folder: str


class BackupState(BaseModel):
    settings: BackupSettings
    folder: str  # where they go
    next: str | None
    problem: str | None
    backups: list[Backup]


def as_backup(copy: Copy) -> Backup:
    return Backup(
        name=copy.file.name, made_at=copy.moment.isoformat(timespec="seconds"),
        reason=copy.reason, size=copy.size, folder=str(copy.file.parent),
    )  # fmt: skip


def state(backups: Backups) -> BackupState:
    due = backups.next()
    return BackupState(
        settings=backups.settings,
        folder=str(backups.folder),
        next=due.isoformat(timespec="minutes") if due else None,
        problem=backups.problem,
        backups=[as_backup(copy) for copy in backups.listed()],
    )


@router.get("", operation_id="listBackups")
def list_backups(backups: RunningBackups) -> BackupState:
    return state(backups)


@router.put("/settings", operation_id="changeBackups")
def change_backups(settings: BackupSettings, backups: RunningBackups) -> BackupState:
    backups.change(settings)
    return state(backups)


@router.post("", operation_id="makeBackup", status_code=201)
def make_backup(backups: RunningBackups) -> BackupState:
    """Makes one now. Those made by hand stay until somebody removes them."""
    try:
        backups.make(BY_HAND)
    except (OSError, sqlite3.Error) as error:
        raise Refused(f"The backup could not be made: {error}") from error
    return state(backups)


@router.get("/{name}", operation_id="lookIntoBackup")
def look_into_backup(name: str, backups: RunningBackups) -> Contents:
    """Checks a backup and says what is in it."""
    return backups.contents(name)


@router.delete("/{name}", operation_id="removeBackup")
def remove_backup(name: str, backups: RunningBackups) -> BackupState:
    backups.remove(name)
    return state(backups)


@router.post("/{name}/restore", operation_id="restoreBackup", status_code=204)
def restore_backup(name: str, backups: RunningBackups, services: Running) -> None:
    """Replaces the catalogue with this copy of it. A copy of the present one is made first."""
    backups.restore(name, services.pause, lambda: services.resume(restored=True))
