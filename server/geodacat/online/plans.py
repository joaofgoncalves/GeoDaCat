"""Which pictures to ask a service for, so that together they cover a part of a map.

Nothing here goes to the internet. A record is what `extract/services.py` says about a layer.
"""

import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from pyproj import Transformer

from geodacat.extract.services import code_of, is_north_first, system
from geodacat.online.address import with_query

Bounds = tuple[float, float, float, float]
Record = dict[str, Any]
WEB = "EPSG:3857"
EDGE = 20037508.342789244
DEEPEST = 85.0511287798066  # degrees; web maps end there
LARGEST = 2048  # pixels of one picture, unless the service allows less
SHARPEST = 8_000_000  # pixels of all together
MOST_TILES = 400
MOST_PIXELS = 40_000_000  # of the tiles that are joined
# In the order of what they keep: transparency first, then size.
FORMATS = ("image/png", "image/png; mode=8bit", "image/png8", "image/webp", "image/jpeg")


class NotPossible(Exception):
    """The message is for the user."""


@dataclass(frozen=True)
class Piece:
    url: str
    bounds: Bounds
    size: tuple[int, int]


@dataclass(frozen=True)
class Plan:
    crs: str
    pieces: tuple[Piece, ...]

    def is_exactly(self, crs: str, bounds: Bounds, size: tuple[int, int]) -> bool:
        """One picture that needs nothing done to it."""
        if len(self.pieces) != 1 or self.crs != crs or self.pieces[0].size != size:
            return False
        spare = (bounds[2] - bounds[0]) / size[0] / 100
        pairs = zip(self.pieces[0].bounds, bounds, strict=True)
        return all(abs(a - b) <= spare for a, b in pairs)


@dataclass(frozen=True)
class Look:
    """What somebody chose for a layer. Empty: as the service likes it."""

    style: str = ""
    time: str = ""


@lru_cache(maxsize=256)
def between(source: str, target: str) -> Transformer:
    return Transformer.from_crs(system(source), system(target), always_xy=True)


def seen_from(crs: str, bounds: Bounds, target: str) -> Bounds | None:
    """The rectangle in another system that holds all of this one."""
    if crs == target:
        return bounds
    found = between(crs, target).transform_bounds(*bounds, densify_pts=21)
    if not all(map(math.isfinite, found)):
        return None
    west, south, east, north = found
    if west > east:  # over the antimeridian there are two parts; the whole width holds both
        ref = system(target)
        if ref is None or not ref.is_geographic:
            return None
        west, east = -180.0, 180.0
    return west, south, east, north


def pixel(crs: str, bounds: Bounds, size: tuple[int, int], target: str, area: Bounds) -> float:
    """The side of a pixel in the middle of the map, measured in another system."""
    x, y = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
    wide, high = (bounds[2] - bounds[0]) / size[0], (bounds[3] - bounds[1]) / size[1]
    across, down = between(crs, target).transform([x, x + wide, x], [y, y, y + high])
    (a, b), (c, d) = ((v[1] - v[0], v[2] - v[0]) for v in (across, down))
    found = math.sqrt(abs(a * d - b * c))
    if math.isfinite(found) and found > 0:
        return found
    return math.sqrt((area[2] - area[0]) * (area[3] - area[1]) / (size[0] * size[1]))


def common(a: Bounds, b: Bounds) -> Bounds | None:
    west, south, east, north = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (west, south, east, north) if west < east and south < north else None


def plan(service: Record, layer: Record, crs: str, bounds: Bounds, size: tuple[int, int],
         look: Look = Look()) -> Plan:  # fmt: skip
    """No pieces when the layer does not reach into the rectangle."""
    if not covers(layer, crs, bounds):
        return Plan(crs, ())
    if service["kind"] == "wms":
        return of_wms(service, layer, crs, bounds, size, look)
    if service["kind"] == "wmts":
        return of_wmts(service, layer, crs, bounds, size, look)
    if service["kind"] == "tiles":
        return of_tiles(layer, crs, bounds, size)
    if service["kind"] == "arcgis":
        return of_arcgis(service, layer, crs, bounds, size, look)
    raise NotPossible("This service hands over shapes, not pictures.")


def covers(layer: Record, crs: str, bounds: Bounds) -> bool:
    if not layer.get("bbox"):
        return True
    found = seen_from(crs, bounds, "EPSG:4326")
    if found is None:
        return True
    west, south, east, north = layer["bbox"]
    if north < found[1] or south > found[3]:
        return False
    parts = [(west, east)] if west <= east else [(west, 180.0), (-180.0, east)]
    return any(
        w + turn <= found[2] and e + turn >= found[0] for w, e in parts for turn in (-360, 0, 360)
    )


