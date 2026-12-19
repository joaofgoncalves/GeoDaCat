"""The web server: API under `/api`, the web interface everywhere else."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from geodacat import __version__
from geodacat.api import browse, datasets, search, sources, table
from geodacat.api.security import LocalRequestsOnly
from geodacat.api.services import Services
from geodacat.config import Settings, default_data_dir, default_web_dir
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


def create_app(settings: Settings) -> FastAPI:
    services = Services(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        services.start()
        yield
        services.stop()

    app = FastAPI(
        title="GeoDaCat", version=__version__, docs_url=None, redoc_url=None,
        openapi_url="/api/openapi.json", lifespan=lifespan,
    )  # fmt: skip
    app.state.services = services
    app.add_middleware(LocalRequestsOnly)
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

    for part in (sources, search, datasets, table, browse):
        app.include_router(part.router)

    @app.get("/api/{path:path}", include_in_schema=False)
    def unknown(path: str) -> None:
        raise HTTPException(404, f"There is no /api/{path}.")

    if (settings.web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app


def create_dev_app() -> FastAPI:
    """Used by `geodacat serve --reload`, which needs an importable function."""
    settings = Settings(data_dir=default_data_dir(), web_dir=default_web_dir())
    settings.create_folders()
    return create_app(settings)
