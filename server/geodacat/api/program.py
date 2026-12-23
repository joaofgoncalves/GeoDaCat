"""How the program itself runs on this computer."""

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from geodacat import autostart, secrets
from geodacat.api.security import host_only
from geodacat.crawl.protection import can_protect

router = APIRouter(prefix="/api/program", tags=["program"], dependencies=[Depends(host_only)])


class Program(BaseModel):
    can_quit: bool  # in the interface, because not every desktop shows the icon
    starts_at_sign_in: bool | None  # None: not to be changed here
    keeper: Literal["windows", "keyring", "file"]  # who keeps passwords
    # Whether the system itself forbids the readers to write. Our own care remains without it.
    protected: bool


class ProgramChange(BaseModel):
    starts_at_sign_in: bool


@router.get("", operation_id="getProgram")
def get_program() -> Program:
    return Program.model_validate(
        {
            "can_quit": autostart.launcher() is not None,
            "starts_at_sign_in": autostart.is_on(),
            "keeper": secrets.keeper(),
            "protected": can_protect(),
        }
    )


@router.patch("", operation_id="changeProgram")
def change_program(change: ProgramChange) -> Program:
    autostart.switch(change.starts_at_sign_in)
    return get_program()


@router.post("/quit", operation_id="quit", status_code=202)
def quit_program() -> None:
    """Tells the launcher, which ends us in good order."""
    if autostart.launcher() is None:
        raise HTTPException(409, "GeoDaCat was not started by its own program.")
    print(json.dumps({"event": "quit"}), flush=True)