# ---------- WMS ----------


def system_for(offered: Sequence[str], wanted: str) -> str:
    """The wanted one saves turning the picture around, which costs sharpness."""
    if wanted in offered:
        return wanted
    for code in (WEB, "CRS:84", "EPSG:4326"):
        if code in offered:
            return code
    found = next((code for code in offered if system(code) is not None), None)
    if found is None:
        if not offered:  # says nothing; everybody knows degrees
            return "EPSG:4326"
        raise NotPossible("GeoDaCat does not know the coordinate systems of this service.")
    return found


def of_wms(
    service: Record, layer: Record, crs: str, bounds: Bounds, size: tuple[int, int], look: Look
) -> Plan:
    offered = service["systems"][layer["systems"]] if service["systems"] else []
    source = system_for(offered, crs)
    return in_pieces(
        service, source, crs, bounds, size,
        lambda part, shape: map_url(service, layer, source, part, shape, look),
    )  # fmt: skip


def in_pieces(
    service: Record, source: str, crs: str, bounds: Bounds, size: tuple[int, int],
    url: Callable[[Bounds, tuple[int, int]], str],
) -> Plan:  # fmt: skip
    """Pictures of any size, none larger than the service allows."""
    width, height = size
    if source == crs:
        area: Bounds | None = bounds
    else:
        area = seen_from(crs, bounds, source)
        if area is not None and (ref := system(source)) is not None and ref.is_geographic:
            area = common(area, (-180.0, -90.0, 180.0, 90.0))
        elif area is not None and source == WEB:
            area = common(area, (-EDGE, -EDGE, EDGE, EDGE))
    if area is None:
        raise NotPossible("This part of the map cannot be asked from the service.")
    if source != crs:  # about as sharp as what is wanted, whatever the shape has become
        side = pixel(crs, bounds, size, source, area)
        width = max(1, round((area[2] - area[0]) / side))
        height = max(1, round((area[3] - area[1]) / side))
    shrink = min(1.0, math.sqrt(SHARPEST / (width * height)))
    width, height = max(1, round(width * shrink)), max(1, round(height * shrink))
    widest = int(min(LARGEST, service.get("widest") or LARGEST))
    highest = int(min(LARGEST, service.get("highest") or LARGEST))
    across, down = math.ceil(width / max(64, widest)), math.ceil(height / max(64, highest))
    pieces = []
    for row in range(down):
        for column in range(across):
            left, right = width * column // across, width * (column + 1) // across
            top, bottom = height * row // down, height * (row + 1) // down
            part = (
                area[0] + (area[2] - area[0]) * left / width,
                area[3] - (area[3] - area[1]) * bottom / height,
                area[0] + (area[2] - area[0]) * right / width,
                area[3] - (area[3] - area[1]) * top / height,
            )
            shape = (right - left, bottom - top)
            pieces.append(Piece(url(part, shape), part, shape))
    return Plan(source, tuple(pieces))


def picture_format(formats: Sequence[str]) -> str:
    return next((f for f in FORMATS if f in formats), None) or next(
        (f for f in formats if re.match(r"image/(png|jpe?g|webp|gif)", f)), "image/png"
    )


def axes(version: str, crs: str, bounds: Bounds) -> str:
    """Since version 1.3 the numbers stand in the order that the system defines."""
    west, south, east, north = bounds
    swap = version >= "1.3" and is_north_first(crs)
    return ",".join(
        f"{v:.10g}" for v in ((south, west, north, east) if swap else (west, south, east, north))
    )


def map_url(
    service: Record, layer: Record, crs: str, bounds: Bounds, size: tuple[int, int], look: Look
) -> str:
    version = service["version"]
    items = [
        ("SERVICE", "WMS"), ("VERSION", version), ("REQUEST", "GetMap"),
        ("LAYERS", layer["name"]), ("STYLES", look.style),
        ("CRS" if version >= "1.3" else "SRS", "EPSG:4326" if version < "1.3" and crs == "CRS:84"
         else crs),
        ("BBOX", axes(version, crs, bounds)), ("WIDTH", str(size[0])), ("HEIGHT", str(size[1])),
        ("FORMAT", picture_format(service["formats"])), ("TRANSPARENT", "TRUE"),
    ]  # fmt: skip
    if layer.get("time") and (time := look.time or ""):
        items.append(("TIME", time))
    return with_query(service["address"], items)


