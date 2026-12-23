"""When the catalogue is damaged: which backups there are, and beginning again with one."""

from threading import Lock

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from geodacat.api.backups import Backup, as_backup
from geodacat.api.security import host_only
from geodacat.api.services import Running
from geodacat.backup import rescue
from geodacat.errors import Refused

router = APIRouter(prefix="/api/rescue", tags=["backups"], dependencies=[Depends(host_only)])
working = Lock()


class Rescue(BaseModel):
    is_damaged: bool
    backups: list[Backup]


class NewBeginning(BaseModel):
    backup: str | None = None  # its name; without one, the catalogue is empty


@router.get("", operation_id="getRescue")
def get_rescue(services: Running) -> Rescue:
    if not services.is_damaged or services.folder is None:
        return Rescue(is_damaged=False, backups=[])
    found = rescue.backups(services.folder)
    return Rescue(is_damaged=True, backups=[as_backup(copy) for copy in found])


@router.post("", operation_id="beginAgain", status_code=204)
def begin_again(wanted: NewBeginning, services: Running, request: Request) -> None:
    """The damaged file is kept. Only possible while the catalogue cannot be opened."""
    with working:
        if not services.is_damaged or services.folder is None:
            raise Refused("The catalogue is not damaged.")
        rescue.begin_again(services.folder, wanted.backup)
        services.start(request.app, restored=wanted.backup is not None, may_begin=True)
    if services.problem:
        raise Refused(services.problem)
