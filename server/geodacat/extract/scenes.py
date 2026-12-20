"""Satellite products as one raster with all their bands. Runs only in a worker process.

A Sentinel-2 product is a folder of 60 files or more, a Landsat scene a dozen files side by side.
Both become a virtual raster whose bands know their colour. Archives are read without unpacking.
"""

import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any

import shapely
from osgeo import gdal
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from geodacat.extract.model import Crs, Dataset, placed
from geodacat.extract.raster import WGS84, describe
from geodacat.formats import Format
from geodacat.geometry import Place, place_shape
from geodacat.paths import openable
from geodacat.preview.image import NoPreview
from geodacat.preview.raster import HINTS
from geodacat.scenes import FORMAT, Scene, band_file, from_name, meaning_of, moment

ARCHIVES = {".zip": "/vsizip/", ".tar": "/vsitar/"}
__all__ = ["FORMAT", "open_scene", "quicklook", "read_scene"]
LARGEST_TEXT = 8_000_000
LARGE_RADAR = 6000  # pixels of the longer side
SENTINEL2_BAND = re.compile(r"_(B\d[\dA]|SCL|TCI)(?:_(\d0)m)?\.jp2$", re.IGNORECASE)
SENTINEL1_BAND = re.compile(r"measurement/[^/]+-(vv|vh|hh|hv)-[^/]+\.tiff?$", re.IGNORECASE)
COLOURS = {
    "coastal": gdal.GCI_CoastalBand, "blue": gdal.GCI_BlueBand, "green": gdal.GCI_GreenBand,
    "red": gdal.GCI_RedBand, "rededge071": gdal.GCI_RedEdgeBand, "nir": gdal.GCI_NIRBand,
    "nir08": gdal.GCI_NIRBand, "swir16": gdal.GCI_SWIRBand, "swir22": gdal.GCI_SWIRBand,
    "pan": gdal.GCI_PanBand, "lwir": gdal.GCI_TIRBand, "lwir11": gdal.GCI_TIRBand,
    "lwir12": gdal.GCI_TIRBand,
}  # fmt: skip
OVERVIEWS = (2, 4, 8, 16, 32)


@dataclass(frozen=True)
class Part:
    """One band of a scene, as a file."""

    band: str
    file: str  # within the product
    meaning: str = ""
    micrometres: float | None = None
    metres: int | None = None


class Product:
    """The files of one product: in a folder, in an archive, or side by side with others."""

    def __init__(self, path: Path) -> None:
        self.path = path
        address = openable(path).replace("\\", "/")
        prefix = ARCHIVES.get(path.suffix.lower())
        if prefix or path.is_dir():
            self.root = f"{prefix or ''}{address}"
            self.name = re.sub(r"\.(safe|sen3|zip|tar)", "", path.name, flags=re.IGNORECASE)
            found = gdal.ReadDirRecursive(self.root) or []
            self.files = sorted(name.replace("\\", "/") for name in found if name[-1] not in "/\\")
            return
        one = band_file(path.name)
        self.name = one.scene if one else path.stem
        self.root = address.rpartition("/")[0]
        self.files = sorted(
            file.name
            for file in Path(openable(path.parent)).iterdir()
            if file.name.lower().startswith(self.name.lower())
        )

    def address(self, file: str) -> str:
        return f"{self.root}/{file}"

    def text(self, *endings: str) -> str | None:
        """The shortest path that ends like this, because copies lie deeper."""
        for ending in endings:
            found = [f for f in self.files if f.lower().endswith(ending.lower())]
            if found:
                return self.read(min(found, key=len)).decode("utf-8", errors="replace")
        return None

    def read(self, file: str) -> bytes:
        handle = gdal.VSIFOpenL(self.address(file), "rb")
        if handle is None:
            raise RuntimeError(f"{file} cannot be opened.")
        try:
            return bytes(gdal.VSIFReadL(1, LARGEST_TEXT, handle) or b"")
        finally:
            gdal.VSIFCloseL(handle)

    def picture(self) -> str | None:
        """The true-colour picture that comes with a Sentinel-2 product, in its finest version."""
        found = [f for f in self.files if re.search(r"_TCI(_10m)?\.jp2$", f, re.IGNORECASE)]
        return found[0] if found else None

    def parts(self) -> list[Part]:
        """The bands that can lie on top of each other, each in its finest version."""
        best: dict[str, Part] = {}
        granule = None
        for file in self.files:
            name = PurePosixPath(file).name
            if one := band_file(name):
                band, metres, scene = one.band, one.metres, one.scene
            elif "IMG_DATA" in file and (match := SENTINEL2_BAND.search(name)):
                band, scene = match[1].upper(), "S2"
                metres = int(match[2]) if match[2] else None
                # Products from before December 2016 hold several tiles. The first stands for all.
                granule = granule or file.split("IMG_DATA")[0]
                if not file.startswith(granule):
                    continue
            else:
                continue
            meaning, wave = meaning_of(scene, band)
            if not meaning and band != "TCI":
                continue  # quality masks and angles
            known = best.get(band)
            if known is None or (metres or 99) < (known.metres or 99):
                best[band] = Part(band, file, meaning, wave, metres)
        if len(best) > 1:
            best.pop("TCI", None)  # a picture made of the others
        return sorted(best.values(), key=lambda part: (part.meaning == "classes", part.band))


