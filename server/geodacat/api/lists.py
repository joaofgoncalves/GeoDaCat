"""Saving a list of datasets for other programs."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from geodacat.api.services import OpenCatalogue, SearchEngine
from geodacat.export import files, qgis, stac
from geodacat.export.records import listed
from geodacat.organise.selection import Selection

router = APIRouter(prefix="/api/lists", tags=["lists"])
WRITERS = {
    "gpkg": (files.as_geopackage, "application/geopackage+sqlite3", "gpkg"),
    "geojson": (files.as_geojson, "application/geo+json", "geojson"),
    "csv": (files.as_csv, "text/csv; charset=utf-8", "csv"),
    "stac": (stac.as_zip, "application/zip", "zip"),
    "qlr": (qgis.as_qlr, "application/x-qgis-layer-definition", "qlr"),
}


class ListRequest(BaseModel):
    what: Selection
    format: Literal["gpkg", "geojson", "csv", "stac", "qlr"]


@router.post("", operation_id="saveList", response_class=Response)
def save_list(wanted: ListRequest, catalogue: OpenCatalogue, find: SearchEngine) -> Response:
    """The datasets with their properties and footprints, as one file."""
    write, media, ending = WRITERS[wanted.format]
    with catalogue.read() as db:
        ids = wanted.what.resolve(db, find)
        if not ids:
            raise HTTPException(404, "These datasets are no longer in the catalogue.")
        content = write(listed(db, ids))
    kind = {"stac": "stac", "qlr": "layers"}.get(wanted.format, "datasets")
    name = f"geodacat-{kind}-{date.today().isoformat()}.{ending}"
    return Response(
        content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )
