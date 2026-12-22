"""3D models: OBJ, PLY, STL, glTF, CityJSON and 3D Tiles. Runs only in a worker process.

Models rarely say where they are. The files that photogrammetry programs write beside them do.
"""

import io
import json
import math
import re
import struct
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np
from osgeo import osr
from pyproj import Transformer

from geodacat.extract import stereo, wavefront
from geodacat.extract.blocks import Unusual
from geodacat.extract.clouds import corners_of
from geodacat.extract.crs import read_crs
from geodacat.extract.model import MAX_TEXT, Crs, Dataset, NotSpatial, placed
from geodacat.extract.solids import Array, Model, Scene, Survey
from geodacat.formats import Format
from geodacat.geometry import place
from geodacat.paths import extended

LARGEST = 1_200_000_000  # bytes; larger models need more memory than a reader should take
LARGEST_JSON = 300_000_000
Y_UP = ("glTF",)  # formats in which the second axis points to the sky


@dataclass(frozen=True)
class Origin:
    """What files beside a model say about its place."""

    crs: Crs | None = None
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)


# ---------- reading ----------


def read_mesh(path: Path, fmt: Format) -> list[Dataset]:
    check_kind(path, fmt)
    origin = find_origin(path)
    found = survey(path, fmt.name)
    if found.bounds is None:
        raise NotSpatial
    low, high = (tuple(float(v) for v in edge) for edge in found.bounds)
    return [describe(path, fmt, found, low, high, origin)]


def survey(path: Path, format_name: str) -> Survey:
    """A first look, without the pictures on the model."""
    with suppress(Unusual):
        if format_name == "Wavefront OBJ":
            return wavefront.survey(path)
        if format_name == "STL" and stereo.is_text(path):
            return Survey.of(stereo.scene(path))
    source, kind = extended(path), path.suffix.lower()[1:]
    return Survey.of(
        *load_with_trimesh(source, kind, format_name in Y_UP, path.parent, only_look=True)
    )


def describe(
    path: Path, fmt: Format, scene: Survey, low: Any, high: Any, origin: Origin, **more: Any
) -> Dataset:
    low, high = (tuple(v + o for v, o in zip(e, origin.offset, strict=True)) for e in (low, high))
    crs = origin.crs
    only_points = scene.faces == 0
    return Dataset(
        layer="", name=path.stem.removesuffix(".city"), format=fmt.name,
        kind="pointcloud" if only_points else "mesh",
        geometry_type="Point" if only_points else "Mesh",
        feature_count=scene.vertices if only_points else scene.faces,
        facts={
            "extent": [*low[:2], *high[:2]],
            "heights": [low[2], high[2]],
            "size": [h - b for b, h in zip(low, high, strict=True)],
            "vertices": scene.vertices,
            "parts": scene.parts,
            "textures": scene.textures,
            "offset": list(origin.offset) if any(origin.offset) else None,
            # Coordinates around zero are those of a desk, not of a map.
            "has_coordinates": crs is not None or looks_like_a_map(low, high),
            **more,
        },
        **placed(place(corners_of(low, high), crs.key if crs else None), crs),
    )  # fmt: skip


def looks_like_a_map(low: tuple[float, ...], high: tuple[float, ...]) -> bool:
    size = max(high[0] - low[0], high[1] - low[1])
    return max(abs(low[0]), abs(low[1])) > max(10_000.0, 20 * size)


def check_kind(path: Path, fmt: Format) -> None:
    """`.obj` is also what compilers write, and `.stl` can be subtitles."""
    with Path(extended(path)).open("rb") as file:
        start = file.read(4096)
    if fmt.name == "Wavefront OBJ" and (
        b"\0" in start or not re.search(rb"(^|\n)\s*(v|vn|vt|f|o|g|mtllib|#)\s", start)
    ):
        raise NotSpatial
    if fmt.name == "STL" and not start.lstrip().startswith(b"solid"):
        size = Path(extended(path)).stat().st_size
        if len(start) < 84 or 84 + 50 * struct.unpack_from("<I", start, 80)[0] > size:
            raise NotSpatial
    if Path(extended(path)).stat().st_size > LARGEST:
        raise RuntimeError("The model is too large to be read.")