def info_url(service: Record, layer: Record, bounds: Bounds, size: tuple[int, int],
             at: tuple[int, int], look: Look) -> tuple[str, str] | None:  # fmt: skip
    """What the service knows about a place, and in which form it will say it."""
    if service["kind"] == "arcgis" and layer.get("queryable"):
        return arcgis_info_url(service, layer, bounds, size, look), "arcgis"
    if service["kind"] != "wms":
        return None
    offered = service["systems"][layer["systems"]] if service["systems"] else []
    known = service.get("info_formats") or []
    form = next(
        (f for f in ("application/json", "application/geo+json", "application/geojson",
                     "text/plain", "text/html") if f in known), None,
    )  # fmt: skip
    if not layer.get("queryable") or not form:
        return None
    crs = system_for(offered, WEB)
    area = seen_from(WEB, bounds, crs)
    if area is None:
        return None
    column, row = ("I", "J") if service["version"] >= "1.3" else ("X", "Y")
    url = map_url(service, layer, crs, area, size, look).replace(
        "REQUEST=GetMap", "REQUEST=GetFeatureInfo"
    )
    return with_query(url, [
        ("QUERY_LAYERS", layer["name"]), ("INFO_FORMAT", form), ("FEATURE_COUNT", "10"),
        (column, str(at[0])), (row, str(at[1])),
    ]), form  # fmt: skip


# ---------- ArcGIS ----------


def of_arcgis(
    service: Record, layer: Record, crs: str, bounds: Bounds, size: tuple[int, int], look: Look
) -> Plan:
    if service["matrices"]:
        code = service["crs"] or WEB
        area = seen_from(crs, bounds, code)
        if area is None:
            raise NotPossible("This part of the map cannot be asked from the service.")
        wanted = pixel(crs, bounds, size, code, area)
        return tiled(
            code, service["matrices"], area, wanted,
            lambda m, x, y: f"{service['address']}/tile/{m['id']}/{y}/{x}",
        )  # fmt: skip
    # These servers know the numbers of EPSG and draw in any system.
    source = crs if crs.startswith("EPSG:") else "EPSG:4326" if crs == "CRS:84" else WEB
    plan = in_pieces(
        service, source, crs, bounds, size,
        lambda part, shape: arcgis_url(service, layer, source, fitting(part, shape), shape, look),
    )  # fmt: skip
    return Plan(
        plan.crs, tuple(Piece(p.url, fitting(p.bounds, p.size), p.size) for p in plan.pieces)
    )


def fitting(bounds: Bounds, size: tuple[int, int]) -> Bounds:
    """What an ArcGIS server shows: square pixels, so sometimes a little more than asked for."""
    x, y = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
    side = max((bounds[2] - bounds[0]) / size[0], (bounds[3] - bounds[1]) / size[1])
    return (
        x - side * size[0] / 2, y - side * size[1] / 2,
        x + side * size[0] / 2, y + side * size[1] / 2,
    )  # fmt: skip


def moment(time: str) -> str:
    """Milliseconds since 1970, as ArcGIS servers count."""
    try:
        found = datetime.fromisoformat(time)
    except ValueError:
        return ""
    found = found if found.tzinfo else found.replace(tzinfo=UTC)
    return str(round(found.timestamp() * 1000))


def when(layer: Record, look: Look) -> list[tuple[str, str]]:
    if not layer.get("time") or not (ms := moment(look.time or layer["time"]["default"])):
        return []
    return [("time", ms)]


def arcgis_url(
    service: Record, layer: Record, crs: str, bounds: Bounds, size: tuple[int, int], look: Look
) -> str:
    number = crs.partition(":")[2]
    items = [
        ("bbox", ",".join(f"{v:.10g}" for v in bounds)), ("bboxSR", number), ("imageSR", number),
        ("size", f"{size[0]},{size[1]}"), ("f", "image"), *when(layer, look),
    ]  # fmt: skip
    if service["images"]:
        return with_query(f"{service['address']}/exportImage", [*items, ("format", "jpgpng")])
    return with_query(f"{service['address']}/export", [
        *items, ("format", "png32"), ("transparent", "true"), ("layers", f"show:{layer['name']}"),
    ])  # fmt: skip


