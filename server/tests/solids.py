"""Generates point clouds and 3D models, small but with the traits that matter."""

import json
import math
import struct
from pathlib import Path
from typing import Any

import lazrs
import numpy as np
import trimesh
from osgeo import osr
from pyproj import Transformer

TOWN = (-87_000.0, -100_000.0)  # EPSG:3763, in Lisbon
COUNT = 60_000


def terrain(x: Any, y: Any) -> Any:
    return 60 + 18 * np.sin(x / 55) + 14 * np.cos(y / 40) + 0.04 * x


def cloud(count: int = COUNT, side: float = 400) -> tuple[Any, Any, Any]:
    """Ground, some buildings and trees: places, classes and colours."""
    rng = np.random.default_rng(1)
    x, y = rng.random(count) * side, rng.random(count) * side * 0.7
    z = terrain(x, y)
    classes = np.full(count, 2, dtype=np.uint8)
    built = ((x // 60) % 2 == 0) & ((y // 50) % 2 == 0) & (x % 60 < 30) & (y % 50 < 25)
    z[built] += 14
    classes[built] = 6
    trees = (rng.random(count) < 0.15) & ~built
    z[trees] += rng.random(trees.sum()) * 9
    classes[trees] = 5
    colours = np.array([[0] * 3] * 2 + [[150, 130, 100]] + [[0] * 3] * 2 + [[60, 120, 50],
                       [200, 90, 70]], dtype=np.uint16)[classes]  # fmt: skip
    classes[:20], z[:20] = 7, -900  # noise far below the ground
    return np.column_stack([x + TOWN[0], y + TOWN[1], z]), classes, colours


def wkt(code: int) -> bytes:
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(code)
    text: str = srs.ExportToWkt()
    return text.encode() + b"\0"


def write_las(
    path: Path,
    code: int | None = 3763,
    packed: bool = False,
    modern: bool = True,
    count: int = COUNT,
) -> None:
    """LAS 1.4 with WKT, or 1.2 with numbered keys."""
    path.parent.mkdir(parents=True, exist_ok=True)
    places, classes, colours = cloud(count)
    kind, length = (7, 36) if modern else (2, 26)
    low, high = places.min(axis=0), places.max(axis=0)
    scale, offset = 0.01, np.floor(low)
    table = np.zeros((count, length), dtype=np.uint8)
    table[:, :12] = np.round((places - offset) / scale).astype("<i4").view(np.uint8).reshape(-1, 12)
    table[:, 14] = 0x11 if modern else 0x09
    table[:, 16 if modern else 15] = classes
    at = 30 if modern else 20
    table[:, at : at + 6] = (colours.astype("<u2") * 257).view(np.uint8).reshape(-1, 6)

    def record(owner: bytes, number: int, body: bytes) -> bytes:
        return struct.pack("<2x16sHH32x", owner, number, len(body)) + body

    records = []
    if code and modern:
        records.append(record(b"LASF_Projection", 2112, wkt(code)))
    elif code:
        keys = struct.pack("<8H", 1, 1, 0, 1, 3072, 0, 1, code)
        records.append(record(b"LASF_Projection", 34735, keys))
    data = table.tobytes()
    if packed:
        zipped = lazrs.LazVlr.new_for_compression(kind, 0)
        records.append(record(b"laszip encoded", 22204, zipped.record_data()))
    head = 375 if modern else 227
    start = head + sum(map(len, records))
    header = bytearray(head)
    struct.pack_into("<4s20xBB32s32sHHHII", header, 0, b"LASF", 1, 4 if modern else 2, b"tests",
                     b"GeoDaCat tests", 100, 2024, head, start, len(records))  # fmt: skip
    old = 0 if modern else count
    struct.pack_into("<BHI", header, 104, kind | (0x80 if packed else 0), length, old)
    struct.pack_into("<12d", header, 131, scale, scale, scale, *offset,
                     high[0], low[0], high[1], low[1], high[2], low[2])  # fmt: skip
    if modern:
        struct.pack_into("<Q", header, 247, count)
    with path.open("w+b") as file:
        file.write(bytes(header) + b"".join(records))
        if not packed:
            file.write(data)
            return
        # Packed while writing, because the file holds the position of its own index.
        packer = lazrs.LasZipCompressor(file, zipped)
        packer.compress_many(table.ravel())
        packer.done()


def write_points(
    path: Path,
    places: Any,
    classes: Any = 1,
    colours: Any = None,
    intensity: Any = 0,
    code: int | None = 3763,
    scale: float = 0.001,
    how: str = "packed",
) -> None:
    """Any points as LAS 1.4: `plain`, `packed`, or `copc` with overviews."""
    path.parent.mkdir(parents=True, exist_ok=True)
    count = len(places)
    kind, length = (6, 30) if colours is None else (7, 36)
    low, high = places.min(axis=0), places.max(axis=0)
    offset = np.floor(low)
    table = np.zeros((count, length), dtype=np.uint8)
    table[:, :12] = np.round((places - offset) / scale).astype("<i4").view(np.uint8).reshape(-1, 12)
    table[:, 12:14] = np.broadcast_to(np.asarray(intensity, "<u2"), count).copy().view(
        np.uint8).reshape(-1, 2)  # fmt: skip
    table[:, 14] = 0x11
    table[:, 16] = classes
    if colours is not None:
        table[:, 30:36] = (colours.astype("<u2") * 257).view(np.uint8).reshape(-1, 6)

    def record(owner: bytes, number: int, body: bytes) -> bytes:
        return struct.pack("<2x16sHH32x", owner, number, len(body)) + body

    zipped = lazrs.LazVlr.new_for_compression(kind, 0, how == "copc")
    records = [record(b"copc", 1, bytes(160))] if how == "copc" else []
    if code:
        records.append(record(b"LASF_Projection", 2112, wkt(code)))
    if how != "plain":
        records.append(record(b"laszip encoded", 22204, zipped.record_data()))
    start = 375 + sum(map(len, records))
    header = bytearray(375)
    struct.pack_into("<4s20xBB32s32sHHHII", header, 0, b"LASF", 1, 4, b"tests",
                     b"GeoDaCat tests", 100, 2024, 375, start, len(records))  # fmt: skip
    struct.pack_into("<BHI", header, 104, kind | (0 if how == "plain" else 0x80), length, 0)
    struct.pack_into("<12d", header, 131, scale, scale, scale, *offset,
                     high[0], low[0], high[1], low[1], high[2], low[2])  # fmt: skip
    struct.pack_into("<Q", header, 247, count)
    with path.open("w+b") as file:
        file.write(bytes(header) + b"".join(records))
        if how == "plain":
            file.write(table.tobytes())
            return
        packer = lazrs.LasZipCompressor(file, zipped)
        if how == "packed":
            packer.compress_many(table.ravel())
            packer.done()
            return
        # Each level holds four times as many points as the one before, in boxes of half the side.
        side = float((high - low).max()) or 1.0
        rng = np.random.default_rng(3)
        level = np.minimum(2, np.searchsorted([0.05, 0.25], rng.random(count)))
        box = np.floor((places - low) / side * (2**level)[:, None] * 0.999999).astype(int)
        keys = np.column_stack([level, box])
        nodes = np.unique(keys, axis=0)
        sizes = []
        for node in nodes:
            inside = table[(keys == node).all(axis=1)]
            packer.compress_many(inside.ravel())
            packer.finish_current_chunk()
            sizes.append(len(inside))
        packer.done()
        end = file.seek(0, 2)
        file.seek(start)
        chunks = lazrs.read_chunk_table(file, zipped)
        at, pages = start + 8, b""
        for node, number, (_, long) in zip(nodes, sizes, chunks, strict=False):
            pages += struct.pack("<4iQii", *node, at, long, number)
            at += long
        file.seek(end)
        file.write(struct.pack("<2x16sHQ32x", b"copc", 1000, len(pages)) + pages)
        file.seek(235)
        file.write(struct.pack("<QI", end, 1))
        file.seek(375 + 54)
        file.write(struct.pack("<5dQQ", *((low + high) / 2), side / 2, 1.0, end + 60, len(pages)))


def rotated(places: Any, angle: float) -> Any:
    """Turned around the first axis: from Z up to Y up with -90 degrees."""
    c, s = math.cos(angle), math.sin(angle)
    return places @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]]).T


