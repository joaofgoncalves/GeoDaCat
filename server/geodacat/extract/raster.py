"""Facts about rasters. Runs only in a worker process."""

from contextlib import suppress
from pathlib import Path
from typing import Any

from osgeo import gdal
from pyproj import CRS

from geodacat.catalog import dates
from geodacat.extract.crs import read_crs
from geodacat.extract.model import Crs, Dataset, number, placed, short_metadata
from geodacat.formats import Format
from geodacat.geometry import Place, ground_size, place
from geodacat.scenes import Scene, moment

MAX_SUBDATASETS = 200
MAX_BANDS = 64
IDENTITY = (0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
WGS84 = CRS.from_epsg(4326)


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
    sensor = None if transform else sensor_corners(ds)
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
    elif sensor:
        crs = Crs(WGS84.to_wkt(), "EPSG:4326")
        status = placed(place(sensor, "EPSG:4326"), crs)
        pixel_size = ground_size(
            sensor[0], along(sensor[0], sensor[1], width), along(sensor[0], sensor[3], height),
            "EPSG:4326",
        )  # fmt: skip
    bands = [ds.GetRasterBand(i + 1) for i in range(min(ds.RasterCount, MAX_BANDS))]
    structure = ds.GetMetadata("IMAGE_STRUCTURE") or {}
    scene = scene_of(ds)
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
            "has_coordinates": transform is not None or sensor is not None,
            "placed_by_sensor": sensor is not None,
            "is_picture": not transform and not sensor and not crs and looks_like_picture(bands),
            "transform": list(transform) if transform else None,
            "compression": structure.get("COMPRESSION"),
            "cloud_optimized": structure.get("LAYOUT") == "COG",
            "overviews": bands[0].GetOverviewCount() if bands else 0,
            "bands": [describe_band(band) for band in bands],
            "metadata": short_metadata(ds.GetMetadata()),
            **({"scene": scene.to_json()} if scene else {}),
            **({"period": period} if (period := period_of(ds, bands)) else {}),
        },
        **status,
    )


MOMENTS = (  # keys of NetCDF, HDF-EOS and others, some split into day and time
    ("time_coverage_start",), ("NC_GLOBAL#time_coverage_start",), ("NC_GLOBAL#start_date",),
    ("RANGEBEGINNINGDATE", "RANGEBEGINNINGTIME"), ("CALENDARDATE", "TIMEOFDAY"),
    ("acquisition_date",), ("ACQUISITION_DATE",), ("acquired",),
)  # fmt: skip


def period_of(ds: Any, bands: list[Any]) -> str | None:
    """The time that a climate file covers: of its time axis, else what it says about itself."""
    general = ds.GetMetadata() or {}
    for name in general.get("NETCDF_DIM_EXTRA", "").strip("{}").split(","):
        units = general.get(f"{name}#units", "")
        if not dates.SINCE.match(units):
            continue
        said = general.get(f"NETCDF_DIM_{name}_VALUES", "").strip("{}").split(",")
        said += [band.GetMetadataItem(f"NETCDF_DIM_{name}") or "" for band in bands]
        values = []
        for one in said:
            with suppress(ValueError):
                values.append(float(one))
        if found := dates.counted(units, general.get(f"{name}#calendar", ""), values):
            return found
    first, last = (
        moment(general.get(f"NC_GLOBAL#time_coverage_{end}", "").split(".")[0])
        for end in ("start", "end")
    )
    return dates.period(first, last) if first and last else None


def scene_of(ds: Any) -> Scene | None:
    """GDAL reads the notes beside images of Landsat, WorldView, Pléiades, SPOT and others."""
    image = ds.GetMetadata("IMAGERY") or {}
    general = ds.GetMetadata() or {}
    acquired = moment(image.get("ACQUISITIONDATETIME", ""))
    for keys in MOMENTS:
        acquired = acquired or moment("".join(general.get(key, "").split(".")[0] for key in keys))
    cloud = None
    with suppress(ValueError):
        cloud = float(image.get("CLOUDCOVER") or general.get("CLOUD_COVERAGE_ASSESSMENT") or "")
    found = Scene(
        acquired=acquired,
        mission=image.get("SATELLITEID"),
        satellite=image.get("SATELLITEID"),
        cloud=cloud if cloud is not None and 0 <= cloud <= 100 else None,
    )
    return found if found.to_json() else None


def looks_like_picture(bands: list[Any]) -> bool:
    """Plots, scans and photos are stored as ordinary images. Measured values rarely are."""
    return 0 < len(bands) <= 4 and all(
        b.DataType in (gdal.GDT_Byte, gdal.GDT_UInt16) for b in bands
    )


def along(start: tuple[float, float], end: tuple[float, float], steps: int) -> tuple[float, float]:
    return start[0] + (end[0] - start[0]) / steps, start[1] + (end[1] - start[1]) / steps


def sensor_corners(ds: Any) -> list[tuple[float, float]] | None:
    """Satellite scenes may carry only a model of the sensor (RPC). It gives a rough place."""
    if not ds.GetMetadata("RPC"):
        return None
    try:
        model = gdal.Transformer(ds, None, ["METHOD=RPC", "RPC_HEIGHT=0"])
        width, height = ds.RasterXSize, ds.RasterYSize
        found = []
        for column, row in ((0, 0), (width, 0), (width, height), (0, height)):
            ok, point = model.TransformPoint(0, column, row)
            if not ok:
                return None
            found.append((float(point[0]), float(point[1])))
    except RuntimeError:
        return None
    return found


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
