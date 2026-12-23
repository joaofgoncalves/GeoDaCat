"""ECW and MrSID, read by the GDAL of an installed QGIS. Runs only in a worker process.

Their libraries may not be given away with a free program. QGIS for Windows has them, so its tools
are started as programs of their own (SPEC, "Through QGIS").
"""

import json
import os
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from osgeo import gdal

from geodacat.crawl.protection import is_ours
from geodacat.extract.crs import identify
from geodacat.extract.model import Dataset, number, placed, short_metadata
from geodacat.extract.offline import OFFLINE
from geodacat.formats import Format
from geodacat.geometry import ground_size, place
from geodacat.paths import openable
from geodacat.preview.image import Output
from geodacat.programs import QUIET

NEEDS_QGIS = (
    "Reading this format needs QGIS on this computer, because its library may not be part of "
    "GeoDaCat. Install QGIS, then choose “Try again”."
)
if sys.platform != "win32":  # the QGIS that Linux distributions offer has no such library
    NEEDS_QGIS = (
        "This format can be read only by GeoDaCat for Windows, with the help of QGIS, because its "
        "library may not be given away. A copy as GeoTIFF or JPEG 2000 can be read here."
    )
PLUGINS = {"ECW": "gdal_ECW_JP2ECW.dll", "MrSID": "gdal_MrSID.dll"}
TIME = 100  # seconds for one call


@lru_cache(maxsize=1)
def installations() -> list[Path]:
    """Folders of QGIS, the newest first."""
    found: list[Path] = []
    if sys.platform != "win32":
        return found
    if override := os.environ.get("GEODACAT_QGIS"):
        found.append(Path(override))
    for variable in ("ProgramW6432", "ProgramFiles"):
        base = Path(os.environ.get(variable) or r"C:\Program Files")
        if base.is_dir():
            found += sorted(base.glob("QGIS *"), key=lambda p: version_of(p.name), reverse=True)
    # Everybody with an account on this computer may make a folder here, and programs in it.
    open_to_all = [Path(r"C:\OSGeo4W"), Path(r"C:\OSGeo4W64")]
    found += [f for f in open_to_all if is_ours(f) and all(map(is_ours, programs(f)))]
    return [f for f in dict.fromkeys(found) if (f / "bin" / "gdalinfo.exe").is_file()]


def programs(home: Path) -> list[Path]:
    """What gets started from there, with the libraries that come along."""
    places = [home / "bin", home / "apps/gdal/lib/gdalplugins"]
    return [
        *(place for place in places if place.is_dir()),
        *(file for place in places for kind in ("*.exe", "*.dll") for file in place.glob(kind)),
    ]


def version_of(name: str) -> tuple[int, ...]:
    return tuple(int(n) for n in name.split()[-1].split(".") if n.isdigit())


def run(tool: str, plugin: str, *arguments: str) -> bytes:
    home = next(
        (h for h in installations() if (h / "apps/gdal/lib/gdalplugins" / plugin).is_file()), None
    )
    if home is None:
        raise RuntimeError(NEEDS_QGIS)
    gdal_data = next((p for p in (home / "apps/gdal/share/gdal", home / "share/gdal")
                      if p.is_dir()), home)  # fmt: skip
    windows = os.environ.get("SYSTEMROOT", r"C:\Windows")
    # Nothing of our own GDAL may reach the other one.
    environment = {
        "PATH": f"{home / 'bin'};{windows}\\System32;{windows}",
        "SystemRoot": windows,
        "TEMP": tempfile.gettempdir(), "TMP": tempfile.gettempdir(),
        "GDAL_DATA": str(gdal_data), "PROJ_DATA": str(home / "share/proj"),
        "GDAL_DRIVER_PATH": str(home / "apps/gdal/lib/gdalplugins"),
        "GDAL_PAM_ENABLED": "NO",  # or it might write a file beside the data
        **OFFLINE,
    }  # fmt: skip
    done = subprocess.run(
        [str(home / "bin" / f"{tool}.exe"), *arguments], env=environment, capture_output=True,
        timeout=TIME, check=False, creationflags=QUIET, stdin=subprocess.DEVNULL,
    )  # fmt: skip
    if done.returncode:
        raise RuntimeError(done.stderr.decode("utf-8", errors="replace").strip() or "It failed.")
    return done.stdout