def load(path: Path, format_name: str) -> Scene:
    return cached_scene(str(path), format_name, Path(extended(path)).stat().st_mtime_ns)


@lru_cache(maxsize=1)
def cached_scene(path: str, format_name: str, changed: int) -> Scene:
    if format_name == "CityJSON":
        return load_city(Path(path))[0]
    with suppress(Unusual):
        if format_name == "Wavefront OBJ":
            return wavefront.scene(Path(path))
        if format_name == "STL" and stereo.is_text(Path(path)):
            return stereo.scene(Path(path))
    kind = Path(path).suffix.lower()[1:]
    return load_with_trimesh(extended(path), kind, format_name in Y_UP, Path(path).parent)[0]


def load_with_trimesh(
    source: Any, kind: str, y_up: bool, folder: Path, only_look: bool = False
) -> tuple[Scene, int]:
    """A scene and the number of its pictures, which stay closed when somebody only looks."""
    import trimesh

    from geodacat.extract import named

    with Path(source).open("rb") if isinstance(source, str) else source as file:
        scene = trimesh.load_scene(
            file, file_type=kind, process=False, resolver=named.Beside(folder)
        )
    models, textures = [], []
    points, point_colours = [], []
    vertices = faces = parts = pictures = 0
    for node in scene.graph.nodes_geometry:
        matrix, name = scene.graph[node]
        part = scene.geometry[name]
        places = np.asarray(part.vertices, dtype=np.float64)
        places = places @ np.asarray(matrix)[:3, :3].T + np.asarray(matrix)[:3, 3]
        if y_up:
            places = np.column_stack([places[:, 0], -places[:, 2], places[:, 1]])
        if not len(places):
            continue
        vertices += len(places)
        parts += 1
        triangles = getattr(part, "faces", None)
        if triangles is None or len(triangles) == 0:
            points.append(places)
            own = getattr(part, "colors", None)
            point_colours.append(
                own[:, :3] if own is not None and len(own) == len(places) else None
            )
            continue
        faces += len(triangles)
        triangles = np.asarray(triangles, dtype=np.int32)
        if only_look:
            pictures += has_picture(part)
            models.append(Model(places, triangles, None))
            continue
        colours, uv, picture = surface(part, len(triangles))
        if picture is not None:
            textures.append(picture)
        number = len(textures) - 1 if picture is not None else None
        models.append(Model(places, triangles, colours, uv, texture=number))
    all_coloured = bool(points) and all(c is not None for c in point_colours)
    return Scene(
        models,
        np.concatenate(points) if points else np.zeros((0, 3)),
        np.concatenate([c for c in point_colours if c is not None]) if all_coloured else None,
        textures, vertices, faces, parts,
    ), pictures or len(textures)  # fmt: skip


def has_picture(part: Any) -> bool:
    material = getattr(part.visual, "material", None)
    return any(getattr(material, name, None) is not None for name in ("baseColorTexture", "image"))


def surface(part: Any, count: int) -> tuple[Array | None, Array | None, Array | None]:
    """Colours of the triangles, or a picture with the place of each corner in it."""
    visual = part.visual
    try:
        if visual.kind == "texture":
            material = visual.material
            image = getattr(material, "baseColorTexture", None) or getattr(material, "image", None)
            if image is not None and visual.uv is not None:
                image.thumbnail((2048, 2048))
                return (
                    None,
                    np.asarray(visual.uv, np.float32),
                    np.asarray(image.convert("RGB")),
                )
            colour = np.asarray(material.main_color)[:3]
            return np.repeat(colour[None, :].astype(np.uint8), count, axis=0), None, None
        if visual.kind in ("face", "vertex"):
            return np.asarray(visual.face_colors)[:, :3].astype(np.uint8), None, None
    except (AttributeError, IndexError, OSError, ValueError):
        pass  # a missing picture must not hide the shape
    return None, None, None


