"""The web server: API under `/api`, the web interface everywhere else."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.responses import Response
from starlette.types import Scope

from geodacat import __version__
from geodacat.api import (
    areas,
    backups,
    basemaps,
    browse,
    datasets,
    erasing,
    indexing,
    lists,
    maps,
    network,
    online,
    orders,
    organise,
    place,
    program,
    repair,
    rescue,
    search,
    sources,
    stac,
    table,
    themes,
    updates,
    views,
)
from geodacat.api.security import Guard, Rules
from geodacat.api.services import Services
from geodacat.config import DEFAULT_PORT, Settings, default_data_dir, default_web_dir
from geodacat.errors import Refused
from geodacat.selfcheck import SelfCheckError, run_in_own_process


class Health(BaseModel):
    name: str = "GeoDaCat"
    version: str
    process_id: int
    problem: str | None  # why the catalogue cannot be used, if so


class SystemReport(BaseModel):
    """Result of the self-check: which libraries work on this computer."""

    ok: bool
    python: str
    gdal: str
    geos: str
    sqlite: str
    sqlite_features: dict[str, bool]
    raster_formats: int
    vector_formats: int
    missing_drivers: list[str]
    sample_raster_ok: bool
    sample_page_ok: bool


class Pages(StaticFiles):
    """The web interface. Browsers must ask for the start page each time, or they would show the
    one from before an update. Everything else has a name that changes with its content."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        answer = await super().get_response(path, scope)
        if answer.headers.get("content-type", "").startswith("text/html"):
            answer.headers["Cache-Control"] = "no-cache"
        return answer


def create_app(settings: Settings, rules: Rules | None = None) -> FastAPI:
    services = Services(settings)
    rules = rules or Rules()
    rules.names = lambda: services.network.names if services.network else frozenset()
    rules.changes_from_host_only = services.keeps_changes_to_host

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        services.start(app)
        yield
        services.stop()

    app = FastAPI(
        title="GeoDaCat", version=__version__, docs_url=None, redoc_url=None,
        openapi_url="/api/openapi.json", lifespan=lifespan,
    )  # fmt: skip
    app.state.services = services
    app.add_middleware(Guard, rules=rules)

    @app.exception_handler(Refused)
    async def refused(_: Request, error: Refused) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=error.status)

    @app.exception_handler(OverflowError)
    @app.exception_handler(UnicodeEncodeError)
    async def unfit(_: Request, __: Exception) -> JSONResponse:
        """Numbers and characters that no database can hold."""
        return JSONResponse({"detail": "This number or text cannot be used."}, status_code=422)

    report: list[SystemReport] = []
    checking = Lock()

    @app.get("/api/health", operation_id="getHealth")
    def health(request: Request) -> Health:
        problem = request.app.state.services.problem
        return Health(version=__version__, process_id=os.getpid(), problem=problem)

    @app.get("/api/system", operation_id="getSystem")
    def system() -> SystemReport:
        with checking:
            if not report:
                try:
                    report.append(SystemReport(**run_in_own_process()))
                except SelfCheckError as error:
                    raise HTTPException(500, f"The self-check failed: {error}") from error
            return report[0]

    for part in (
        sources, search, organise, datasets, table, lists, browse, network, repair, backups,
        updates, views, orders, stac, areas, maps, basemaps, themes, online, indexing, rescue,
        erasing, place, program,
    ):  # fmt: skip
        app.include_router(part.router)

    @app.get("/stac/{path:path}", include_in_schema=False)
    @app.get("/api/{path:path}", include_in_schema=False)
    def unknown(path: str) -> None:
        raise HTTPException(404, f"There is nothing at {path}.")

    if (settings.web_dir / "index.html").is_file():
        app.mount("/", Pages(directory=settings.web_dir, html=True), name="web")
    return app


def create_dev_app() -> FastAPI:
    """Used by `geodacat serve --reload`, which needs an importable function."""
    port = int(os.environ.get("GEODACAT_PORT", DEFAULT_PORT))
    settings = Settings(data_dir=default_data_dir(), web_dir=default_web_dir(), port=port)
    settings.create_folders()
    return create_app(settings)