def read_borrowed(path: Path, fmt: Format) -> list[Dataset]:
    info: dict[str, Any] = json.loads(
        run("gdalinfo", PLUGINS[fmt.name], "-json", "-nomd", openable(path))
    )
    width, height = info["size"]
    turn = info.get("geoTransform")
    crs = identify(str(info.get("coordinateSystem", {}).get("wkt") or ""))
    key = crs.key if crs else None
    corners: list[tuple[float, float]] = []
    pixel = None
    if turn:

        def at(column: float, row: float) -> tuple[float, float]:
            x, across, skew_x, y, skew_y, down = turn
            return x + column * across + row * skew_x, y + column * skew_y + row * down

        corners = [at(0, 0), at(width, 0), at(width, height), at(0, height)]
        middle = (width // 2, height // 2)
        pixel = ground_size(at(*middle), at(middle[0] + 1, middle[1]), at(middle[0], middle[1] + 1),
                            key)  # fmt: skip
    bands = info.get("bands", [])
    return [
        Dataset(
            layer="", name=path.stem, kind="raster", format=fmt.name, width=width, height=height,
            band_count=len(bands), pixel_size=pixel,
            facts={
                "driver": info.get("driverShortName"),
                "has_coordinates": turn is not None,
                "transform": turn,
                "compression": fmt.name,
                "overviews": len(bands[0].get("overviews", [])) if bands else 0,
                "bands": [
                    {"type": b.get("type"), "nodata": number(b.get("noDataValue")),
                     "colour": b.get("colorInterpretation"), "description": b.get("description"),
                     "unit": b.get("unit"), "has_palette": "colorTable" in b}
                    for b in bands[:64]
                ],
                "metadata": short_metadata(info.get("metadata", {}).get("")),
                "read_by": "QGIS",
            },
            **placed(place(corners, key), crs) if corners else {"placement": "no-crs"},
        )
    ]  # fmt: skip


def reduced(path: Path, format_name: str, output: Output) -> tuple[Any, Path]:
    """A small GeoTIFF of the raster, and the file that has to be deleted afterwards."""
    side = min(output.size * output.detail, 6000)
    handle, name = tempfile.mkstemp(suffix=".tif", prefix="borrowed")
    os.close(handle)
    info = json.loads(run("gdalinfo", PLUGINS[format_name], "-json", "-nomd", openable(path)))
    width, height = info["size"]
    share = min(1.0, side / max(width, height))
    run(
        "gdal_translate", PLUGINS[format_name], "-q", "-of", "GTiff", "-co", "PROFILE=GeoTIFF",
        "-outsize", str(max(1, round(width * share))), str(max(1, round(height * share))),
        openable(path), name,
    )  # fmt: skip
    return gdal.OpenEx(name, gdal.OF_RASTER | gdal.OF_READONLY), Path(name)


def window(
    path: Path,
    format_name: str,
    source: str,
    target: str,
    bounds: tuple[float, float, float, float],
    size: tuple[int, int],
    nearest: bool,
) -> tuple[Any, Path]:
    """Only the requested window plus one pixel for relief, in the reader's temporary folder."""
    left, bottom, right, top = bounds
    width, height = size
    dx, dy = (right - left) / width, (top - bottom) / height
    handle, name = tempfile.mkstemp(suffix=".tif", prefix="map-window")
    os.close(handle)
    file = Path(name)
    try:
        run(
            "gdalwarp",
            PLUGINS[format_name],
            "-q",
            "-overwrite",
            "-of",
            "GTiff",
            "-wm",
            "32",
            "-s_srs",
            source,
            "-t_srs",
            target,
            "-te",
            str(left - dx),
            str(bottom - dy),
            str(right + dx),
            str(top + dy),
            "-ts",
            str(width + 2),
            str(height + 2),
            "-dstalpha",
            "-r",
            "near" if nearest else "bilinear",
            openable(path),
            name,
        )
        return gdal.OpenEx(name, gdal.OF_RASTER | gdal.OF_READONLY), file
    except Exception:
        file.unlink(missing_ok=True)
        raise