# ---------- where it is ----------


def find_origin(path: Path) -> Origin:
    """Looks at the files that ContextCapture, Pix4D, WebODM and GIS programs write."""
    folder = path.parent
    crs = None
    for name in (f"{path.stem}.prj", f"{path.stem}_wkt.prj"):
        if text := small_file(folder / name):
            crs = crs or identify_text(text)
    offset = (0.0, 0.0, 0.0)
    if text := small_file(folder / "metadata.xml"):
        srs, at = context_capture(text)
        crs, offset = crs or srs, at or offset
    for name in (f"{path.stem}_offset.xyz", "offset.xyz"):
        if text := small_file(folder / name):
            numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text)[:3]]
            if len(numbers) == 3:
                offset = (numbers[0], numbers[1], numbers[2])
    if crs is None and (text := small_file(folder / "odm_georeferencing_model_geo.txt")):
        lines = text.splitlines()
        crs = identify_text(lines[0]) if lines else None
        if len(lines) > 1 and len(parts := lines[1].split()) >= 2:
            offset = (float(parts[0]), float(parts[1]), 0.0)
    return Origin(crs, offset)


def small_file(path: Path) -> str | None:
    try:
        file = Path(extended(path))
        if not file.is_file() or file.stat().st_size > 1_000_000:
            return None
        return file.read_text(encoding="utf-8-sig", errors="replace").strip()
    except OSError:
        return None


def identify_text(text: str) -> Crs | None:
    srs = osr.SpatialReference()
    try:
        srs.SetFromUserInput(text.strip())
        return read_crs(srs)
    except RuntimeError:
        return None


def context_capture(text: str) -> tuple[Crs | None, tuple[float, float, float] | None]:
    """`<ModelMetadata><SRS>EPSG:3763</SRS><SRSOrigin>x,y,z</SRSOrigin>`, or
    `ENU:38.7,-9.1`: metres around a place given in degrees."""
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return None, None
    srs = (root.findtext("SRS") or "").strip()
    if not srs:
        return None, None
    numbers = [float(n) for n in re.findall(r"-?\d+\.?\d*", root.findtext("SRSOrigin") or "")[:3]]
    origin = (numbers[0], numbers[1], numbers[2]) if len(numbers) == 3 else None
    if srs.upper().startswith("ENU:"):
        lat, lon = (float(n) for n in srs[4:].split(",")[:2])
        return identify_text(f"+proj=tmerc +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m"), origin
    return identify_text(srs), origin


# ---------- CityJSON ----------

ROOF, WALL, GROUND = (186, 98, 74), (222, 217, 207), (150, 165, 140)


def read_city(path: Path, fmt: Format) -> list[Dataset]:
    scene, city = load_city(path)
    found = city.get("metadata", {}).get("referenceSystem", "")
    code = re.search(r"(\d{4,6})/?$", str(found))
    crs = identify_text(f"EPSG:{code[1]}") if code else None
    bounds = scene.bounds
    if bounds is None:
        raise NotSpatial
    low, high = (tuple(float(v) for v in edge) for edge in bounds)
    objects = city.get("CityObjects", {})
    kinds: dict[str, int] = {}
    for item in objects.values():
        kinds[item.get("type", "")] = kinds.get(item.get("type", ""), 0) + 1
    return [
        describe(
            path, fmt, Survey.of(scene), low, high, Origin(crs),
            version=f"CityJSON {city.get('version', '')}".strip(),
            objects=len(objects),
            kinds=[{"name": k, "count": n} for k, n in sorted(kinds.items(), key=lambda x: -x[1])],
            title=str(city.get("metadata", {}).get("title", ""))[:MAX_TEXT] or None,
        )
    ]  # fmt: skip


