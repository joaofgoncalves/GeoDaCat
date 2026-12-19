"""Makes a small folder of believable spatial data, invented from random numbers.

python scripts/demo_data.py FOLDER

For trying the interface, for the browser test and for pictures in the documentation.
"""

import sys
from pathlib import Path
from typing import Any

import numpy as np
from osgeo import gdal, ogr, osr

gdal.UseExceptions()
PIXEL = 25.0
SIZE = 800
WEST, NORTH = -98_000.0, -88_000.0  # EPSG:3763, around Lisbon

ISO = """<?xml version="1.0" encoding="UTF-8"?>
<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd"
                 xmlns:gco="http://www.isotc211.org/2005/gco">
  <gmd:language><gco:CharacterString>eng</gco:CharacterString></gmd:language>
  <gmd:contact><gmd:CI_ResponsibleParty>
    <gmd:organisationName><gco:CharacterString>Example Mapping Office</gco:CharacterString></gmd:organisationName>
  </gmd:CI_ResponsibleParty></gmd:contact>
  <gmd:identificationInfo><gmd:MD_DataIdentification>
    <gmd:citation><gmd:CI_Citation>
      <gmd:title><gco:CharacterString>Digital terrain model, 25 m</gco:CharacterString></gmd:title>
      <gmd:date><gmd:CI_Date><gmd:date><gco:Date>2021-06-30</gco:Date></gmd:date></gmd:CI_Date></gmd:date>
    </gmd:CI_Citation></gmd:citation>
    <gmd:abstract><gco:CharacterString>Invented terrain heights for trying GeoDaCat. Do not use it for real work.</gco:CharacterString></gmd:abstract>
    <gmd:descriptiveKeywords><gmd:MD_Keywords>
      <gmd:keyword><gco:CharacterString>elevation</gco:CharacterString></gmd:keyword>
      <gmd:keyword><gco:CharacterString>terrain</gco:CharacterString></gmd:keyword>
    </gmd:MD_Keywords></gmd:descriptiveKeywords>
  </gmd:MD_DataIdentification></gmd:identificationInfo>
</gmd:MD_Metadata>
"""  # noqa: E501
QMD = """<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.44">
  <title>Municipal roads</title>
  <abstract>Invented road network, classified by importance.</abstract>
  <keywords vocabulary="gmd:topicCategory"><keyword>Transportation</keyword></keywords>
  <contact><name>GIS team</name><organization>Example Town Hall</organization></contact>
  <license>CC0</license>
</qgis>
"""


def terrain(random: np.random.Generator) -> np.ndarray[Any, Any]:
    """Random waves with less height at shorter wavelengths, like real hills."""
    frequency = np.hypot(*np.meshgrid(np.fft.fftfreq(SIZE), np.fft.fftfreq(SIZE)))
    frequency[0, 0] = 1
    waves = np.fft.fft2(random.normal(size=(SIZE, SIZE))) / frequency**1.9
    heights = np.real(np.fft.ifft2(waves))
    heights = (heights - heights.min()) / (heights.max() - heights.min())
    return np.asarray(heights**1.4 * 520 - 25, dtype=np.float32)


def srs(epsg: int) -> Any:
    result = osr.SpatialReference()
    result.ImportFromEPSG(epsg)
    result.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return result


def raster(
    path: Path, bands: list[Any], kind: int, nodata: float | None = None, colours: Any = None
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    options = ["COMPRESS=DEFLATE", "TILED=YES"]
    ds = gdal.GetDriverByName("GTiff").Create(str(path), SIZE, SIZE, len(bands), kind, options)
    ds.SetSpatialRef(srs(3763))
    ds.SetGeoTransform((WEST, PIXEL, 0, NORTH, 0, -PIXEL))
    if colours:
        ds.GetRasterBand(1).SetColorTable(colours)
    for number, values in enumerate(bands, 1):
        ds.GetRasterBand(number).WriteArray(values)
        if nodata is not None:
            ds.GetRasterBand(number).SetNoDataValue(nodata)
    ds = None


def vector(path: Path, driver: str, layers: dict[str, list[tuple[str, str]]], epsg: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ds = gdal.GetDriverByName(driver).Create(str(path), 0, 0, 0, gdal.GDT_Unknown)
    for name, features in layers.items():
        kind = ogr.CreateGeometryFromWkt(features[0][1]).GetGeometryType()
        layer = ds.CreateLayer(name, srs(epsg), kind)
        layer.CreateField(ogr.FieldDefn("name", ogr.OFTString))
        layer.CreateField(ogr.FieldDefn("class", ogr.OFTInteger))
        for number, (label, shape) in enumerate(features):
            feature = ogr.Feature(layer.GetLayerDefn())
            feature.SetField("name", label)
            feature.SetField("class", number % 4)
            feature.SetGeometry(ogr.CreateGeometryFromWkt(shape))
            layer.CreateFeature(feature)
        layer = feature = None
    ds = None


def road(random: np.random.Generator, heading: float) -> str:
    x, y = random.uniform(0.1, 0.9, 2) * SIZE * PIXEL
    points = []
    for _ in range(40):
        points.append(f"{WEST + x:.1f} {NORTH - y:.1f}")
        heading += random.normal(0, 0.25)
        x, y = x + 350 * np.cos(heading), y + 350 * np.sin(heading)
        if not (0 < x < SIZE * PIXEL and 0 < y < SIZE * PIXEL):
            break
    return f"LINESTRING ({', '.join(points)})" if len(points) > 1 else road(random, heading)


def parcels(random: np.random.Generator) -> list[tuple[str, str]]:
    """A bent grid of fields."""
    found = []
    lines = np.linspace(0, 6000, 25)
    bend = random.normal(0, 45, (25, 25, 2))
    for i in range(24):
        for j in range(24):
            if random.random() < 0.12:
                continue
            ring = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1), (i, j)]
            text = ", ".join(
                f"{WEST + 7000 + lines[a] + bend[a, b, 0]:.1f} "
                f"{NORTH - 8000 - lines[b] + bend[a, b, 1]:.1f}"
                for a, b in ring
            )
            found.append((f"Parcel {i}-{j}", f"POLYGON (({text}))"))
    return found