def arcgis_info_url(
    service: Record, layer: Record, bounds: Bounds, size: tuple[int, int], look: Look
) -> str:
    """About the middle of a small map in the system of web maps."""
    x, y = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
    items = [
        ("geometryType", "esriGeometryPoint"), ("returnGeometry", "false"), ("f", "json"),
        *when(layer, look),
    ]  # fmt: skip
    if service["images"]:
        place = json.dumps({"x": x, "y": y, "spatialReference": {"wkid": 3857}})
        more = [("geometry", place), ("returnCatalogItems", "false")]
    else:
        ids = ",".join([layer["name"], *layer["below"]])
        more = [
            ("geometry", f"{x:.10g},{y:.10g}"), ("sr", "3857"), ("layers", f"all:{ids}"),
            ("tolerance", "4"), ("mapExtent", ",".join(f"{v:.10g}" for v in bounds)),
            ("imageDisplay", f"{size[0]},{size[1]},96"),
        ]  # fmt: skip
    return with_query(f"{service['address']}/identify", [*items, *more])


# ---------- tiles ----------


def of_wmts(
    service: Record, layer: Record, crs: str, bounds: Bounds, size: tuple[int, int], look: Look
) -> Plan:
    names = [name for name in layer["sets"] if system(service["sets"][name]["crs"]) is not None]
    if not names:
        raise NotPossible("GeoDaCat does not know the coordinate systems of this service.")

    def liking(name: str) -> tuple[bool, bool, int]:
        code = service["sets"][name]["crs"]
        # Between sets of one system, the one that reaches farthest down.
        return code != crs, code != WEB, -len(service["sets"][name]["matrices"])

    name = min(names, key=liking)
    chosen = service["sets"][name]
    area = seen_from(crs, bounds, chosen["crs"])
    if area is None:
        raise NotPossible("This part of the map cannot be asked from the service.")
    wanted = pixel(crs, bounds, size, chosen["crs"], area)
    form = picture_format(layer["formats"])
    template = next((t["url"] for t in layer["templates"] if t["format"] == form), None) or next(
        (t["url"] for t in layer["templates"] if t["format"].startswith("image/")), None
    )
    styles = [style["name"] for style in layer["styles"]]
    style = look.style if look.style in styles else styles[0] if styles else ""

    def address(matrix: Record, column: int, row: int) -> str:
        parts = {"tilematrixset": name, "tilematrix": matrix["id"], "tilerow": str(row),
                 "tilecol": str(column), "style": style, "layer": layer["name"],
                 **{k.lower(): v for k, v in layer["others"].items()}}  # fmt: skip
        if layer.get("time"):
            parts[layer["time"]["name"].lower()] = look.time or layer["time"]["default"]
        if template:
            return re.sub(r"\{([^{}]+)\}", lambda m: parts.get(m[1].lower(), m[0]), template)
        base = service.get("url") or service["address"]
        return with_query(base.rstrip("?&"), [
            ("SERVICE", "WMTS"), ("REQUEST", "GetTile"), ("VERSION", "1.0.0"),
            ("LAYER", layer["name"]), ("STYLE", style), ("FORMAT", form),
            ("TILEMATRIXSET", name), ("TILEMATRIX", matrix["id"]),
            ("TILEROW", str(row)), ("TILECOL", str(column)),
            *((k, v) for k, v in parts.items() if k not in
              ("tilematrixset", "tilematrix", "tilerow", "tilecol", "style", "layer")),
        ])  # fmt: skip

    return tiled(chosen["crs"], chosen["matrices"], area, wanted, address)


def web_matrices(first: int, last: int) -> list[Record]:
    return [
        {"id": str(z), "pixel": 2 * EDGE / 256 / 2**z, "left": -EDGE, "top": EDGE,
         "width": 256, "height": 256, "columns": 2**z, "rows": 2**z}
        for z in range(max(0, first), min(24, last) + 1)
    ]  # fmt: skip


def tile_url(template: str, z: int, x: int, y: int) -> str:
    quad = "".join(
        str((x >> i & 1) | (y >> i & 1) << 1) for i in range(z - 1, -1, -1)
    )  # as in the tiles of Bing
    parts = {"z": z, "x": x, "y": y, "-y": 2**z - 1 - y, "q": quad, "r": ""}
    url = re.sub(r"\{(z|x|-?y|q|r)\}", lambda m: str(parts[m[1]]), template)
    url = re.sub(r"\{switch:([^},]+)[^}]*\}", r"\1", url)  # several hosts, one is enough
    return re.sub(r"\{([a-z0-9])-[a-z0-9]\}", r"\1", url).replace("{s}", "a")