def load_city(path: Path) -> tuple[Scene, dict[str, Any]]:
    file = Path(extended(path))
    if file.stat().st_size > LARGEST_JSON:
        raise RuntimeError("The city model is too large to be read.")
    with file.open("rb") as stream:
        start = stream.read(2048)
        if b'"CityJSON' not in start and b"CityObjects" not in start + stream.read(100_000):
            raise NotSpatial
    with file.open(encoding="utf-8-sig") as lines:
        if path.name.lower().endswith(".jsonl"):
            first, *features = (json.loads(line) for line in lines if line.strip())
            city = first
            groups = [(f.get("vertices", []), f.get("CityObjects", {})) for f in features]
        else:
            city = json.load(lines)
            groups = [(city.get("vertices", []), city.get("CityObjects", {}))]
    if not str(city.get("type", "")).startswith("CityJSON"):
        raise NotSpatial
    move = city.get("transform", {})
    scale, shift = np.array(move.get("scale", [1, 1, 1])), np.array(move.get("translate", [0] * 3))
    triangles: list[Array] = []
    objects: dict[str, Any] = {}
    vertices = 0
    for places, items in groups:
        corners = np.asarray(places, dtype=np.float64).reshape(-1, 3) * scale + shift
        vertices += len(corners)
        objects |= items
        index: list[tuple[int, int, int]] = []
        for item in items.values():
            for shape in finest(item.get("geometry", [])):
                for ring in rings(shape.get("boundaries", [])):
                    index += [(ring[0], ring[i], ring[i + 1]) for i in range(1, len(ring) - 1)]
        if index:
            triangles.append(corners[np.asarray(index)])
    faces = np.concatenate(triangles) if triangles else np.zeros((0, 3, 3))
    up = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    steep = up[:, 2] / np.maximum(np.linalg.norm(up, axis=1), 1e-12)
    colours = np.where(steep[:, None] > 0.25, ROOF, np.where(steep[:, None] < -0.9, GROUND, WALL))
    model = Model.of(faces, colours.astype(np.uint8))
    city["CityObjects"] = objects
    scene = Scene([model], np.zeros((0, 3)), None, [], vertices, len(faces), len(objects))
    return scene, city


def finest(shapes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """An object is often there several times, with more and more detail."""
    return sorted(shapes, key=lambda s: str(s.get("lod", "")))[-1:]


def rings(boundaries: Any) -> list[list[int]]:
    """The outer ring of each surface, however deep it lies. Holes are left closed."""
    if not boundaries:
        return []
    if isinstance(boundaries[0], int):
        return [boundaries]
    if isinstance(boundaries[0], list) and boundaries[0] and isinstance(boundaries[0][0], int):
        return [boundaries[0]]
    return [ring for part in boundaries for ring in rings(part)]


# ---------- 3D Tiles ----------

MOST_TILES = 200_000
DRAWN_TILES = 48
DRAWN_BYTES = 120_000_000
EARTH = (6_200_000.0, 6_500_000.0)  # metres from the centre; what lies there is on Earth
Y_TO_Z = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.float64)


@dataclass(frozen=True)
class Tile:
    depth: int
    matrix: Array
    content: str | None
    volume: dict[str, Any]


def tiles_of(root: dict[str, Any]) -> list[Tile]:
    found: list[Tile] = []
    waiting = [(root, 0, np.eye(4))]
    while waiting and len(found) < MOST_TILES:
        tile, depth, above = waiting.pop()
        own = tile.get("transform")
        matrix = above @ np.asarray(own, dtype=np.float64).reshape(4, 4).T if own else above
        content: dict[str, Any] = (
            tile.get("content") or next(iter(tile.get("contents", [])), {}) or {}
        )
        address = content.get("uri") or content.get("url")
        found.append(Tile(depth, matrix, address, tile.get("boundingVolume", {})))
        waiting += [(child, depth + 1, matrix) for child in tile.get("children", [])]
    return found


def read_tileset(path: Path) -> dict[str, Any]:
    file = Path(extended(path / "tileset.json"))
    if file.stat().st_size > LARGEST_JSON:
        raise RuntimeError("The description of the tiles is too large to be read.")
    found: dict[str, Any] = json.loads(file.read_text(encoding="utf-8-sig"))
    if "root" not in found or "asset" not in found:
        raise NotSpatial
    return found


