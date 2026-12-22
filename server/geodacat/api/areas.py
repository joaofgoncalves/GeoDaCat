"""A search area from a file on the user's computer."""

from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from geodacat.api.services import RunningCrawler
from geodacat.crawl.protection import temporary_folder
from geodacat.ids import new_uid

router = APIRouter(prefix="/api/areas", tags=["search"])
LARGEST = 50_000_000
ENDINGS = (".geojson", ".json", ".kml", ".kmz", ".gpx", ".gpkg", ".fgb", ".zip", ".gml")


class FoundArea(BaseModel):
    points: list[tuple[float, float]]
    exact: bool  # false: one outline around several shapes
    shapes: int


@router.post("", operation_id="readArea")
async def read_area(
    request: Request, crawler: RunningCrawler, name: Annotated[str, Query(max_length=300)]
) -> FoundArea:
    """The body is the file. It is read by a protected process and deleted at once."""
    ending = PurePath(name).suffix.lower()
    if ending not in ENDINGS:
        raise HTTPException(
            422, "Choose a GeoJSON, KML, GPX, GeoPackage or FlatGeobuf file, or a zipped shapefile."
        )
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > LARGEST:
            raise HTTPException(413, "This file is too large for a search area.")
    folder = temporary_folder()
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"area-{new_uid()}{ending}"
    file.write_bytes(content)
    try:
        answer = await run_in_threadpool(crawler.read_area, file)
    finally:
        for left in folder.glob(f"{file.stem}.*"):  # GDAL puts notes beside some formats
            left.unlink(missing_ok=True)
    if answer["status"] != "read":
        raise HTTPException(422, answer.get("problem") or "This file cannot be read.")
    return FoundArea(**answer)