def of_tiles(layer: Record, crs: str, bounds: Bounds, size: tuple[int, int]) -> Plan:
    area = seen_from(crs, bounds, WEB)
    if area is None:
        raise NotPossible("This part of the map cannot be asked from the service.")
    wanted = pixel(crs, bounds, size, WEB, area)
    matrices = web_matrices(layer["from_zoom"], layer["to_zoom"])
    return tiled(
        WEB, matrices, area, wanted,
        lambda m, x, y: tile_url(layer["template"], int(m["id"]), x, y),
    )  # fmt: skip


def tiled(crs: str, matrices: list[Record], area: Bounds, wanted: float, address: Any) -> Plan:
    """The tiles of one level. The level is at least as sharp as wanted, if there is one, and
    coarser when there would be too many tiles."""
    order = sorted(matrices, key=lambda m: -m["pixel"])
    start = next((i for i, m in enumerate(order) if m["pixel"] <= wanted * 1.01), len(order) - 1)
    for matrix in reversed(order[: start + 1]):
        wide, high = matrix["pixel"] * matrix["width"], matrix["pixel"] * matrix["height"]
        spare = 1e-6  # of a tile, so that a tile that only touches the edge is left out
        left = max(0, math.floor((area[0] - matrix["left"]) / wide + spare))
        right = min(matrix["columns"] - 1, math.ceil((area[2] - matrix["left"]) / wide - spare) - 1)
        top = max(0, math.floor((matrix["top"] - area[3]) / high + spare))
        bottom = min(matrix["rows"] - 1, math.ceil((matrix["top"] - area[1]) / high - spare) - 1)
        if left > right or top > bottom:
            return Plan(crs, ())
        count = (right - left + 1) * (bottom - top + 1)
        if count <= min(MOST_TILES, MOST_PIXELS / (matrix["width"] * matrix["height"])):
            return Plan(crs, tuple(
                Piece(
                    address(matrix, x, y),
                    (matrix["left"] + x * wide, matrix["top"] - (y + 1) * high,
                     matrix["left"] + (x + 1) * wide, matrix["top"] - y * high),
                    (matrix["width"], matrix["height"]),
                )
                for y in range(top, bottom + 1) for x in range(left, right + 1)
            ))  # fmt: skip
    raise NotPossible("The service has no pictures for a map of this size.")


def web_tile(z: int, x: int, y: int) -> Bounds:
    size = 2 * EDGE / 2**z
    return (-EDGE + x * size, EDGE - (y + 1) * size, -EDGE + (x + 1) * size, EDGE - y * size)


# ---------- shapes ----------


def features_url(
    service: Record, layer: Record, bounds: Bounds | None, count: int, start: int = 0
) -> tuple[str, str]:
    """A page of shapes, and the kind of file that comes back: json or gml. `bounds` in degrees."""
    if service["kind"] in ("features", "stac"):
        items = [("limit", str(count))]
        if bounds:
            items.append(("bbox", ",".join(f"{v:.7g}" for v in bounds)))
        return with_query(layer["items"], items), "json"
    version = service["version"]
    formats = layer.get("formats") or service["formats"]
    json_format = next(
        (f for f in formats if re.search(r"json", f, re.I) and not re.search("jsonp|ld", f, re.I)),
        None,
    )
    is_new = version >= "2"
    items = [
        ("SERVICE", "WFS"), ("VERSION", version), ("REQUEST", "GetFeature"),
        ("TYPENAMES" if is_new else "TYPENAME", layer["name"]),
        ("COUNT" if is_new else "MAXFEATURES", str(count)),
    ]  # fmt: skip
    if start:
        items.append(("STARTINDEX", str(start)))
    is_plain = version < "1.1"
    # The short form of the code means longitude first in all servers; the long form follows the
    # definition. Files of GeoJSON always hold longitudes first.
    urn = "urn:ogc:def:crs:EPSG::4326"
    items.append(("SRSNAME", "EPSG:4326" if json_format or is_plain else urn))
    if bounds:
        west, south, east, north = bounds
        inside = (west, south, east, north) if is_plain else (south, west, north, east)
        said = ",".join(f"{v:.9g}" for v in inside)
        items.append(("BBOX", said if is_plain else f"{said},{urn}"))
    if json_format:
        items.append(("OUTPUTFORMAT", json_format))
    return with_query(service["address"], items), "json" if json_format else "gml"


def is_known_system(code: str) -> bool:
    return system(code_of(code)) is not None