def read_tiles(path: Path, fmt: Format) -> list[Dataset]:
    tileset = read_tileset(path)
    tiles = tiles_of(tileset["root"])
    low, high, on_earth = volume_bounds(tiles[0])
    crs = identify_text("EPSG:4326") if on_earth else None
    endings = {Path(t.content.split("?")[0]).suffix.lower() for t in tiles if t.content}
    return [
        Dataset(
            layer="", name=path.name, kind="mesh", format=fmt.name, geometry_type="Mesh",
            feature_count=None,
            facts={
                "extent": [*low[:2], *high[:2]],
                "heights": [low[2], high[2]],
                "has_coordinates": on_earth,
                "version": f"3D Tiles {tileset['asset'].get('version', '')}".strip(),
                "tiles": len(tiles),
                "levels": 1 + max(t.depth for t in tiles),
                "contents": sorted(e[1:] for e in endings if e),
                "copyright": str(tileset["asset"].get("copyright", ""))[:MAX_TEXT] or None,
            },
            **placed(place(corners_of(low, high), crs.key if crs else None), crs),
        )
    ]  # fmt: skip


def volume_bounds(tile: Tile) -> tuple[Any, Any, bool]:
    """The box around a tile: in degrees when it lies on Earth, otherwise in its own metres."""
    if region := tile.volume.get("region"):
        west, south, east, north = (math.degrees(v) for v in region[:4])
        east += 360 if east < west else 0
        return (west, south, region[4]), (east, north, region[5]), True
    if sphere := tile.volume.get("sphere"):
        middle, axes = np.array(sphere[:3]), np.eye(3) * sphere[3]
    elif box := tile.volume.get("box"):
        middle, axes = np.array(box[:3]), np.array(box[3:12]).reshape(3, 3)
    else:
        raise RuntimeError("The tiles do not say how large they are.")
    signs = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    corners = apply(tile.matrix, middle + signs @ axes)
    if EARTH[0] < np.linalg.norm(corners.mean(axis=0)) < EARTH[1]:
        corners = np.column_stack(to_degrees().transform(*corners.T))
        if np.ptp(corners[:, 0]) > 180:
            corners[:, 0] %= 360
        return tuple(corners.min(axis=0)), tuple(corners.max(axis=0)), True
    return tuple(corners.min(axis=0)), tuple(corners.max(axis=0)), False


@lru_cache(maxsize=1)
def to_degrees() -> Transformer:
    return Transformer.from_crs("EPSG:4978", "EPSG:4979", always_xy=True)


def apply(matrix: Array, places: Array) -> Array:
    moved: Array = places @ matrix[:3, :3].T + matrix[:3, 3]
    return moved


def load_tiles(path: Path) -> Scene:
    """Some tiles of the finest level that is not too much, seen from the ground they stand on."""
    tiles = tiles_of(read_tileset(path)["root"])
    chosen: list[tuple[Tile, Path]] = []
    for depth in range(max(t.depth for t in tiles), -1, -1):
        level = [(t, file) for t in tiles if t.depth == depth and (file := local_content(path, t))]
        if level and len(level) <= DRAWN_TILES:
            size = sum(Path(extended(file)).stat().st_size for _, file in level)
            if size <= DRAWN_BYTES:
                chosen = level
                if len(level) > 1 or depth == 0:
                    break
    models: list[Model] = []
    textures: list[Array] = []
    points, colours = [], []
    for tile, file in chosen:
        try:
            part = load_tile(file)
        except Exception:  # packed in a way that nothing here can read
            continue
        shift = len(textures)
        textures += part.textures
        models += [m.moved(apply(tile.matrix, m.places), shift) for m in part.models]
        if len(part.points):
            points.append(apply(tile.matrix, part.points))
            colours.append(part.point_colours)
    has_colours = bool(points) and all(c is not None for c in colours)
    scene = Scene(
        models, np.concatenate(points) if points else np.zeros((0, 3)),
        np.concatenate([c for c in colours if c is not None]) if has_colours else None,
        textures, 0, sum(len(m.triangles) for m in models), len(chosen),
    )  # fmt: skip
    return upright(scene)


