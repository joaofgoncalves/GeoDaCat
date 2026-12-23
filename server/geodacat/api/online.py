"""Web services: finding, adding and changing them, and their layers on the map (ADR 19)."""

import json
import sqlite3
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from geodacat.api.security import host_only
from geodacat.api.services import OpenCatalogue, RunningCrawler
from geodacat.api.sources import Source, one, remove_pictures
from geodacat.catalog import indexing
from geodacat.crawl import scan
from geodacat.crawl.schedule import Schedule
from geodacat.errors import NotThere, Refused
from geodacat.online import client, directory, layers
from geodacat.online.address import KINDS, PICTURES, Access, Address, cleaned, is_service
from geodacat.online.client import Unanswered
from geodacat.online.plans import Look, NotPossible, Record
from geodacat.organise.work import WORKED_WITH

router = APIRouter(prefix="/api/online", tags=["online"])
Kind = Literal["wms", "wmts", "wfs", "features", "stac", "tiles", "arcgis"]
MOST_LAYERS = 20_000


class ServiceLayer(BaseModel):
    name: str
    title: str
    folder: str
    abstract: str
    credit: str
    bounds: list[float] | None  # west, south, east, north
    is_group: bool  # holds others; not every service can draw all of them at once


class FoundService(BaseModel):
    """What answers at an address."""

    kind: Kind
    address: str  # to hand back when it is added
    known: int | None  # the source that it is already
    title: str
    abstract: str
    provider: str
    terms: str
    layers: list[ServiceLayer]


class Where(BaseModel):
    address: str = Field(min_length=1, max_length=8000)
    user: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=1000)


class Question(Where):
    kind: Kind | None = None  # known for services of the directory


class NewService(Where):
    """The address that was found, and the one that was pasted, which may hold a key."""

    pasted: str = Field(default="", max_length=8000)
    kind: Kind
    name: str = Field(default="", max_length=200)
    shelf: str = Field(default="", max_length=100)
    options: layers.Options = layers.Options()
    schedule: Schedule = Schedule(every="week")


class ServiceChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    shelf: str | None = Field(default=None, max_length=100)
    layers: list[str] | None = Field(default=None, max_length=MOST_LAYERS)
    all_layers: bool | None = None  # those of tomorrow too
    credit: str | None = Field(default=None, max_length=500)
    from_zoom: int | None = Field(default=None, ge=0, le=24)
    to_zoom: int | None = Field(default=None, ge=0, le=24)
    # Empty together: no password any more. Left out: as it was.
    user: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, max_length=1000)


class ShelvedLayer(BaseModel):
    """A layer that is in the catalogue."""

    uid: str
    name: str  # as the service calls it
    title: str
    folder: str
    kind: str
    state: Literal["ready", "waiting", "failed", "gone"]
    problem: str | None


class Service(BaseModel):
    source: Source
    title: str
    abstract: str
    provider: str
    terms: str
    options: layers.Options
    user: str
    has_password: bool
    has_keys: bool


class PlaceLine(BaseModel):
    name: str
    value: str


class PlaceFacts(BaseModel):
    can_ask: bool
    lines: list[PlaceLine]


class ListedWay(BaseModel):
    kind: Kind
    address: str
    known: int | None  # the source that it is already


class ListedService(BaseModel):
    """A service of the directory (ADR 21)."""

    theme: directory.Theme
    topic: str  # a heading of its own, or empty
    name: str
    original: str
    about: str
    area: str
    ways: list[ListedWay]  # the best one first
    terms: str
    terms_url: str
    use: directory.Use
    credit: str  # of map tiles, which cannot say it themselves
    start: bool
    slow: bool
    zoom_in: bool
    from_zoom: int  # of map tiles too
    to_zoom: int
    silent: bool
    checked: str


class ListedInstitution(BaseModel):
    """Those with the same name belong together, a section each."""

    id: str
    region: str
    name: str
    long: str
    about: str
    section: str
    services: list[ListedService]


def checked(question: Where) -> tuple[str, Access]:
    url, access = cleaned(question.address)
    if question.user or question.password:
        access = Access(question.user, question.password, access.keys, home=url)
    return url, access


def shown(service: Record) -> list[ServiceLayer]:
    return [
        ServiceLayer(
            name=one["name"], title=one["title"], folder=one["folder"],
            abstract=one["abstract"][:400], bounds=one["bbox"],
            credit=(one.get("credit") or {}).get("text") or "", is_group=bool(one.get("group")),
        )
        for one in service["layers"]
    ]  # fmt: skip


