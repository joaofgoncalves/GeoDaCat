"""Makes a folder of invented satellite products, laid out like those of ESA and USGS.

python scripts/demo_scenes.py FOLDER
"""

import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np
from demo_data import srs, terrain
from osgeo import gdal

gdal.UseExceptions()
WEST, NORTH = 470_000.0, 4_300_000.0  # UTM zone 29 north, around Lisbon
SIZE = 800
Grid = np.ndarray[Any, Any]
# Reflectance of water, forest, fields, soil, town and burnt land, in ten thousandths.
COLOURS = {
    "B02": (620, 240, 420, 900, 1300, 420), "B03": (520, 420, 760, 1250, 1400, 470),
    "B04": (300, 260, 620, 1800, 1500, 560), "B08": (120, 3100, 3600, 2500, 1900, 900),
    "B8A": (110, 3300, 3800, 2700, 2000, 1000), "B11": (60, 1400, 2100, 3300, 2300, 2300),
    "B12": (40, 650, 1200, 2700, 2100, 2500),
}  # fmt: skip
MTD = """<?xml version="1.0" encoding="UTF-8"?>
<n1:Level-2A_User_Product xmlns:n1="https://psd-14.sentinel2.eo.esa.int/PSD/User_Product_Level-2A.xsd">
 <n1:General_Info><Product_Info>
  <PRODUCT_START_TIME>{start}.024Z</PRODUCT_START_TIME>
  <PROCESSING_LEVEL>Level-2A</PROCESSING_LEVEL>
  <Datatake><SPACECRAFT_NAME>Sentinel-2{unit}</SPACECRAFT_NAME>
   <SENSING_ORBIT_NUMBER>37</SENSING_ORBIT_NUMBER>
   <SENSING_ORBIT_DIRECTION>DESCENDING</SENSING_ORBIT_DIRECTION></Datatake>
 </Product_Info></n1:General_Info>
 <n1:Quality_Indicators_Info><Cloud_Coverage_Assessment>{cloud}</Cloud_Coverage_Assessment>
 </n1:Quality_Indicators_Info>
</n1:Level-2A_User_Product>
"""
TILE = """<?xml version="1.0" encoding="UTF-8"?>
<n1:Level-2A_Tile_ID xmlns:n1="https://psd-14.sentinel2.eo.esa.int/PSD/S2_PDI_Level-2A_Tile_Metadata.xsd">
 <n1:Geometric_Info><Tile_Angles><Mean_Sun_Angle>
  <ZENITH_ANGLE unit="deg">21.5</ZENITH_ANGLE><AZIMUTH_ANGLE unit="deg">137.2</AZIMUTH_ANGLE>
 </Mean_Sun_Angle></Tile_Angles></n1:Geometric_Info>
</n1:Level-2A_Tile_ID>
"""
MTL = """GROUP = LANDSAT_METADATA_FILE
  GROUP = PRODUCT_CONTENTS
    PROCESSING_LEVEL = "L2SP"
  END_GROUP = PRODUCT_CONTENTS
  GROUP = IMAGE_ATTRIBUTES
    SPACECRAFT_ID = "LANDSAT_8"
    SENSOR_ID = "OLI_TIRS"
    WRS_PATH = 204
    WRS_ROW = 33
    DATE_ACQUIRED = {day}
    SCENE_CENTER_TIME = "11:14:02.1234560Z"
    CLOUD_COVER = {cloud}
    SUN_AZIMUTH = 138.51
    SUN_ELEVATION = 57.22
  END_GROUP = IMAGE_ATTRIBUTES
END_GROUP = LANDSAT_METADATA_FILE
END
"""
MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<xfdu:XFDU xmlns:xfdu="urn:ccsds:schema:xfdu:1" xmlns:safe="http://www.esa.int/safe/sentinel-1.0"
 xmlns:s1="http://www.esa.int/safe/sentinel-1.0/sentinel-1" xmlns:gml="http://www.opengis.net/gml">
 <metadataSection>
  <safe:startTime>{start}.251</safe:startTime>
  <safe:relativeOrbitNumber type="start">125</safe:relativeOrbitNumber>
  <s1:pass>ASCENDING</s1:pass>
  <gml:coordinates>{corners}</gml:coordinates>
 </metadataSection>
