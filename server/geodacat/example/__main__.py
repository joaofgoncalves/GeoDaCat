"""Makes the island: python -m geodacat.example FOLDER

It lies in the open Atlantic, where there is no land, so that nobody takes it for a real place.
Seen from above it is a cat. It is always the same.
"""

import heapq
import struct
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
from osgeo import gdal, ogr, osr
from PIL import Image, ImageDraw

from geodacat.libraries import use_own_files

EPSG = 32623
SIZE, PIXEL = 1200, 10.0
WEST, NORTH = 494_000.0, 3_436_000.0
NODATA = -9999.0
# The outline of the icon, on its square of 32, as curves of three points.
START = (5.0, 4.2)
CURVES = (
    ((8.6, 5.8), (11.6, 8.8)), ((16, 7.9), (20.4, 8.8)), ((23.4, 5.8), (27, 4.2)),
    ((28.4, 10.6), (28, 17)), ((25.8, 26.6), (16, 28)), ((6.2, 26.6), (4, 17)),
    ((3.6, 10.6), (5, 4.2)),
)  # fmt: skip
EYES = ((11.4, 17.0), (20.6, 17.0))
VILLAGES = (
    "Port Whisker",
    "Tabby Bay",
    "Northear",
    "Lakeside",
    "Southpaw",
    "High Tail",
    "Purrdale",
)
CLASSES = {
    1: ("Water", (124, 172, 210)),
    2: ("Built-up", (201, 94, 84)),
    3: ("Farmland", (238, 214, 132)),
    4: ("Grassland", (176, 206, 122)),
    5: ("Forest", (74, 130, 78)),
    6: ("Bare rock", (160, 152, 144)),
    7: ("Sand", (240, 228, 188)),
}
ISO = """<?xml version="1.0" encoding="UTF-8"?>
<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd"
                 xmlns:gco="http://www.isotc211.org/2005/gco">
  <gmd:language><gco:CharacterString>eng</gco:CharacterString></gmd:language>
  <gmd:contact><gmd:CI_ResponsibleParty>
    <gmd:organisationName><gco:CharacterString>Example Mapping Office</gco:CharacterString></gmd:organisationName>
  </gmd:CI_ResponsibleParty></gmd:contact>
  <gmd:identificationInfo><gmd:MD_DataIdentification>
    <gmd:citation><gmd:CI_Citation>
      <gmd:title><gco:CharacterString>Heights of the example island</gco:CharacterString></gmd:title>
      <gmd:date><gmd:CI_Date><gmd:date><gco:Date>2023-05-30</gco:Date></gmd:date></gmd:CI_Date></gmd:date>
    </gmd:CI_Citation></gmd:citation>
    <gmd:abstract><gco:CharacterString>Terrain model in steps of 10 m. The island is invented, for trying GeoDaCat.</gco:CharacterString></gmd:abstract>
    <gmd:descriptiveKeywords><gmd:MD_Keywords>
      <gmd:keyword><gco:CharacterString>elevation</gco:CharacterString></gmd:keyword>
      <gmd:keyword><gco:CharacterString>terrain</gco:CharacterString></gmd:keyword>
    </gmd:MD_Keywords></gmd:descriptiveKeywords>
  </gmd:MD_DataIdentification></gmd:identificationInfo>
</gmd:MD_Metadata>
"""  # noqa: E501
QMD = """<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.44">
  <title>Roads of the example island</title>
  <abstract>Main and local roads between the villages. The island is invented, for trying GeoDaCat.</abstract>
  <keywords vocabulary="gmd:topicCategory"><keyword>Transportation</keyword></keywords>
  <contact><organization>Example Mapping Office</organization></contact>
  <license>CC0</license>
</qgis>
"""  # noqa: E501
README = """This island is invented. GeoDaCat made these files for you to try things out.

Change, move or delete them as you like. To get rid of them, remove the source
"Example island" in GeoDaCat, then delete this folder.
"""

Array = Any
Cell = tuple[int, int]
Point = tuple[float, float]