def known_services(catalogue: OpenCatalogue) -> dict[str, int]:
    with catalogue.read() as db:
        rows = db.execute("SELECT id, path FROM source").fetchall()
    return {row["path"].lower(): row["id"] for row in rows if is_service(row["path"])}


@router.get("/directory", operation_id="listDirectory")
def list_directory(catalogue: OpenCatalogue) -> list[ListedInstitution]:
    """Services of institutions, to choose from. No service is asked for this."""
    known = known_services(catalogue)

    def ways(one: directory.Listed) -> list[ListedWay]:
        return [
            ListedWay.model_validate(
                {
                    "kind": kind, "address": at,
                    "known": known.get(f"{kind}:{cleaned(at)[0]}".lower()),
                }
            )
            for kind, at in one.ways.items()
        ]  # fmt: skip

    return [
        ListedInstitution(
            id=shelf.file, region=shelf.region, name=shelf.name, long=shelf.long,
            about=shelf.about, section=shelf.section,
            services=[
                ListedService(**{**vars(one), "ways": ways(one)}) for one in shelf.services
            ],
        )
        for shelf in directory.shelves()
    ]  # fmt: skip


@router.post("/find", operation_id="findServices", dependencies=[Depends(host_only)])
def find_services(
    question: Question, catalogue: OpenCatalogue, crawler: RunningCrawler
) -> list[FoundService]:
    """What answers at an address. Nothing is added yet."""
    url, access = checked(question)
    online = client.of(catalogue)
    if not access:  # perhaps it is known already, and with it its password
        access = next((a for kind in KINDS if (a := client.access_to(f"{kind}:{url}"))), access)
    try:
        found = online.find(
            question.address, url, access, crawler.lookers.ask_next, question.kind or ""
        )
    except Unanswered as error:
        raise Refused(str(error)) from error
    known = known_services(catalogue)
    services = []
    for service in found:
        if not service["layers"]:
            continue
        address = f"{service['kind']}:{given(service, url)}"
        online.recall(address, access, service)
        services.append(
            FoundService(
                kind=service["kind"], address=given(service, url), known=known.get(address.lower()),
                title=service["title"], abstract=service["abstract"][:2000],
                provider=service["provider"], terms=service["terms"], layers=shown(service),
            )
        )  # fmt: skip
    if not services:
        raise Refused("The service answers, but it offers no layers.")
    return services


def given(service: Record, url: str) -> str:
    """The user's address, unless the service was found at another one."""
    is_elsewhere = service["kind"] == "tiles" or service.get("found_elsewhere")
    return str(service["address"]) if is_elsewhere else url


@router.post("/services", operation_id="addService", status_code=201,
             dependencies=[Depends(host_only)])  # fmt: skip