def calibration(product: Product, part: Part) -> tuple[float, float, str]:
    """Scale, offset and unit that turn stored numbers into reflectance or kelvin."""
    name = product.name.upper()
    if name.startswith("L"):
        level2 = re.search(r"_L2\w\w_", name)
        if part.meaning.startswith("lwir"):
            return (0.00341802, 149.0, "K") if level2 else (1.0, 0.0, "")
        return (2.75e-5, -0.2, "reflectance") if level2 else (2e-5, -0.1, "reflectance")
    if name.startswith("HLS"):
        return (0.01, 0.0, "°C") if part.meaning.startswith("lwir") else (1e-4, 0.0, "reflectance")
    # Since January 2022 (baseline 04.00), Sentinel-2 numbers are 1000 higher.
    baseline = re.search(r"_N(\d{4})_", name)
    shifted = baseline is not None and int(baseline[1]) >= 400
    return 1e-4, -0.1 if shifted else 0.0, "reflectance"


def set_virtual_overviews(raster: Any, sample: Any) -> None:
    """Smaller versions that exist in the band files, so that nobody reads all pixels for them."""
    if sample.GetRasterBand(1).GetOverviewCount() == 0:
        return
    with gdal.config_option("VRT_VIRTUAL_OVERVIEWS", "YES"):
        longer = max(raster.RasterXSize, raster.RasterYSize)
        raster.BuildOverviews("NEAREST", [f for f in OVERVIEWS if longer // f >= 128])


def stack(product: Product, parts: list[Part]) -> Any:
    if len(parts) == 1 and parts[0].band == "TCI":
        return gdal.OpenEx(product.address(parts[0].file), gdal.OF_RASTER | gdal.OF_READONLY)
    # The panchromatic band is finer than the others, but does not make them any sharper.
    usual = next((p for p in parts if p.meaning in ("red", "green", "vv")), parts[0])
    sample = gdal.OpenEx(product.address(usual.file), gdal.OF_RASTER | gdal.OF_READONLY)
    _, across, _, _, _, down = sample.GetGeoTransform()
    raster = gdal.BuildVRT(
        "", [product.address(part.file) for part in parts],
        options=gdal.BuildVRTOptions(
            separate=True, resolution="user", xRes=abs(across), yRes=abs(down), srcNodata=0,
            VRTNodata=0,
        ),
    )  # fmt: skip
    if raster is None or raster.RasterCount != len(parts):
        raise RuntimeError("The bands of this scene do not fit together.")
    for i, part in enumerate(parts, 1):
        band = raster.GetRasterBand(i)
        band.SetDescription(part.band)
        band.SetColorInterpretation(COLOURS.get(part.meaning, gdal.GCI_Undefined))
        band.SetMetadataItem("MEANING", part.meaning, HINTS)
        band.SetMetadataItem("MICROMETRES", str(part.micrometres or ""), HINTS)
        if part.meaning and part.meaning != "classes":
            scale, offset, unit = calibration(product, part)
            band.SetScale(scale)
            band.SetOffset(offset)
            band.SetUnitType(unit)
    set_virtual_overviews(raster, sample)
    return raster


def radar_files(product: Product) -> dict[str, str]:
    """By polarisation, the one that was sent first."""
    files = {m[1].upper(): f for f in product.files if (m := SENTINEL1_BAND.search(f))}
    return dict(sorted(files.items(), key=lambda entry: entry[0] in ("VH", "HV")))


def radar(product: Product) -> Any | None:
    """Sentinel-1 images lie askew and carry only control points, so they are turned north."""
    files = radar_files(product)
    if not files or "_SLC_" in product.name.upper():
        return None  # single looks are complex numbers in strips that do not line up
    turned = [
        gdal.Warp("", product.address(file), format="VRT", dstSRS="EPSG:4326", dstNodata=0)
        for file in files.values()
    ]
    raster = gdal.BuildVRT("", turned, separate=True)
    for i, polarisation in enumerate(files, 1):
        raster.GetRasterBand(i).SetDescription(polarisation)
    raster.SetMetadataItem("LOOK", "radar", HINTS)
    raster.parts_stay_open = turned
    return raster


def open_scene(path: Path, with_classes: bool = True) -> Any:
    """Raises NoPreview when the product holds no image on a regular grid."""
    product = Product(path)
    if parts := [p for p in product.parts() if with_classes or p.meaning != "classes"]:
        raster = stack(product, parts)
        if cloud := about(product)[0].cloud:
            raster.SetMetadataItem("CLOUDS", str(cloud), HINTS)
        return raster
    if (raster := radar(product)) is not None:
        return raster
    raise NoPreview("GeoDaCat reads the description of this product, but cannot draw it.")


def radar_picture(path: Path) -> tuple[bytes, list[tuple[float, float]]] | None:
    """The quicklook of a large Sentinel-1 image, and where its corners lie on Earth.

    Such an image has 400 million pixels and no smaller versions, so drawing it would take too
    long. The quicklook has the same orientation, so the corners of the image are its corners.
    """
    product = Product(path)
    files = radar_files(product)
    if not files or (picture := quicklook(path)) is None:
        return None
    image = gdal.OpenEx(product.address(next(iter(files.values()))), gdal.OF_RASTER)
    width, height = image.RasterXSize, image.RasterYSize
    if max(width, height) <= LARGE_RADAR or image.GetGCPCount() < 4:
        return None
    transform = gdal.GCPsToGeoTransform(image.GetGCPs())
    corners = [
        gdal.ApplyGeoTransform(transform, column, row)
        for column, row in ((0, 0), (width, 0), (width, height), (0, height))
    ]
    return picture, [(float(x), float(y)) for x, y in corners]


def quicklook(path: Path) -> bytes | None:
    """The small picture that comes with a product."""
    product = Product(path)
    wanted = ("quick-look.png", "quicklook.jpg", "quicklook.png", "-ql.jpg")
    for file in product.files:
        if file.lower().endswith(wanted):
            return product.read(file)
    return None


# ---------- what the product says about itself ----------


def step(tag: str) -> str:
    return tag.rpartition("}")[2]


def values(text: str) -> dict[str, list[str]]:
    """All elements of an XML text by their names, without namespaces. Attributes as `@name`."""
    found: dict[str, list[str]] = {}
    if "<!ENTITY" in text[:4000]:
        return found  # could grow without end while it is read
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return found
    for element in root.iter():
        if element.text and element.text.strip():
            found.setdefault(step(element.tag), []).append(element.text.strip())
        for key, value in element.attrib.items():
            found.setdefault(f"@{step(key)}", []).append(value)
    return found


def decimal(found: dict[str, list[str]], *names: str) -> float | None:
    for name in names:
        for value in found.get(name, []):
            try:
                return round(float(value), 3)
            except ValueError:
                continue
    return None


def first(found: dict[str, list[str]], *names: str) -> str | None:
    return next((found[name][0] for name in names if found.get(name)), None)


def of_sentinel2(product: Product) -> Scene:
    main = values(product.text("MTD_MSIL2A.xml", "MTD_MSIL1C.xml") or "")
    tile = values(product.text("MTD_TL.xml") or "")
    zenith = decimal(tile, "ZENITH_ANGLE")  # the sun comes first, then the instrument
    direction = first(main, "SENSING_ORBIT_DIRECTION")
    orbit = decimal(main, "SENSING_ORBIT_NUMBER")
    start = first(main, "PRODUCT_START_TIME")
    return Scene(
        acquired=moment(start.split(".")[0]) if start else None,
        satellite=first(main, "SPACECRAFT_NAME"),
        cloud=decimal(main, "Cloud_Coverage_Assessment"),
        orbit=int(orbit) if orbit else None,
        direction=direction.lower() if direction else None,
        sun_elevation=round(90 - zenith, 2) if zenith is not None else None,
        sun_azimuth=decimal(tile, "AZIMUTH_ANGLE"),
    )


def of_landsat(product: Product) -> Scene:
    text = product.text("_MTL.txt", "_MTL.xml", "_MTL.json") or ""
    pairs = re.findall(r"\"?([A-Z_0-9]+)\"?\s*(?:=|:)\s*\"?([^\"\n,]+)", text)
    pairs += re.findall(r"<([A-Z_0-9]+)>([^<]+)</", text)
    found: dict[str, list[str]] = {}
    for key, value in pairs:
        found.setdefault(key, []).append(value.strip())
    day, time = first(found, "DATE_ACQUIRED"), first(found, "SCENE_CENTER_TIME")
    cloud = decimal(found, "CLOUD_COVER")
    sensor = first(found, "SENSOR_ID")
    return Scene(
        acquired=moment(f"{day}{(time or '').split('.')[0]}") if day else None,
        sensor=sensor.replace("_", "/") if sensor else None,
        cloud=cloud if cloud is not None and cloud >= 0 else None,  # -1: not measured
        sun_elevation=decimal(found, "SUN_ELEVATION"),
        sun_azimuth=decimal(found, "SUN_AZIMUTH"),
    )


def of_manifest(product: Product) -> tuple[Scene, BaseGeometry | None]:
    """Sentinel-1 and Sentinel-3 describe themselves alike, with the outline on Earth."""
    found = values(product.text("manifest.safe", "xfdumanifest.xml") or "")
    start = first(found, "startTime")
    orbit = decimal(found, "relativeOrbitNumber")
    direction = first(found, "pass") or first(found, "@groundTrackDirection")
    scene = Scene(
        acquired=moment(start.split(".")[0]) if start else None,
        orbit=int(orbit) if orbit else None,
        direction=direction.lower() if direction else None,
    )
    outline = None
    if text := first(found, "coordinates", "posList"):
        numbers = [float(n) for n in re.split(r"[\s,]+", text.strip()) if n]
        corners = [(numbers[i + 1], numbers[i]) for i in range(0, len(numbers) - 1, 2)]
        if len(corners) >= 3:
            outline = shapely.make_valid(Polygon(corners))
    return scene, outline


def about(product: Product) -> tuple[Scene, BaseGeometry | None]:
    """From its metadata, and where that is silent, from its name."""
    name, outline = product.name.upper(), None
    if name.startswith("S2"):
        told = of_sentinel2(product)
    elif name.startswith(("S1", "S3")):
        told, outline = of_manifest(product)
    elif name.startswith("L"):
        told = of_landsat(product)
    else:
        told = Scene()
    return told.over(from_name(product.name) or Scene()), outline


def read_scene(path: Path, fmt: Format) -> list[Dataset]:
    product = Product(path)
    scene, outline = about(product)
    parts = product.parts()
    try:
        raster = stack(product, parts) if parts else radar(product)
    except NoPreview:
        raster = None
    if raster is None:
        return [without_image(product, fmt, scene, outline)]
    found = describe(raster, layer="", name=product.name, fmt=fmt)
    if outline is not None and (shape := place_shape(outline, "EPSG:4326")) is not None:
        # The image lies askew, so its own outline says more than the box around it.
        found = replace(found, footprint=shapely.to_wkb(shape, hex=True))
    for band, part in zip(found.facts["bands"], parts, strict=False):
        band |= {"meaning": part.meaning or None, "wavelength": part.micrometres,
                 "file": part.file}  # fmt: skip
    if not parts:
        for band, file in zip(found.facts["bands"], radar_files(product).values(), strict=False):
            band["file"] = file
    found.facts["scene"] = scene.to_json()
    found.facts["picture"] = product.picture()
    return [found]


def without_image(
    product: Product, fmt: Format, scene: Scene, outline: BaseGeometry | None
) -> Dataset:
    crs = Crs(WGS84.to_wkt(), "EPSG:4326")
    shape = place_shape(outline, "EPSG:4326") if outline is not None else None
    place = Place("placed", shape) if shape is not None else Place("no-crs")
    return Dataset(
        layer="", name=product.name, kind="raster", format=fmt.name,
        facts={"scene": scene.to_json(), "has_coordinates": shape is not None, "bands": []},
        **placed(place, crs if shape is not None else None),
    )  # fmt: skip
