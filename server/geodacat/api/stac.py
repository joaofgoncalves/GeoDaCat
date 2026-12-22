"""The catalogue for other programs: a read-only STAC API, as satellite archives have one.

QGIS opens it under Layer → Add Layer → Add Layer from STAC Catalog, Python with pystac-client.
https://github.com/radiantearth/stac-api-spec, version 1.0: core, collections and item search.
"""

import math
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

import shapely
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from geodacat import __version__
from geodacat.api.security import AnyCaller, Caller
from geodacat.api.services import OpenCatalogue, SearchEngine
from geodacat.catalog.database import Catalogue
from geodacat.export.records import listed
from geodacat.export.stac import VERSION, Json, address, item, link
from geodacat.search import engine
from geodacat.search.engine import Engine
from geodacat.search.query import BoxArea, Choices, PolygonArea
from geodacat.search.query import Query as Search
from geodacat.search.snapshot import FAR

router = APIRouter(prefix="/stac", include_in_schema=False)
CONFORMS = [
    "https://api.stacspec.org/v1.0.0/core",
    "https://api.stacspec.org/v1.0.0/collections",
    "https://api.stacspec.org/v1.0.0/ogcapi-features",
    "https://api.stacspec.org/v1.0.0/item-search",
    "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/core",
    "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/geojson",
]
MOST = 1000
USUAL = 100


class Wanted(BaseModel):
    """The questions of the standard that GeoDaCat answers."""

    bbox: list[float] | None = None
    intersects: dict[str, Any] | None = None
    datetime: str | None = None
    ids: list[str] | None = None
    collections: list[str] | None = None
    limit: int = Field(default=USUAL, ge=1)
    token: int = Field(default=0, ge=0)  # where the next page begins


def base_of(request: Request) -> str:
    return f"{str(request.base_url).rstrip('/')}/stac"


def answer(content: Json, kind: str = "application/json") -> JSONResponse:
    return JSONResponse(content, media_type=kind)


@router.get("")
@router.get("/", response_model=None)
def landing(request: Request, catalogue: OpenCatalogue) -> JSONResponse:
    base = base_of(request)
    with catalogue.read() as db:
        sources = db.execute("SELECT uid, name FROM source ORDER BY name").fetchall()
    return answer(
        {
            "type": "Catalog",
            "stac_version": VERSION,
            "id": "geodacat",
            "title": "GeoDaCat",
            "description": f"Spatial data found by GeoDaCat {__version__}.",
            "conformsTo": CONFORMS,
            "links": [
                link("self", base), link("root", base),
                link("conformance", f"{base}/conformance"), link("data", f"{base}/collections"),
                {**link("search", f"{base}/search", None, "application/geo+json"),
                 "method": "GET"},
                {**link("search", f"{base}/search", None, "application/geo+json"),
                 "method": "POST"},
                *(link("child", f"{base}/collections/{s['uid']}", s["name"]) for s in sources),
            ],
        }
    )  # fmt: skip


@router.get("/conformance")
def conformance() -> JSONResponse:
    return answer({"conformsTo": CONFORMS})


@router.get("/collections")
def collections(request: Request, catalogue: OpenCatalogue, find: SearchEngine) -> JSONResponse:
    base = base_of(request)
    with catalogue.read() as db:
        uids = [row[0] for row in db.execute("SELECT uid FROM source ORDER BY name")]
    found = [collection_of(uid, base, catalogue, find) for uid in uids]
    links = [link("self", f"{base}/collections"), link("root", base)]
    return answer({"collections": found, "links": links})


@router.get("/collections/{uid}")
def collection(
    uid: str, request: Request, catalogue: OpenCatalogue, find: SearchEngine
) -> JSONResponse:
    return answer(collection_of(uid, base_of(request), catalogue, find))


