"""Reads raster facts. Runs only in a worker process, never in the server."""

from pathlib import Path
from typing import Any

import rasterio
from rasterio.warp import transform_bounds


def read_raster(path: Path) -> dict[str, Any]:
    with rasterio.open(path) as ds:
        crs = ds.crs
        bounds_wgs84 = None
        if crs:
            # Straight edges curve when reprojected; extra points keep the box honest.
            bounds_wgs84 = transform_bounds(crs, "EPSG:4326", *ds.bounds, densify_pts=21)
        return {
            "kind": "raster",
            "format": ds.driver,
            "width": ds.width,
            "height": ds.height,
            "bands": ds.count,
            "data_types": list(ds.dtypes),
            "crs": crs.to_string() if crs else None,
            "resolution": list(ds.res),
            "bounds": list(ds.bounds),
            "bounds_wgs84": list(bounds_wgs84) if bounds_wgs84 else None,
        }