def local_content(path: Path, tile: Tile) -> Path | None:
    """Only files below the tileset. An address on the internet is never followed."""
    # Asked before Windows sees it, because it would sign in to a server in the name.
    name = (tile.content or "").replace("\\", "/")
    if not name or name.startswith("/") or ":" in name:
        return None
    file = (path / name.split("?")[0]).resolve()
    inside = file.is_relative_to(path.resolve())
    known = file.suffix.lower() in (".b3dm", ".glb", ".gltf", ".pnts")
    return file if inside and known and Path(extended(file)).is_file() else None


def load_tile(file: Path) -> Scene:
    data = Path(extended(file)).read_bytes()
    kind = file.suffix.lower()
    if kind == ".gltf":
        return load_with_trimesh(extended(file), "gltf", True, file.parent)[0]
    if kind == ".glb" or data[:4] == b"glTF":
        return load_with_trimesh(io.BytesIO(data), "glb", True, file.parent)[0]
    table, binary, batch, batch_binary = struct.unpack_from("<4I", data, 12)
    features = json.loads(data[28 : 28 + table].decode("utf-8").strip("\0 ") or "{}")
    body = 28 + table + binary
    centre = features.get("RTC_CENTER")
    shift = np.array(centre, dtype=np.float64) if isinstance(centre, list) else np.zeros(3)
    if kind == ".b3dm":
        scene, _ = load_with_trimesh(
            io.BytesIO(data[body + batch + batch_binary :]), "glb", True, file.parent
        )
        moved = [m.moved(m.places + shift) for m in scene.models]
        return Scene(moved, scene.points, scene.point_colours, scene.textures, 0, scene.faces, 1)
    return load_points_tile(features, data[28 + table : body], shift)


def load_points_tile(features: dict[str, Any], binary: bytes, shift: Array) -> Scene:
    count = int(features["POINTS_LENGTH"])

    def column(name: str, kind: str, width: int) -> Array | None:
        if name not in features:
            return None
        return np.frombuffer(binary, kind, count * width, features[name]["byteOffset"]).reshape(
            count, width
        )

    places = column("POSITION", "<f4", 3)
    if places is None:
        packed = column("POSITION_QUANTIZED", "<u2", 3)
        if packed is None:
            raise RuntimeError("The points are packed in an unknown way.")
        places = packed / 65535 * np.array(features["QUANTIZED_VOLUME_SCALE"]) + np.array(
            features["QUANTIZED_VOLUME_OFFSET"]
        )
    colours = column("RGB", "u1", 3)
    if colours is None and (wide := column("RGBA", "u1", 4)) is not None:
        colours = wide[:, :3]
    return Scene([], places.astype(np.float64) + shift, colours, [], count, 0, 1)


def upright(scene: Scene) -> Scene:
    """Turns coordinates around the centre of the Earth into east, north and up."""
    bounds = scene.bounds
    if bounds is None:
        return scene
    middle = (bounds[0] + bounds[1]) / 2
    if not EARTH[0] < np.linalg.norm(middle) < EARTH[1]:
        return scene
    x, y, z = (float(v) for v in middle)
    lon, lat, _ = to_degrees().transform(x, y, z, radians=True)
    turn = np.array([
        [-math.sin(lon), math.cos(lon), 0],
        [-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat)],
        [math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)],
    ])  # fmt: skip

    def moved(places: Array) -> Array:
        found: Array = (places - middle) @ turn.T
        return found

    return Scene(
        [m.moved(moved(m.places)) for m in scene.models],
        moved(scene.points), scene.point_colours, scene.textures, scene.vertices, scene.faces,
        scene.parts,
    )  # fmt: skip
