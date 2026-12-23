"""Use from other computers: who is asking, the switch, and paths that work elsewhere."""

import sys
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from geodacat.api.security import AnyCaller, host_only
from geodacat.api.services import OpenCatalogue, RunningNetwork
from geodacat.catalog import queries
from geodacat.databases import joined
from geodacat.network import firewall, firewall_linux
from geodacat.network.addresses import computer_name
from geodacat.network.service import Network
from geodacat.network.shares import network_path

router = APIRouter(prefix="/api", tags=["network"])
CLIENT = "GeoDaCat-Client-setup.exe"


class Access(BaseModel):
    """What the interface may offer to the person in front of it."""

    is_host: bool  # on the computer GeoDaCat runs on
    may_change: bool
    computer: str
    system: Literal["windows", "linux"]  # of the computer GeoDaCat runs on
    shared: bool  # other computers can connect
    has_client: bool  # the setup program for other computers can be downloaded here


class Firewall(BaseModel):
    """One that may keep others out, and what an administrator can type to let them in."""

    name: str
    command: str


class NetworkState(BaseModel):
    on: bool
    changes_from_host_only: bool
    running: bool
    problem: str | None
    addresses: list[str]  # for the browser of another computer, the best one first
    let_in: bool  # by Windows Firewall
    firewall: Firewall | None = None  # on Linux, where only an administrator knows its rules


class NetworkChange(BaseModel):
    on: bool | None = None
    changes_from_host_only: bool | None = None


class Surroundings(BaseModel):
    public_networks: list[str]


class Location(BaseModel):
    path: str


def client_file(request: Request) -> Path:
    web: Path = request.app.state.services.settings.web_dir
    return web.parent / "client" / CLIENT


@router.get("/access", operation_id="getAccess")
def get_access(request: Request, who: AnyCaller) -> Access:
    network: Network | None = request.app.state.services.network
    return Access(
        is_host=who.is_host, may_change=who.may_change, computer=computer_name(),
        system="windows" if sys.platform == "win32" else "linux",
        shared=network is not None and network.listener.is_running,
        has_client=client_file(request).is_file(),
    )  # fmt: skip


@router.get("/client", operation_id="getClient", response_class=FileResponse)
def get_client(request: Request) -> FileResponse:
    """The small program that opens folders from links on other computers."""
    file = client_file(request)
    if not file.is_file():
        raise HTTPException(404, "This copy of GeoDaCat does not contain the client.")
    return FileResponse(file, filename=CLIENT, media_type="application/octet-stream")


def describe(network: Network) -> NetworkState:
    names = [computer_name(), *network.listener.addresses] if network.listener.addresses else []
    return NetworkState(
        on=network.settings.on,
        changes_from_host_only=network.settings.changes_from_host_only,
        running=network.listener.is_running,
        problem=network.problem,
        addresses=[f"http://{name}:{network.port}" for name in names],
        let_in=firewall.lets_others_in(network.port),
        firewall=firewall_of(network),
    )


def firewall_of(network: Network) -> Firewall | None:
    if sys.platform == "win32" or not network.settings.on:
        return None
    first = next(iter(network.listener.addresses), None)
    found = firewall_linux.hint(network.port, first)
    return Firewall(name=found.name, command=found.command) if found else None


@router.get("/network", operation_id="getNetwork", dependencies=[Depends(host_only)])
def get_network(network: RunningNetwork) -> NetworkState:
    return describe(network)


@router.patch("/network", operation_id="changeNetwork", dependencies=[Depends(host_only)])
def change_network(change: NetworkChange, network: RunningNetwork) -> NetworkState:
    """Switching on may have Windows ask for an administrator, and waits for the answer."""
    if change.changes_from_host_only is not None:  # first, so that nobody gets in too early
        network.limit_changes(change.changes_from_host_only)
    if change.on is not None:
        try:
            network.switch(change.on)
        except firewall.NotAllowed as error:
            raise HTTPException(409, f"{error} Network access stays off.") from error
    return describe(network)


@router.get("/network/surroundings", operation_id="getSurroundings",
            dependencies=[Depends(host_only)])  # fmt: skip
def get_surroundings() -> Surroundings:
    """Takes a second or two, because Windows has to be asked."""
    return Surroundings(public_networks=firewall.public_networks())


@router.get("/locations/{uid}", operation_id="getLocation")
def get_location(uid: UUID, catalogue: OpenCatalogue) -> Location:
    """Where a file or a source is for another computer. The client asks this."""
    with catalogue.read() as db:
        found = queries.location(db, str(uid))
    if found is None:
        raise HTTPException(404, "This file is no longer in the catalogue.")
    source, path, own = found
    root = own or network_path(source)
    if root is None:
        raise HTTPException(409, f"Other computers have no access to {source}. It is not shared.")
    return Location(path=joined(root, path) if path else root)