def collection_of(uid: str, base: str, catalogue: Catalogue, find: Engine) -> Json:
    """One source of GeoDaCat."""
    with catalogue.read() as db:
        row = db.execute("SELECT id, name FROM source WHERE uid = ?", (uid,)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such collection.")
        result = find.search(db, Search(source=row["id"]))
    snapshot = result.snapshot
    when = snapshot.of_data
    known = result.matches & when.known
    first = f"{when.first[known].min()}T00:00:00Z" if known.any() else None
    end = when.last[known].max() if known.any() else FAR
    last = f"{end}T23:59:59Z" if end < FAR else None  # it goes on
    here = f"{base}/collections/{uid}"
    return {
        "type": "Collection",
        "stac_version": VERSION,
        "id": uid,
        "title": row["name"],
        "description": f"Datasets in “{row['name']}”",
        "license": "other",
        "extent": {
            "spatial": {"bbox": [engine.bounds_of(result) or [-180, -90, 180, 90]]},
            "temporal": {"interval": [[first, last]]},
        },
        "links": [
            link("self", here), link("root", base), link("parent", base),
            link("items", f"{here}/items", None, "application/geo+json"),
        ],
    }  # fmt: skip


@router.get("/collections/{uid}/items")
def items(
    uid: str, request: Request, catalogue: OpenCatalogue, find: SearchEngine, who: AnyCaller,
    limit: Annotated[int, Query(ge=1)] = USUAL, token: Annotated[int, Query(ge=0)] = 0,
    bbox: str | None = None, datetime: str | None = None,
) -> JSONResponse:  # fmt: skip
    wanted = Wanted(
        bbox=numbers(bbox), datetime=datetime, collections=[uid], limit=limit, token=token
    )
    return page(wanted, request, catalogue, find, who)


@router.get("/collections/{uid}/items/{item_uid}")
def one_item(
    uid: str, item_uid: UUID, request: Request, catalogue: OpenCatalogue, find: SearchEngine,
    who: AnyCaller,
) -> JSONResponse:  # fmt: skip
    wanted = Wanted(ids=[str(item_uid)], collections=[uid])
    found, _, _ = search_items(wanted, base_of(request), catalogue, find, who)
    if not found:
        raise HTTPException(404, "There is no such item.")
    return answer(found[0], "application/geo+json")


@router.get("/search")
def search_by_address(
    request: Request, catalogue: OpenCatalogue, find: SearchEngine, who: AnyCaller,
    limit: Annotated[int, Query(ge=1)] = USUAL, token: Annotated[int, Query(ge=0)] = 0,
    bbox: str | None = None, datetime: str | None = None, ids: str | None = None,
    collections: str | None = None,
) -> JSONResponse:  # fmt: skip
    wanted = Wanted(
        bbox=numbers(bbox), datetime=datetime, limit=limit, token=token,
        ids=ids.split(",") if ids else None,
        collections=collections.split(",") if collections else None,
    )  # fmt: skip
    return page(wanted, request, catalogue, find, who)


@router.post("/search")
def search_by_body(
    wanted: Wanted, request: Request, catalogue: OpenCatalogue, find: SearchEngine, who: AnyCaller
) -> JSONResponse:
    return page(wanted, request, catalogue, find, who)


# ---------- the answers ----------


def numbers(text: str | None) -> list[float] | None:
    if not text:
        return None
    try:
        return [float(part) for part in text.split(",")]  # nan and inf are refused later
    except ValueError as error:
        raise HTTPException(400, "bbox needs four numbers.") from error


def days(text: str | None) -> tuple[date | None, date | None]:
    """`2023-07-14T11:21:19Z`, or a range such as `2023-01-01/..`."""
    if not text:
        return None, None
    ends = text.split("/")
    try:
        found = [
            None if end in ("", "..") else datetime.fromisoformat(end.replace("Z", "+00:00")).date()
            for end in (ends if len(ends) == 2 else [ends[0], ends[0]])
        ]
    except ValueError as error:
        raise HTTPException(400, "This is no date.") from error
    return found[0], found[1]


def area_of(wanted: Wanted) -> BoxArea | PolygonArea | None:
    if wanted.intersects is not None:
        try:
            shape = shapely.force_2d(shapely.geometry.shape(wanted.intersects))
            usable = not shape.is_empty and all(map(math.isfinite, shape.bounds))
        except (ValueError, KeyError, TypeError, AttributeError, shapely.GEOSException) as error:
            raise HTTPException(400, "intersects needs a GeoJSON geometry.") from error
        if not usable:
            raise HTTPException(400, "intersects needs a geometry with coordinates.")
        if shape.geom_type != "Polygon":
            hull = shape.convex_hull
            shape = hull if hull.geom_type == "Polygon" else hull.buffer(1e-4)
        ring = shapely.simplify(
            shape.convex_hull if len(shape.exterior.coords) > 2000 else shape, 0
        )
        return PolygonArea(type="polygon", points=tuple(ring.exterior.coords)[:-1])
    if wanted.bbox is None:
        return None
    if len(wanted.bbox) not in (4, 6) or not all(map(math.isfinite, wanted.bbox)):
        raise HTTPException(400, "bbox needs four numbers.")
    flat = wanted.bbox if len(wanted.bbox) == 4 else [*wanted.bbox[:2], *wanted.bbox[3:5]]
    west, south, east, north = flat
    if (west, south, east, north) == (-180, -90, 180, 90):
        return None
    return BoxArea(type="box", west=west, south=max(-90.0, south), east=east,
                   north=min(90.0, north))  # fmt: skip


def search_items(
    wanted: Wanted, base: str, catalogue: Catalogue, find: Engine, who: Caller
) -> tuple[list[Json], int, int | None]:
    """The items of one page, how many there are, and where the next page begins."""
    first, last = days(wanted.datetime)
    choices = Choices(
        position=frozenset({"located", "doubtful"}), day_from=first, day_to=last, day_touches=True
    )
    query = Search(area=area_of(wanted), choices=choices)
    limit = min(wanted.limit, MOST)
    with catalogue.read() as db:
        result = find.search(db, query)
        order = engine.in_order(result, "acquired", descending=True)
        snapshot = result.snapshot
        sources = dict(db.execute("SELECT id, uid FROM source").fetchall())
        if wanted.collections is not None:
            chosen = {number for number, uid in sources.items() if uid in wanted.collections}
            order = order[[int(s) in chosen for s in snapshot.sources[order]]]
        if wanted.ids is not None:
            ids = set(wanted.ids)
            order = order[[snapshot.uids[at] in ids for at in order]]
        some = order[wanted.token : wanted.token + limit]
        found = []
        for at, one in zip(some, listed(db, snapshot.ids[some].tolist()), strict=False):
            if one.shape is None:
                continue
            home = sources[int(snapshot.sources[at])]
            links = [
                link("self", f"{base}/collections/{home}/items/{one.record.uid}", None,
                     "application/geo+json"),
                link("collection", f"{base}/collections/{home}"), link("root", base),
            ]  # fmt: skip
            made = item(one, links, home)
            if not who.is_host and one.record.network_path:
                made["assets"]["data"]["href"] = address(one.record.network_path)
            made["assets"]["thumbnail"] = {
                "href": f"{base.removesuffix('/stac')}/api/datasets/{one.record.uid}/preview",
                "type": "image/webp", "roles": ["thumbnail"],
            }  # fmt: skip
            found.append(made)
    end = wanted.token + limit
    return found, len(order), end if end < len(order) else None


def page(
    wanted: Wanted, request: Request, catalogue: Catalogue, find: Engine, who: Caller
) -> JSONResponse:
    base = base_of(request)
    found, total, following = search_items(wanted, base, catalogue, find, who)
    links: list[Json] = [link("root", base)]
    if following is not None:
        if request.method == "POST":
            here = link("next", str(request.url), None, "application/geo+json")
            links.append({**here, "method": "POST", "merge": True, "body": {"token": following}})
        else:
            there = str(request.url.include_query_params(token=following))
            links.append(link("next", there, None, "application/geo+json"))
    return answer(
        {
            "type": "FeatureCollection",
            "features": found,
            "links": links,
            "numberMatched": total,
            "numberReturned": len(found),
        },
        "application/geo+json",
    )