def house(y_up: bool = False) -> Any:
    """Walls of 10 by 8 metres and a roof, 9 metres high. Z points up, unless asked otherwise."""
    ground = [(-5, -4), (5, -4), (5, 4), (-5, 4)]
    places: list[tuple[float, ...]] = [(x, y, 0.0) for x, y in ground]
    places += [(x, y, 5.0) for x, y in ground]
    places += [(x * 1.13, y * 1.4, 5.0) for x, y in ground] + [(0.0, 0.0, 9.0)]
    walls = [(0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    roof = [(8, 9, 12), (9, 10, 12), (10, 11, 12), (11, 8, 12)]
    corners = np.array(places, dtype=np.float64)
    return trimesh.Trimesh(
        vertices=rotated(corners, -math.pi / 2) if y_up else corners,
        faces=walls + roof,
        vertex_colors=[(225, 215, 200, 255)] * 8 + [(180, 80, 60, 255)] * 5,
        process=False,
    )


def city(code: int = 3763) -> dict[str, Any]:
    """Two buildings as CityJSON, with corners in whole millimetres."""
    vertices: list[list[int]] = []
    objects = {}
    for number, (x, y, height) in enumerate([(0, 0, 9), (30, 10, 16)]):
        first = len(vertices)
        for z in (0, height):
            vertices += [[(x + a) * 1000, (y + b) * 1000, z * 1000]
                         for a, b in ((0, 0), (12, 0), (12, 15), (0, 15))]  # fmt: skip
        faces = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
        shell = [[[first + i for i in face]] for face in faces]
        objects[f"b{number}"] = {
            "type": "Building",
            "geometry": [{"type": "Solid", "lod": "1.2", "boundaries": [shell]}],
        }
    return {
        "type": "CityJSON", "version": "2.0", "CityObjects": objects, "vertices": vertices,
        "transform": {"scale": [0.001] * 3, "translate": [*TOWN, 40.0]},
        "metadata": {"referenceSystem": f"https://www.opengis.net/def/crs/EPSG/0/{code}"},
    }  # fmt: skip


def write_tiles(folder: Path) -> None:
    """Two tiles with a house each, standing in Lisbon, around the centre of the Earth."""
    folder.mkdir(parents=True, exist_ok=True)
    lon, lat = math.radians(-9.14), math.radians(38.76)
    east = (-math.sin(lon), math.cos(lon), 0.0)
    north = (-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat))
    up = (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))
    centre = Transformer.from_crs(4979, 4978, always_xy=True).transform(-9.14, 38.76, 60.0)
    matrix = [*east, 0, *north, 0, *up, 0, *centre, 1]
    glb = house(y_up=True).export(file_type="glb")
    (folder / "a.glb").write_bytes(glb)
    head = struct.pack("<4sIIIIII", b"b3dm", 1, 28 + 20 + len(glb), 20, 0, 0, 0)
    (folder / "b.b3dm").write_bytes(head + b'{"BATCH_LENGTH":0}  ' + glb)
    box = [0, 0, 5, 30, 0, 0, 0, 20, 0, 0, 0, 6]
    (folder / "tileset.json").write_text(json.dumps({
        "asset": {"version": "1.0"}, "geometricError": 100,
        "root": {
            "transform": matrix, "boundingVolume": {"box": box}, "geometricError": 10,
            "children": [
                {"boundingVolume": {"box": box}, "geometricError": 0, "content": {"uri": "a.glb"}},
                {"boundingVolume": {"box": box}, "geometricError": 0, "content": {"uri": "b.b3dm"},
                 "transform": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 18, 6, 0, 1]},
                {"boundingVolume": {"box": box}, "geometricError": 0,
                 "content": {"uri": "https://example.org/c.glb"}},
            ],
        },
    }))  # fmt: skip