# ---------- the island ----------


def smooth(values: Array, width: float) -> Array:
    """Blurs by so many cells, over the edge to the other side, where there is only sea."""
    reach = np.fft.fftfreq(len(values))
    down, across = np.meshgrid(reach, reach, indexing="ij")
    keep = np.exp(-2 * (np.pi * width) ** 2 * (down**2 + across**2))
    return np.real(np.fft.ifft2(np.fft.fft2(values) * keep))


def hills(random: np.random.Generator, roughness: float) -> Array:
    """Waves with less height at shorter wavelengths, like real hills, from 0 to 1."""
    reach = np.fft.fftfreq(SIZE)
    length = np.hypot(*np.meshgrid(reach, reach))
    length[0, 0] = 1
    waves = np.fft.fft2(random.normal(size=(SIZE, SIZE))) / length**roughness
    found = np.real(np.fft.ifft2(waves))
    return (found - found.min()) / (found.max() - found.min())


def outline() -> list[Point]:
    """The head of the cat, in cells."""
    points, start = [], START
    for bend, end in CURVES:
        for t in np.linspace(0, 1, 24, endpoint=False):
            points.append(tuple(
                ((1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * c) * SIZE / 32
                for a, b, c in zip(start, bend, end, strict=True)
            ))  # fmt: skip
        start = end
    return points  # type: ignore[return-value]


class Island:
    def __init__(self) -> None:
        self.random = random = np.random.default_rng(9)
        sketch = Image.new("L", (SIZE, SIZE))
        ImageDraw.Draw(sketch).polygon(outline(), fill=1)
        head = np.asarray(sketch, dtype=np.float64)
        rough, fine = hills(random, 1.9), hills(random, 1.35)
        bays = hills(random, 1.55)
        coast = smooth(head, 20) + (bays - np.median(bays)) * 1.1 + (fine - 0.5) * 0.3
        self.land = land = (coast > 0.5) & (smooth(head, 30) > 0.1)
        inland = smooth(land.astype(float), 75)
        heights = (inland**2.4) * (60 + 1150 * rough**1.7) + np.clip(coast - 0.5, 0, 0.4) * 30
        down, across = np.mgrid[0:SIZE, 0:SIZE]
        self.lakes = np.zeros_like(land)
        for x, y in EYES:
            away = np.hypot(across - x * SIZE / 32, down - y * SIZE / 32) + (fine - 0.5) * 40
            level = float(np.percentile(heights[away < 110], 8))
            shore = np.clip((away - 58) / 90, 0, 1)
            heights = np.where(away < 148, level + (heights - level) * shore**1.5, heights)
            self.lakes |= away < 58
        self.heights = np.where(land, np.maximum(heights, 0.4), 0).astype(np.float32)
        self.dry = land & ~self.lakes
        slopes = np.gradient(smooth(self.heights, 2), PIXEL)
        self.shade = np.clip(0.78 + 1.5 * (slopes[0] + slopes[1]) / np.sqrt(2), 0.35, 1.25)
        self.steep = np.hypot(*slopes)
        self.wood, self.patches = hills(random, 1.7), hills(random, 1.5)
        self.villages = self._villages()
        self.roads = self._roads()
        self.buildings = self._buildings()
        self.cover = self._cover()

    def _villages(self) -> list[Cell]:
        """Flat places near the water, well apart."""
        water = smooth((~self.dry).astype(float), 22)
        flat = 1 / (1 + 14 * smooth(self.steep, 12))
        good = np.where(self.dry & (water < 0.4), flat * (0.25 + water), 0)
        found: list[Cell] = []
        down, across = np.mgrid[0:SIZE, 0:SIZE]
        for _ in VILLAGES:
            row, column = np.unravel_index(int(np.argmax(good)), good.shape)
            found.append((int(row), int(column)))
            good = np.where(np.hypot(down - row, across - column) < 230, 0, good)
        return found

    def _roads(self) -> list[tuple[bool, list[Cell]]]:
        """From village to village, around the steep places. Main roads are the first three."""
        step = 8
        height, dry = self.heights[::step, ::step], self.dry[::step, ::step]
        grounds = np.argwhere(dry)
        villages = [
            tuple(int(n) for n in grounds[np.abs(grounds * step - at).sum(axis=1).argmin()])
            for at in self.villages
        ]
        net = {villages[0]}
        roads: list[tuple[bool, list[Cell]]] = []
        missing = set(villages[1:])
        while missing:
            costs, before = dict.fromkeys(net, 0.0), {}
            queue = [(0.0, cell) for cell in sorted(net)]
            while queue:
                cost, cell = heapq.heappop(queue)
                if cell in missing:
                    break
                if cost > costs[cell]:
                    continue
                row, column = cell
                for y, x in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
                    beside = row + y, column + x
                    if not dry[beside]:
                        continue
                    way = float(np.hypot(y, x))
                    climb = abs(float(height[beside] - height[cell])) / (way * step * PIXEL)
                    total = cost + way * (1 + (climb * 14) ** 2)
                    if total < costs.get(beside, np.inf):
                        costs[beside], before[beside] = total, cell
                        heapq.heappush(queue, (total, beside))
            else:
                break  # an island of its own
            missing.discard(cell)
            path = [cell]
            while path[-1] in before:
                path.append(before[path[-1]])
            net.update(path)
            roads.append((len(roads) < 3, [(y * step, x * step) for y, x in path]))
        return roads

    def _buildings(self) -> list[tuple[int, Array]]:
        """Rows of houses, fewer towards the edge: the village, and the corners in cells."""
        random, found = self.random, []
        for number, (row, column) in enumerate(self.villages):
            size = 9 if number < 2 else 5
            turn = random.uniform(0, np.pi)
            axes = np.array([[np.cos(turn), np.sin(turn)], [-np.sin(turn), np.cos(turn)]])
            for i in range(-size, size + 1):
                for j in range(-size, size + 1):
                    if random.random() < np.hypot(i, j) / size - 0.1 or (i, j) == (0, 0):
                        continue
                    middle = np.array([j * 4.6, i * 3.6]) + random.normal(0, 0.35, 2)
                    half = random.uniform((0.5, 0.45), (1.2, 0.8))
                    signs = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)])
                    corners = (middle + signs * half) @ axes + (column, row)
                    across, down = corners.round().astype(int).T
                    if self.dry[down, across].all():
                        found.append((number, corners))
        return found

    def _cover(self) -> Array:
        near = np.zeros((SIZE, SIZE))
        for row, column in self.villages:
            near[row, column] = 1
        near = smooth(near, 45)
        near /= near.max()
        cover = np.full((SIZE, SIZE), 4, dtype=np.uint8)
        cover[(self.wood > 0.47) & (self.heights > 25)] = 5
        cover[(near + (self.patches - 0.5) * 0.9 > 0.17) & (self.steep < 0.22) & (near > 0.01)] = 3
        cover[(self.steep > 0.6) | (self.heights + self.patches * 160 > 560)] = 6
        cover[(smooth(self.land.astype(float), 5) < 0.72) & (self.steep < 0.12)] = 7
        plan = Image.fromarray(cover)
        pen = ImageDraw.Draw(plan)
        for _, corners in self.buildings:
            x, y = corners.mean(axis=0)
            pen.ellipse((x - 3, y - 3, x + 3, y + 3), fill=2)
        return np.where(self.dry, np.asarray(plan), 1).astype(np.uint8)

    def streams(self) -> list[list[Cell]]:
        """Where the rain runs to the sea: every cell drains to the one it was reached from."""
        step = 10
        height = self.heights[::step, ::step] + self.random.random((SIZE // step, SIZE // step))
        dry = self.dry[::step, ::step]
        rows, columns = dry.shape
        below: dict[Cell, Cell] = {}
        order: list[Cell] = []
        queue = [(0.0, (int(y), int(x))) for y, x in np.argwhere(~dry)]
        heapq.heapify(queue)
        while queue:
            level, cell = heapq.heappop(queue)
            order.append(cell)
            for y, x in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
                beside = cell[0] + y, cell[1] + x
                if not (0 <= beside[0] < rows and 0 <= beside[1] < columns):
                    continue
                if dry[beside] and beside not in below:
                    below[beside] = cell
                    heapq.heappush(queue, (max(level, float(height[beside])), beside))
        rain = dict.fromkeys(order, 1)
        for cell in reversed(order):
            if cell in below:
                rain[below[cell]] += rain[cell]
        used: set[Cell] = set()
        found = []
        for cell in reversed(order):  # from the top
            if rain[cell] < 45 or cell in used or cell not in below:
                continue
            path = [cell]
            while path[-1] in below and path[-1] not in used:
                used.add(path[-1])
                path.append(below[path[-1]])
            if len(path) > 5:
                found.append([(y * step, x * step) for y, x in path])
        return found


# ---------- files ----------


def srs(epsg: int) -> Any:
    result = osr.SpatialReference()
    result.ImportFromEPSG(epsg)
    result.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return result


def place(x: float, y: float) -> Point:
    """From cells to metres."""
    return WEST + float(x) * PIXEL, NORTH - float(y) * PIXEL


def words(points: Iterable[Point]) -> str:
    return ", ".join(f"{x:.2f} {y:.2f}" for x, y in points)


def rounded(path: list[Cell]) -> str:
    """A line through cells, with its corners cut twice."""
    points = np.array([place(x, y) for y, x in path])
    for _ in range(3):
        near, far = points[:-1] * 0.75 + points[1:] * 0.25, points[:-1] * 0.25 + points[1:] * 0.75
        middle = np.stack([near, far], axis=1).reshape(-1, 2)
        points = np.vstack([points[:1], middle, points[-1:]])
    line = ogr.CreateGeometryFromWkt(f"LINESTRING ({words(points)})")
    return str(line.Simplify(2).ExportToWkt())


def raster(
    path: Path, bands: list[Array], pixel: float, about: str, taken: str, *options: str,
    names: tuple[str, ...] = (), nodata: float | None = None, classes: bool = False,
) -> None:  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    kind = {"uint8": gdal.GDT_Byte, "uint16": gdal.GDT_UInt16, "float32": gdal.GDT_Float32}
    high, wide = bands[0].shape
    ds = gdal.GetDriverByName("GTiff").Create(
        str(path), wide, high, len(bands), kind[bands[0].dtype.name],
        ["TILED=YES", *(options or ("COMPRESS=DEFLATE", "PREDICTOR=2"))],
    )  # fmt: skip
    ds.SetSpatialRef(srs(EPSG))
    ds.SetGeoTransform((WEST, pixel, 0, NORTH, 0, -pixel))
    ds.SetMetadata({
        "TIFFTAG_IMAGEDESCRIPTION": f"{about} The island is invented, for trying GeoDaCat.",
        "TIFFTAG_ARTIST": "Example Mapping Office", "TIFFTAG_DATETIME": taken,
    })  # fmt: skip
    if classes:
        table = gdal.ColorTable()
        for value, (_, colour) in CLASSES.items():
            table.SetColorEntry(value, colour)
        ds.GetRasterBand(1).SetColorTable(table)
        ds.GetRasterBand(1).SetCategoryNames(["", *(name for name, _ in CLASSES.values())])
    for number, values in enumerate(bands, 1):
        band = ds.GetRasterBand(number)
        if nodata is not None:
            band.SetNoDataValue(nodata)
        if names:
            band.SetDescription(names[number - 1])
        band.WriteArray(values)
    ds = band = None


FIELDS = {str: ogr.OFTString, int: ogr.OFTInteger, float: ogr.OFTReal}


def layer(ds: Any, name: str, features: list[tuple[str, dict[str, Any]]], epsg: int = EPSG) -> None:
    kind = ogr.CreateGeometryFromWkt(features[0][0]).GetGeometryType()
    made = ds.CreateLayer(name, srs(epsg), kind)
    for field, value in features[0][1].items():
        made.CreateField(ogr.FieldDefn(field, FIELDS[type(value)]))
    made.StartTransaction()
    for shape, values in features:
        feature = ogr.Feature(made.GetLayerDefn())
        for field, value in values.items():
            feature.SetField(field, value)
        feature.SetGeometry(ogr.CreateGeometryFromWkt(shape))
        made.CreateFeature(feature)
    made.CommitTransaction()


def vector(path: Path, driver: str) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    return gdal.GetDriverByName(driver).Create(str(path), 0, 0, 0, gdal.GDT_Unknown)


def pictures(root: Path, island: Island) -> None:
    random = island.random
    shades = {1: (38, 78, 104), 2: (150, 128, 112), 3: (168, 158, 104), 4: (118, 136, 80),
              5: (56, 84, 52), 6: (138, 130, 122), 7: (206, 194, 160)}  # fmt: skip
    table = np.zeros((8, 3))
    for value, shade in shades.items():
        table[value] = shade
    grain = (smooth(random.normal(size=(SIZE, SIZE)), 0.8) * 22)[..., None]
    lit = np.where(island.dry, island.shade, 1)[..., None]
    fields = np.where(island.cover == 3, (island.wood * 90 % 5 - 2) * 9, 0)[..., None]
    photo = (table[island.cover] + fields + np.where(island.dry[..., None], grain, 0)) * lit
    picture = Image.fromarray(photo.clip(0, 255).astype(np.uint8)).resize((SIZE * 2,) * 2, 3)
    pen = ImageDraw.Draw(picture)
    for is_main, path in island.roads:
        pen.line([(x * 2, y * 2) for y, x in path], fill=(176, 172, 164), width=3 if is_main else 2)
    for number, (_, corners) in enumerate(island.buildings):
        roof = ((176, 92, 70), (188, 112, 84), (150, 146, 144))[number % 3]
        pen.polygon([tuple(corner) for corner in corners * 2], fill=roof)
    raster(root / "Imagery/Aerial_photo_2024.tif", list(np.asarray(picture).transpose(2, 0, 1)),
           PIXEL / 2, "Aerial photo in steps of 5 m.", "2024:06:18 11:20:00",
           "COMPRESS=JPEG", "JPEG_QUALITY=88", "PHOTOMETRIC=YCBCR")  # fmt: skip

    # Two summers, to compare. A fire took a part of the forest between them.
    ground = hills(random, 2.2)
    burnt = (ground > np.percentile(ground, 82)) & (island.cover == 5)
    light = {1: (420, 300, 160, 60), 2: (1300, 1400, 1500, 2000), 3: (700, 1000, 1100, 2900),
             4: (500, 850, 760, 3100), 5: (260, 480, 300, 3400), 6: (1100, 1250, 1400, 1900),
             7: (1900, 2200, 2500, 3000)}  # fmt: skip
    for day, fire in (("2018-07-14", False), ("2024-07-11", True)):
        bands = []
        for number in range(4):
            values = np.zeros(8)
            for value, reflected in light.items():
                values[value] = reflected[number]
            scene = values[island.cover]
            if fire:
                scene = np.where(burnt, (380, 420, 520, 900)[number], scene)
            scene = scene * lit[..., 0] * (1 + 0.25 * (island.wood - 0.5))
            scene = scene.reshape(SIZE // 2, 2, SIZE // 2, 2).mean(axis=(1, 3))
            bands.append((scene + random.normal(0, 14, scene.shape)).clip(1).astype(np.uint16))
        raster(root / f"Imagery/Satellite_{day}.tif", bands, PIXEL * 2,
               "Satellite scene in steps of 20 m.", f"{day.replace('-', ':')} 11:21:00",
               names=("Blue", "Green", "Red", "Near infrared"))  # fmt: skip


def shapes(root: Path, island: Island) -> None:
    random = island.random
    roads = vector(root / "Transport/Roads.shp", "ESRI Shapefile")
    layer(roads, "Roads", [
        (rounded(path), {
            "name": f"Road {number}", "class": "Main road" if is_main else "Local road",
            "lanes": 2 if is_main else 1,
        }) for number, (is_main, path) in enumerate(island.roads, 1)
    ])  # fmt: skip
    roads = None
    (root / "Transport/Roads.qmd").write_text(QMD, encoding="utf-8")

    town = vector(root / "Island.gpkg", "GPKG")
    uses = ("Home", "Home", "Home", "Home", "Farm", "Shop", "Public")
    layer(town, "Buildings", [
        (f"POLYGON (({words(place(*corner) for corner in [*corners, corners[0]])}))", {
            "village": VILLAGES[village], "use": uses[int(random.integers(len(uses)))],
            "floors": int(random.integers(1, 5)), "built": int(random.integers(1890, 2024)),
        }) for village, corners in island.buildings
    ])  # fmt: skip
    houses = [sum(1 for at, _ in island.buildings if at == n) for n in range(len(VILLAGES))]
    layer(town, "Villages", [
        (f"POINT ({words([place(column, row)])})", {
            "name": VILLAGES[n], "people": houses[n] * 3 + int(random.integers(9)),
            "height_m": round(float(island.heights[row, column]), 1),
        }) for n, (row, column) in enumerate(island.villages)
    ])  # fmt: skip
    layer(town, "Streams", [
        (rounded(path), {"name": f"Stream {n}"}) for n, path in enumerate(island.streams(), 1)
    ])  # fmt: skip
    source = gdal.GetDriverByName("MEM").Create("", SIZE, SIZE, 1, gdal.GDT_Float32)
    source.SetGeoTransform((WEST, PIXEL, 0, NORTH, 0, -PIXEL))
    source.GetRasterBand(1).WriteArray(smooth(island.heights, 2.5).astype(np.float32))
    lines = town.CreateLayer("Contours", srs(EPSG), ogr.wkbLineString)
    lines.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
    lines.CreateField(ogr.FieldDefn("height_m", ogr.OFTReal))
    levels = "FIXED_LEVELS=" + ",".join(str(n) for n in range(50, 900, 50))
    gdal.ContourGenerateEx(source.GetRasterBand(1), lines, options=[levels, "ID_FIELD=0",
                                                                    "ELEV_FIELD=1"])  # fmt: skip
    town = lines = None

    turn = osr.CoordinateTransformation(srs(EPSG), srs(4326))
    dry = np.argwhere(island.dry)
    stations = []
    for number, at in enumerate(random.choice(len(dry), 14, replace=False), 1):
        row, column = dry[at]
        height = float(island.heights[row, column])
        x, y, _ = turn.TransformPoint(*place(column, row))
        stations.append((f"POINT ({x:.6f} {y:.6f})", {
            "name": f"Station {number}", "height_m": round(height, 1),
            "rain_mm": round(620 + height * 1.4 + random.normal(0, 40), 1),
            "warmth_c": round(18.5 - height * 0.0065 + random.normal(0, 0.3), 1),
        }))  # fmt: skip
    layer(vector(root / "Climate/Weather_stations.geojson", "GeoJSON"), "Weather stations",
          stations, 4326)  # fmt: skip


def cloud(path: Path, island: Island, count: int = 260_000, side: float = 320.0) -> None:
    """The first village as measured from the air, as LAS 1.2."""
    random = island.random
    row, column = island.villages[0]
    x, y = (random.random((2, count)) - 0.5) * side / PIXEL
    across, down = x + column, y + row
    left, top = across.astype(int), down.astype(int)
    a, b = across - left, down - top
    ground = island.heights
    z = ((ground[top, left] * (1 - a) + ground[top, left + 1] * a) * (1 - b)
         + (ground[top + 1, left] * (1 - a) + ground[top + 1, left + 1] * a) * b)  # fmt: skip
    z = z + random.normal(0, 0.04, count)
    classes = np.full(count, 2, dtype=np.uint8)
    colours = np.tile((132, 142, 92), (count, 1))
    trees = np.column_stack([random.uniform(-0.5, 0.5, (90, 2)) * side / PIXEL,
                             random.uniform(0.25, 0.5, 90)])  # fmt: skip
    for tree_x, tree_y, radius in trees:
        away = np.hypot(x - tree_x, y - tree_y) / radius
        under = away < 1
        z[under] += (3 + 9 * np.sqrt(1 - away[under] ** 2)) * random.random(int(under.sum())) ** 0.3
        classes[under], colours[under] = 5, (62, 98, 52)
    for village, corners in island.buildings:
        if village:
            continue
        origin = corners[0]
        long, short = corners[1] - origin, corners[3] - origin
        points = np.column_stack([across, down]) - origin
        u, v = points @ long / (long @ long), points @ short / (short @ short)
        roof = (u > 0) & (u < 1) & (v > 0) & (v < 1)
        if roof.any():
            z[roof] = z[roof].mean() + 5.5 + 2.4 * (1 - np.abs(2 * v[roof] - 1))
            classes[roof], colours[roof] = 6, (184, 98, 74)
    wet = ~island.dry[top, left]  # water gives no echo
    places = np.column_stack([*np.array(place(0, 0))[None].repeat(count, 0).T, z])
    places[:, 0] += across * PIXEL
    places[:, 1] -= down * PIXEL
    colours = (colours * random.uniform(0.85, 1.1, (count, 1))).clip(0, 255)
    order = np.argsort((down // 3) * 1000 + across // 3, kind="stable")
    order = order[~wet[order]]
    places, classes, colours = places[order], classes[order], colours[order]
    offset = np.floor(places.min(axis=0))
    table = np.zeros((len(places), 26), dtype=np.uint8)
    table[:, :12] = np.round((places - offset) * 1000).astype("<i4").view(np.uint8).reshape(-1, 12)
    table[:, 14], table[:, 15] = 0x09, classes
    table[:, 20:] = (colours.astype("<u2") * 257).view(np.uint8).reshape(-1, 6)
    keys = struct.pack("<8H", 1, 1, 0, 1, 3072, 0, 1, EPSG)
    record = struct.pack("<2x16sHH32x", b"LASF_Projection", 34735, len(keys)) + keys
    header = bytearray(227)
    struct.pack_into("<4s20xBB32s32sHHHII", header, 0, b"LASF", 1, 2, b"invented", b"GeoDaCat",
                     170, 2024, 227, 227 + len(record), 1)  # fmt: skip
    struct.pack_into("<BHI", header, 104, 2, 26, len(places))
    low, high = places.min(axis=0), places.max(axis=0)
    struct.pack_into("<12d", header, 131, 0.001, 0.001, 0.001, *offset,
                     high[0], low[0], high[1], low[1], high[2], low[2])  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(header) + record + table.tobytes())


def build(root: Path) -> None:
    use_own_files()
    island = Island()
    root.mkdir(parents=True, exist_ok=True)
    (root / "Read me.txt").write_text(README, encoding="utf-8")
    raster(root / "Elevation/Terrain_10m_2023.tif",
           [np.where(island.land, island.heights, NODATA).round(1).astype(np.float32)], PIXEL,
           "Terrain heights in steps of 10 m.", "2023:05:30 00:00:00",
           "COMPRESS=DEFLATE", "PREDICTOR=3", nodata=NODATA)  # fmt: skip
    (root / "Elevation/Terrain_10m_2023.xml").write_text(ISO, encoding="utf-8")
    raster(root / "Land cover/Land_cover_2022.tif", [island.cover], PIXEL,
           "Land cover in seven classes.", "2022:09:01 00:00:00", "COMPRESS=DEFLATE",
           classes=True)  # fmt: skip
    pictures(root, island)
    shapes(root, island)
    cloud(root / "Survey/Port_Whisker_2024.las", island)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