def plots(folder: Path, random: np.random.Generator) -> None:
    """Pictures from a statistics program. They are rasters, but show no map."""
    folder.mkdir(parents=True, exist_ok=True)
    picture = np.full((3, 360, 480), 255, dtype=np.uint8)
    picture[:, 320, 40:460] = picture[:, 20:320, 40] = 60
    for x, y in zip(random.uniform(50, 450, 300), random.normal(170, 45, 300), strict=True):
        if 20 < y < 315:
            picture[0, int(y) : int(y) + 4, int(x) : int(x) + 4] = 40
    for name, driver in (("Residuals_plot.tif", "GTiff"), ("Histogram.png", "PNG")):
        memory = gdal.GetDriverByName("MEM").Create("", 480, 360, 3, gdal.GDT_Byte)
        memory.WriteArray(picture)
        memory.GetRasterBand(1).ComputeStatistics(False)
        gdal.GetDriverByName(driver).CreateCopy(str(folder / name), memory)
    # Programs such as QGIS leave such a file beside every image they have shown.
    (folder / "Histogram.png.aux.xml").write_text("<PAMDataset></PAMDataset>")


def build(root: Path) -> None:
    random = np.random.default_rng(7)
    heights = terrain(random)
    sea = heights < 0
    raster(root / "Elevation/DTM_25m_2021.tif", [np.where(sea, -9999, heights)],
           gdal.GDT_Float32, -9999)  # fmt: skip
    (root / "Elevation/DTM_25m_2021.xml").write_text(ISO, encoding="utf-8")

    noise = random.normal(0, 6, (SIZE, SIZE))
    green = 95 + heights / 6 + noise
    shade = np.gradient(heights)[1] * 6
    image = []
    for water, land in ((34, green * 0.95), (72, green), (104, green * 0.62)):
        image.append(np.where(sea, water, land + shade).clip(0, 255).astype(np.uint8))
    raster(root / "Imagery/Orthophoto_2023.tif", image, gdal.GDT_Byte)
    scene = []
    for brightness in (1.2, 1.8, 2.1, 6.0):
        band = np.where(sea, 250, 600 + heights * brightness) + noise * 12
        scene.append(band.clip(0).astype(np.uint16))
    raster(root / "Imagery/Satellite_scene_20230714.tif", scene, gdal.GDT_UInt16)

    classes = np.digitize(heights + random.normal(0, 8, heights.shape), [0, 40, 110, 200, 320])
    table = gdal.ColorTable()
    for value, colour in enumerate(
        ((120, 170, 210), (205, 92, 92), (236, 214, 130), (160, 196, 110), (84, 142, 84),
         (150, 140, 130))
    ):  # fmt: skip
        table.SetColorEntry(value, colour)
    raster(root / "Land cover/Land_cover_2018.tif", [classes.astype(np.uint8)], gdal.GDT_Byte,
           colours=table)  # fmt: skip

    roads = [(f"Road {i}", road(random, random.uniform(0, 6.3))) for i in range(60)]
    vector(root / "Town hall/Roads.shp", "ESRI Shapefile", {"Roads": roads}, 3763)
    (root / "Town hall/Roads.qmd").write_text(QMD, encoding="utf-8")
    trees = [(f"Tree {i}", f"POINT ({WEST + 9000 + random.normal(0, 1500):.1f} "
              f"{NORTH - 11000 + random.normal(0, 1500):.1f})") for i in range(900)]  # fmt: skip
    vector(root / "Town hall/Town.gpkg", "GPKG", {"Parcels": parcels(random), "Trees": trees}, 3763)
    stations = [(f"Station {i}", f"POINT ({random.uniform(-9.2, -9.0):.5f} "
                 f"{random.uniform(38.65, 38.85):.5f})") for i in range(14)]  # fmt: skip
    vector(root / "Sensors/Weather_stations.geojson", "GeoJSON", {"stations": stations}, 4326)
    plots(root / "Analysis", random)
    (root / "Sensors/Broken_download.tif").write_bytes(b"II*\x00" + b"\xff" * 400)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