def write_e57(path: Path) -> None:
    """Only the parts that describe the scans, in pages with checksums."""
    space = "http://www.astm.org/COMMIT/E57/2010-e57-v1.0"
    text = f"""<e57Root type="Structure" xmlns="{space}"><coordinateMetadata type="String"/>
      <data3D type="Vector"><vectorChild type="Structure"><name type="String">Nave</name>
      <pose type="Structure"><translation type="Structure"><x type="Float">5</x><y type="Float"/>
      </translation></pose><cartesianBounds type="Structure">
      <xMinimum type="Float">-3.5</xMinimum><xMaximum type="Float">4.0e1</xMaximum>
      <yMinimum type="Float"/><yMaximum type="Float">12</yMaximum>
      <zMinimum type="Float"/><zMaximum type="Float">8</zMaximum></cartesianBounds>
      <points type="CompressedVector" recordCount="123456"/></vectorChild></data3D></e57Root>"""
    body = text.encode()
    logical = bytearray(48) + body
    pages = [
        logical[i : i + 1020].ljust(1020, b"\0") + b"sum!" for i in range(0, len(logical), 1020)
    ]
    data = bytearray(b"".join(bytes(p) for p in pages))
    struct.pack_into("<8sIIQQQQ", data, 0, b"ASTM-E57", 1, 0, len(data), 48, len(body), 1024)
    path.write_bytes(data)


def build(root: Path) -> None:
    write_las(root / "survey/town.las")
    write_las(root / "survey/old.las", modern=False)
    write_las(root / "survey/town.laz", packed=True)
    write_las(root / "survey/nowhere.laz", code=None, packed=True)
    (root / "survey/well.las").write_text("~Version information\nVERS. 2.0 :\n~Well\n")
    models = root / "models"
    models.mkdir(parents=True)
    for name in ("house.obj", "house.ply", "house.stl"):
        house().export(models / name)
    house(y_up=True).export(models / "house.glb")
    (models / "subtitles.stl").write_text("1\n00:00:01 --> 00:00:02\nHello\n")
    (models / "compiled.obj").write_bytes(b"\x64\x86\x07\x00" + bytes(300))
    (root / "town.city.json").write_text(json.dumps(city()))
    photo = root / "photogrammetry"
    photo.mkdir()
    house().export(photo / "Block.obj")
    (photo / "metadata.xml").write_text(
        "<ModelMetadata><SRS>EPSG:3763</SRS>"
        "<SRSOrigin>-87000,-100000,30</SRSOrigin></ModelMetadata>"
    )
    write_tiles(root / "tiles")
    write_e57(root / "church.e57")