</xfdu:XFDU>
"""


def land(burnt: bool) -> tuple[Grid, Grid]:
    """Classes of the ground, and its relief. The burnt area lies in the middle."""
    heights = terrain(np.random.default_rng(11))[:SIZE, :SIZE]
    other = terrain(np.random.default_rng(12))[:SIZE, :SIZE]
    ground = np.digitize(other, np.percentile(other, (45, 80, 93))) + 1
    ground[heights < np.percentile(heights, 22)] = 0
    if burnt:
        down, across = np.mgrid[:SIZE, :SIZE]
        near = np.hypot(across - SIZE * 0.55, (down - SIZE * 0.5) * 1.4) < 150 + heights / 4
        ground[near & (ground > 0)] = 5
    return ground, heights


def band(name: str, ground: Grid, heights: Grid, season: float, clouds: Grid) -> Grid:
    random = np.random.default_rng(len(name) + ord(name[-1]))
    values = np.array(COLOURS[name], dtype=np.float32)[ground] * season
    values = values * (1 + np.gradient(heights)[1] / 30) + random.normal(0, 25, ground.shape)
    values = values * (1 - clouds) + 8200 * clouds
    return np.asarray(values.clip(1, 12000) + 1000, dtype=np.uint16)  # as ESA does since 2022


def clouds_of(share: float, seed: int) -> Grid:
    if share < 5:
        return np.zeros((SIZE, SIZE), dtype=np.float32)
    field = terrain(np.random.default_rng(seed))[:SIZE, :SIZE]
    edge = np.percentile(field, 100 - share)
    return np.asarray(np.clip((field - edge) / 40, 0, 1), dtype=np.float32)


def write(path: Path, data: Grid, pixel: float, driver: str, options: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    kind = gdal.GDT_Byte if data.dtype == np.uint8 else gdal.GDT_UInt16
    ds = gdal.GetDriverByName("MEM").Create("", data.shape[1], data.shape[0], 1, kind)
    ds.SetGeoTransform((WEST, pixel, 0, NORTH, 0, -pixel))
    ds.SetSpatialRef(srs(32629))
    ds.GetRasterBand(1).WriteArray(data)
    gdal.GetDriverByName(driver).CreateCopy(str(path), ds, options=options)


def sentinel2(root: Path, unit: str, start: str, cloud: float, season: float, burnt: bool) -> Path:
    name = f"S2{unit}_MSIL2A_{start}_N0509_R037_T29SMC_{start[:8]}T180000"
    ground, heights = land(burnt)
    clouds = clouds_of(cloud, int(start[4:8]))
    product = root / f"{name}.SAFE"
    granule = product / "GRANULE" / f"L2A_T29SMC_A041234_{start}"
    lossless = ["QUALITY=100", "REVERSIBLE=YES"]
    for number in COLOURS:
        data = band(number, ground, heights, season, clouds)
        for metres in (10, 20) if number in ("B02", "B03", "B04", "B08") else (20,):
            step = metres // 10
            file = f"IMG_DATA/R{metres}m/T29SMC_{start}_{number}_{metres}m.jp2"
            write(granule / file, data[::step, ::step], metres, "JP2OpenJPEG", lossless)
    classes = np.array([6, 4, 5, 5, 5, 5], dtype=np.uint8)[ground]
    classes[clouds > 0.4] = 9
    write(granule / f"IMG_DATA/R20m/T29SMC_{start}_SCL_20m.jp2", classes[::2, ::2], 20,
          "JP2OpenJPEG", lossless)  # fmt: skip
    iso = f"{start[:4]}-{start[4:6]}-{start[6:8]}T{start[9:11]}:{start[11:13]}:{start[13:]}"
    text = MTD.format(start=iso, unit=unit, cloud=cloud)
    (product / "MTD_MSIL2A.xml").write_text(text, encoding="utf-8")
    (product / "manifest.safe").write_text("<xfdu/>", encoding="utf-8")
    (granule / "MTD_TL.xml").write_text(TILE, encoding="utf-8")
    return product


def landsat(root: Path, day: str, cloud: float) -> None:
    ground, heights = land(burnt=False)
    clouds = clouds_of(cloud, int(day[5:7]))
    name = f"LC08_L2SP_204033_{day.replace('-', '')}_20230901_02_T1"
    names = {"B2": "B02", "B3": "B03", "B4": "B04", "B5": "B8A", "B6": "B11", "B7": "B12"}
    for own, alike in names.items():
        data = band(alike, ground, heights, 0.9, clouds)[::3, ::3] * 3 + 4000
        write(root / f"{name}_SR_{own}.TIF", data, 30, "GTiff", ["COMPRESS=DEFLATE"])
    quality = np.full((SIZE // 3, SIZE // 3), 21824, dtype=np.uint16)
    write(root / f"{name}_QA_PIXEL.TIF", quality, 30, "GTiff", ["COMPRESS=DEFLATE"])
    (root / f"{name}_MTL.txt").write_text(MTL.format(day=day, cloud=cloud), encoding="ascii")


def sentinel1(root: Path) -> None:
    start = "20230715T183011"
    name = f"S1A_IW_GRDH_1SDV_{start}_20230715T183036_049435_05F1C3_7A2B"
    ground, _ = land(burnt=True)
    random = np.random.default_rng(3)
    places = [(-9.62, 38.95), (-8.95, 39.06), (-8.84, 38.60), (-9.50, 38.49)]
    echoes = {"vv": (40, 210, 170, 130, 420, 120), "vh": (18, 110, 70, 45, 160, 40)}
    for polarisation, levels in echoes.items():
        data = np.array(levels, dtype=np.float32)[ground] * random.gamma(4, 0.25, ground.shape)
        ds = gdal.GetDriverByName("MEM").Create("", SIZE, SIZE, 1, gdal.GDT_UInt16)
        ds.GetRasterBand(1).WriteArray(data.clip(1, 4000).astype(np.uint16))
        pixels = ((0, 0), (SIZE, 0), (SIZE, SIZE), (0, SIZE))
        points = [gdal.GCP(x, y, 0, c, r) for (x, y), (c, r) in zip(places, pixels, strict=True)]
        ds.SetGCPs(points, srs(4326))
        file = root / f"{name}.SAFE/measurement/s1a-iw-grd-{polarisation}-{start.lower()}-001.tiff"
        file.parent.mkdir(parents=True, exist_ok=True)
        gdal.GetDriverByName("GTiff").CreateCopy(str(file), ds, options=["COMPRESS=DEFLATE"])
    # The small picture that comes with every product, in the orientation of the image.
    (root / f"{name}.SAFE/preview").mkdir(exist_ok=True)
    small = gdal.GetDriverByName("MEM").Create("", 200, 200, 3, gdal.GDT_Byte)
    grey = np.array((10, 120, 90, 70, 250, 60), dtype=np.uint8)[ground][::4, ::4]
    for i in range(3):
        small.GetRasterBand(i + 1).WriteArray(grey)
    picture = root / f"{name}.SAFE/preview/quick-look.png"
    gdal.GetDriverByName("PNG").CreateCopy(str(picture), small, options=["WRITE_EXIF=NO"])
    corners = " ".join(f"{lat},{lon}" for lon, lat in places)
    text = MANIFEST.format(start="2023-07-15T18:30:11", corners=corners)
    (root / f"{name}.SAFE/manifest.safe").write_text(text, encoding="utf-8")


def build(root: Path) -> None:
    sentinel2(root / "Sentinel-2", "A", "20230604T112121", 1.2, 1.1, burnt=False)
    cloudy = sentinel2(root / "Sentinel-2", "B", "20230714T112119", 34.5, 1.0, burnt=False)
    sentinel2(root / "Sentinel-2", "A", "20230818T112121", 0.3, 0.9, burnt=True)
    # Many people keep products as they were downloaded.
    shutil.make_archive(str(cloudy).removesuffix(".SAFE"), "zip", cloudy.parent, cloudy.name)
    shutil.rmtree(cloudy)
    landsat(root / "Landsat", "2022-08-22", 2.75)
    sentinel1(root / "Sentinel-1")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