def add_service(new: NewService, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Source:
    """Adds a web service, after trying it. Windows keeps passwords and keys, not the catalogue."""
    url, access = checked(new)
    if new.pasted and not access.keys:
        first, given_there = cleaned(new.pasted)
        if urlsplit(first).netloc == urlsplit(url).netloc:  # never to another server
            access = Access(
                access.user or given_there.user,
                access.password or given_there.password,
                given_there.keys,
                home=url,
            )
    address = Address(new.kind, url)
    root = str(address)
    if not access:
        access = client.access_to(root)
    online = client.of(catalogue)
    try:
        if new.kind == "tiles":
            service = client.with_options(client.tiles_at(url), new.options)
            online.reach(service, access)
        else:
            service = online.just_said(root, access) or online.ask_service(
                new.kind, url, access, crawler.lookers.ask_next
            )
    except Unanswered as error:
        raise Refused(str(error)) from error
    client.keep_access(root, access)
    online.remember(root, service)
    options = new.options.model_copy(
        update={key: service[key][:4000] for key in ("provider", "terms", "abstract")}
        | {"title": new.options.title if new.kind == "tiles" else service["title"][:500]}
    )
    source_id = scan.add_service(
        catalogue, address, new.name.strip() or service["title"][:200], options, new.shelf.strip()
    )
    with catalogue.write() as db:
        db.execute(
            "UPDATE source SET schedule = ? WHERE id = ?",
            (new.schedule.model_dump_json(), source_id),
        )
        gone = leave_out(db, source_id, options)
    remove_pictures(crawler, gone)
    crawler.request(source_id)
    return one(source_id, catalogue, crawler)


def leave_out(db: sqlite3.Connection, source_id: int, options: layers.Options) -> list[str]:
    """Layers that the user has unticked leave the catalogue at once, on the user's word."""
    if options.layers is None:
        return []
    question = """a.source_id = ? AND a.path NOT IN (SELECT value FROM json_each(?))"""
    values = (source_id, json.dumps(options.layers))
    uids = db.execute(
        f"SELECT d.uid FROM dataset d JOIN asset a ON a.id = d.asset_id WHERE {question}", values
    ).fetchall()
    db.execute(f"DELETE FROM asset AS a WHERE {question}", values)
    return [uid for (uid,) in uids]


def root_of(source_id: int, catalogue: OpenCatalogue) -> str:
    with catalogue.read() as db:
        row = db.execute("SELECT path FROM source WHERE id = ?", (source_id,)).fetchone()
    if row is None or not is_service(row["path"]):
        raise NotThere("This web service is no longer in the catalogue.")
    return str(row["path"])


@router.get("/services/{source_id}", operation_id="getService")
def get_service(source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Service:
    root = root_of(source_id, catalogue)
    with catalogue.read() as db:
        options = layers.options_of(db, root)
    access = client.access_to(root)
    return Service(
        source=one(source_id, catalogue, crawler), title=options.title, abstract=options.abstract,
        provider=options.provider, terms=options.terms, options=options, user=access.user,
        has_password=bool(access.password), has_keys=bool(access.keys),
    )  # fmt: skip


@router.get("/services/{source_id}/offer", operation_id="listOfferedLayers",
            dependencies=[Depends(host_only)])  # fmt: skip
def list_offered(
    source_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler
) -> list[ServiceLayer]:
    """Everything the service has, ticked or not."""
    root = root_of(source_id, catalogue)
    try:
        return shown(client.of(catalogue).service(root, crawler.lookers.ask_next))
    except Unanswered as error:
        raise Refused(str(error)) from error


@router.get("/services/{source_id}/layers", operation_id="listServiceLayers")
def list_layers(
    source_id: int, catalogue: OpenCatalogue,
    limit: Annotated[int, Query(ge=1, le=MOST_LAYERS)] = 500,
) -> list[ShelvedLayer]:  # fmt: skip
    """The layers of a service that are in the catalogue, in the order of their groups."""
    with catalogue.read() as db:
        rows = db.execute(
            """SELECT coalesce(d.uid, a.uid) AS uid, a.path AS name, a.state, a.problem,
                      coalesce(e.title, d.name, a.name) AS title, f.path AS folder,
                      coalesce(d.kind, 'raster') AS kind
               FROM asset a JOIN folder f ON f.id = a.folder_id
               LEFT JOIN dataset d ON d.asset_id = a.id AND d.present = 1
               LEFT JOIN edit e ON e.dataset_id = d.id
               WHERE a.source_id = ?
               ORDER BY f.path COLLATE NOCASE, title COLLATE NOCASE LIMIT ?""",
            (source_id, limit),
        ).fetchall()
    states = {"current": "ready", "waiting": "waiting", "missing": "gone"}
    return [
        ShelvedLayer(**{**dict(row), "state": states.get(row["state"], "failed")}) for row in rows
    ]


@router.get("/services/{source_id}/touched", operation_id="countTouchedLayers")
def count_touched(source_id: int, catalogue: OpenCatalogue) -> list[str]:
    """Names of layers that carry tags, a title or the like. The window asks before they go."""
    with catalogue.read() as db:
        rows = db.execute(
            f"""SELECT DISTINCT a.path FROM dataset d JOIN asset a ON a.id = d.asset_id
                WHERE a.source_id = ? AND {WORKED_WITH}""",
            (source_id,),
        ).fetchall()
    return [path for (path,) in rows]


@router.patch("/services/{source_id}", operation_id="changeService",
              dependencies=[Depends(host_only)])  # fmt: skip
def change_service(
    source_id: int, change: ServiceChange, catalogue: OpenCatalogue, crawler: RunningCrawler
) -> Source:
    root = root_of(source_id, catalogue)
    if change.user is not None or change.password is not None:
        old = client.access_to(root)
        user = old.user if change.user is None else change.user
        password = old.password if change.password is None else change.password
        client.keep_access(root, Access(user, password, old.keys))
        client.of(catalogue).client.forget(Address.parse(root).url)
    gone: list[str] = []
    with catalogue.write() as db:
        options = layers.options_of(db, root)
        new = options.model_copy(
            update={
                key: value
                for key in ("credit", "from_zoom", "to_zoom", "layers")
                if (value := getattr(change, key)) is not None
            }
        )
        if change.all_layers:
            new.layers = None
        if change.name is not None:
            db.execute("UPDATE source SET name = ? WHERE id = ?", (change.name, source_id))
            indexing.forget(db, source_id)
        if change.shelf is not None:
            shelf = change.shelf.strip()
            db.execute("UPDATE source SET shelf = ? WHERE id = ?", (shelf, source_id))
        if new != options:
            db.execute(
                "UPDATE source SET service = ? WHERE id = ?", (new.model_dump_json(), source_id)
            )
            gone = leave_out(db, source_id, new)
    remove_pictures(crawler, gone)
    if new != options or change.password is not None or change.user is not None:
        crawler.request(source_id)
    return one(source_id, catalogue, crawler)


# ---------- layers on the map ----------


Style = Annotated[str, Query(max_length=300)]
Time = Annotated[str, Query(max_length=100, pattern=r"^[\w:.+/-]*$")]


def path_of(uid: UUID, catalogue: OpenCatalogue, pictures: bool = True) -> str:
    with catalogue.read() as db:
        row = db.execute(
            """SELECT s.path AS root, a.path FROM dataset d JOIN asset a ON a.id = d.asset_id
               JOIN source s ON s.id = a.source_id WHERE d.uid = ?""",
            (str(uid),),
        ).fetchone()
    if row is None or not is_service(row["root"]):
        raise NotThere("This layer is no longer in the catalogue.")
    if pictures and Address.parse(row["root"]).kind not in PICTURES:
        raise Refused("This service hands over shapes, not pictures.")
    return f"{row['root']}#{row['path']}"


def answered(work: Any) -> Any:
    try:
        return work()
    except Unanswered as error:
        raise HTTPException(502, str(error)) from error
    except NotPossible as error:
        raise HTTPException(404, str(error)) from error


@router.get("/layers/{uid}/tiles/{z}/{x}/{y}", operation_id="getServiceTile",
            response_class=Response)  # fmt: skip
def get_tile(
    uid: UUID, z: int, x: int, y: int, catalogue: OpenCatalogue, crawler: RunningCrawler,
    style: Style = "", time: Time = "", size: Literal[256, 512] = 256,
) -> Response:  # fmt: skip
    """A square of the layer on the map of the catalogue. 204 where the layer has nothing."""
    if not (0 <= z <= 24 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "There is no such tile.")
    path = path_of(uid, catalogue)
    made = answered(
        lambda: client.of(catalogue).tile(
            path, z, x, y, size, Look(style, time), crawler.lookers.ask_next
        )
    )
    headers = {"Cache-Control": "private, max-age=600"}
    if made is None:
        return Response(status_code=204, headers=headers)
    return Response(made[0], media_type=made[1], headers=headers)


@router.get("/layers/{uid}/legend", operation_id="getServiceLegend", response_class=Response)
def get_legend(
    uid: UUID, catalogue: OpenCatalogue, crawler: RunningCrawler, style: Style = ""
) -> Response:
    path = path_of(uid, catalogue)
    made = answered(
        lambda: client.of(catalogue).legend(path, Look(style), crawler.lookers.ask_next)
    )
    if made is None:
        raise HTTPException(404, "The service has no legend for this layer.")
    headers = {"Cache-Control": "private, max-age=86400"}
    return Response(made[0], media_type=made[1], headers=headers)


@router.get("/layers/{uid}/place", operation_id="askServiceAboutPlace")
def ask_about_place(
    uid: UUID, catalogue: OpenCatalogue, crawler: RunningCrawler,
    longitude: Annotated[float, Query(ge=-180, le=180, allow_inf_nan=False)],
    latitude: Annotated[float, Query(ge=-85, le=85, allow_inf_nan=False)],
    zoom: Annotated[int, Query(ge=0, le=24)],
    style: Style = "", time: Time = "",
) -> PlaceFacts:  # fmt: skip
    """What the service knows about a place that somebody clicked."""
    path = path_of(uid, catalogue)
    lines = answered(
        lambda: client.of(catalogue).about_place(
            path, longitude, latitude, zoom, Look(style, time), crawler.lookers.ask_next
        )
    )
    found = [PlaceLine(name=name, value=value) for name, value in lines or []]
    return PlaceFacts(can_ask=lines is not None, lines=found)
