"""Whether there is a newer version of GeoDaCat."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from geodacat import __version__
from geodacat.api.security import host_only
from geodacat.api.services import RunningUpdates
from geodacat.updates import Updates, UpdateState, is_newer

router = APIRouter(prefix="/api/updates", tags=["updates"])


class UpdateReport(UpdateState):
    possible: bool  # false as long as GeoDaCat has no public place to look at
    version: str
    is_newer: bool


class Looking(BaseModel):
    look: bool


def report(updates: Updates) -> UpdateReport:
    state = updates.state
    return UpdateReport(
        **state.model_dump(),
        possible=updates.possible,
        version=__version__,
        is_newer=is_newer(state.newest),
    )


@router.get("", operation_id="getUpdates")
def get_updates(updates: RunningUpdates) -> UpdateReport:
    return report(updates)


@router.put("", operation_id="setUpdates", dependencies=[Depends(host_only)])
def set_updates(wanted: Looking, updates: RunningUpdates) -> UpdateReport:
    updates.look_by_itself(wanted.look)
    return report(updates)


@router.post("/look", operation_id="lookForUpdates", dependencies=[Depends(host_only)])
def look_for_updates(updates: RunningUpdates) -> UpdateReport:
    if not updates.possible:
        raise HTTPException(409, "There is no place to look for updates yet.")
    updates.look_now()
    return report(updates)
