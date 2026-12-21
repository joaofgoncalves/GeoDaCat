"""Decode only in a reader. The server hands us numbered files, never service URLs."""

import gzip
import io
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from osgeo import gdal
from pyproj import Transformer

from geodacat.composer import prepare
from geodacat.composer.frames import Frame


def content(file: Path) -> bytes:
    data = file.read_bytes()
    if data.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            data = stream.read(16000001)
        if len(data) > 16000000:
            raise ValueError("Tile too large")
    return data


def category(name: str, kind: str) -> str:
    if name == "place":
        return "city" if kind in ("city", "country", "state") else "town"
    if name in ("water", "waterway"):
        return "water"
    if name in ("park", "landcover", "landuse"):
        return (
            "green"
            if kind
            in (
                "wood",
                "grass",
                "park",
                "forest",
                "meadow",
                "garden",
                "recreation_ground",
                "national_park",
            )
            or name == "park"
            else ""
        )
    if name == "transportation":
        return "major" if kind in ("motorway", "trunk", "primary", "secondary") else "minor"
    return name if name in ("building", "boundary") else ""


def vector(folder: Path, frame: Frame, out: str) -> None:
    shapes = []
    classes = []
    texts = []
    transform = Transformer.from_crs(3857, frame.crs, always_xy=True)
    name = "/vsimem/streets.pbf"
    for file in sorted(folder.glob("*.tile")):
        data = content(file)
        if not data:
            continue
        z, x, y = file.stem.split("_")
        gdal.FileFromMemBuffer(name, data)
        try:
            with gdal.OpenEx(
                name,
                gdal.OF_VECTOR,
                allowed_drivers=["MVT"],
                open_options=[f"X={x}", f"Y={y}", f"Z={z}"],
            ) as ds:
                for layer in ds:
                    key = layer.GetName()
                    if not category(key, "wood"):
                        continue
                    for feature in layer:
                        fields = feature.items()
                        kind = category(key, fields.get("class", ""))
                        geom = feature.GetGeometryRef()
                        if not kind or not geom:
                            continue
                        shapes.append(bytes(geom.ExportToIsoWkb()))
                        classes.append(kind)
                        texts.append(
                            str(fields.get("name") or fields.get("name:en") or "")[:90]
                            if key == "place"
                            else ""
                        )
                        if len(shapes) > 250000:
                            raise ValueError("Too many features")
        finally:
            gdal.Unlink(name)
    source = prepare.from_wkb(np.asarray(shapes, dtype=object))

    def paper(xy: prepare.Array) -> prepare.Array:
        return frame.to_page(np.column_stack(transform.transform(xy[:, 0], xy[:, 1])))

    projected = shapely.transform(source, paper)
    clipped = shapely.clip_by_rect(projected, -1, -1, frame.width + 1, frame.height + 1)
    keep = ~shapely.is_empty(clipped) & np.isfinite(shapely.bounds(clipped)).all(axis=1)
    prepare.save(
        out,
        shapely.simplify(clipped[keep], 0.04),
        np.arange(len(source))[keep],
        np.array(classes)[keep],
        np.array(texts)[keep],
    )


def read(task: dict[str, Any]) -> dict[str, Any]:
    folder = Path(task["path"])
    frame = prepare.Order.from_task(task).frame
    if task["which"] in ("satellite", "relief"):
        from geodacat.composer.basemaps.pictures import raster

        raster(folder, prepare.Order.from_task(task), task["out"], task["which"] == "relief")
    else:
        vector(folder, frame, task["out"])
    return {"status": "read"}
