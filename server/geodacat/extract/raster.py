"""Facts about rasters. Runs only in a worker process."""

from pathlib import Path
from typing import Any

from osgeo import gdal

from geodacat.extract.crs import read_crs
from geodacat.extract.model import Crs, Dataset, number, placed, short_metadata
from geodacat.formats import Format
from geodacat.geometry import Place, ground_size, place

MAX_SUBDATASETS = 200
MAX_BANDS = 64
IDENTITY = (0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def read_rasters(ds: Any, path: Path, fmt: Format) -> list[Dataset]:
    """The raster itself, or each raster inside a file such as NetCDF."""
    if ds.RasterCount > 0:
        return [describe(ds, layer="", name=path.stem, fmt=fmt)]
    found: list[Dataset] = []
    for address, _ in ds.GetSubDatasets()[:MAX_SUBDATASETS]:
        layer = layer_name(address)
        try:
            part = open_address(address, fmt)
        except RuntimeError:
            continue  # one unusual variable must not hide the others
        if part.RasterCount > 0:
            found.append(describe(part, layer=layer, name=layer, fmt=fmt))
        part = None
    # Files with coordinates often hold helper tables without any. Show those only if alone.
    located = [d for d in found if d.placement != "no-crs" or d.facts["has_coordinates"]]
    return located or found


def layer_name(address: str) -> str:
    """The last part of an address such as `NETCDF:"file.nc":temperature`."""
    return address.rsplit(":", 1)[-1].strip('"/')


def open_address(address: str, fmt: Format) -> Any:
    flags = gdal.OF_RASTER | gdal.OF_READONLY
    return gdal.OpenEx(address, flags, open_options=list(fmt.options))


def open_subdataset(ds: Any, layer: str, fmt: Format) -> Any | None:
    for address, _ in ds.GetSubDatasets():
        if layer_name(address) == layer:
            return open_address(address, fmt)
    return None


def describe(ds: Any, layer: str, name: str, fmt: Format) -> Dataset:
    transform, crs = georeference(ds)
    key = crs.key if crs else None
    width, height = ds.RasterXSize, ds.RasterYSize
    status = placed(Place("no-crs"), crs)
    pixel_size = None
    if transform:

        def at(column: float, row: float) -> tuple[float, float]:
            x, across, skew_x, y, skew_y, down = transform
            return x + column * across + row * skew_x, y + column * skew_y + row * down

        corners = [at(0, 0), at(width, 0), at(width, height), at(0, height)]
        status = placed(place(corners, key), crs)
        middle = (width // 2, height // 2)
        pixel_size = ground_size(
            at(*middle), at(middle[0] + 1, middle[1]), at(middle[0], middle[1] + 1), key
        )
    bands = [ds.GetRasterBand(i + 1) for i in range(min(ds.RasterCount, MAX_BANDS))]
    structure = ds.GetMetadata("IMAGE_STRUCTURE") or {}
    return Dataset(
        layer=layer,
        name=name,
        kind="raster",
        format=fmt.name,
        width=width,
        height=height,
        band_count=ds.RasterCount,
        pixel_size=pixel_size,
        facts={
            "driver": ds.GetDriver().ShortName,
            "has_coordinates": transform is not None,
            "transform": list(transform) if transform else None,
            "compression": structure.get("COMPRESSION"),
            "cloud_optimized": structure.get("LAYOUT") == "COG",
            "overviews": bands[0].GetOverviewCount() if bands else 0,
            "bands": [describe_band(band) for band in bands],
            "metadata": short_metadata(ds.GetMetadata()),
        },
        **status,
    )


def georeference(ds: Any) -> tuple[tuple[float, ...] | None, Crs | None]:
    """Pixel-to-map transform and CRS, from control points if the file has only those."""
    transform = ds.GetGeoTransform(can_return_null=True)
    srs = ds.GetSpatialRef()
    if (transform is None or tuple(transform) == IDENTITY) and ds.GetGCPCount() > 0:
        transform = gdal.GCPsToGeoTransform(ds.GetGCPs())
        srs = ds.GetGCPSpatialRef()
    if transform is not None and tuple(transform) == IDENTITY:
        transform = None
    return (tuple(transform) if transform else None), read_crs(srs)


def describe_band(band: Any) -> dict[str, Any]:
    return {
        "type": gdal.GetDataTypeName(band.DataType),
        "nodata": number(band.GetNoDataValue()),
        "colour": gdal.GetColorInterpretationName(band.GetColorInterpretation()),
        "description": band.GetDescription() or None,
        "unit": band.GetUnitType() or None,
        "has_palette": band.GetColorTable() is not None,
    }
