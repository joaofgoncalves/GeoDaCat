"""What point clouds say about themselves: LAS, LAZ, COPC and E57. Runs only in a worker process.

`points.py` reads the points of the first three.
"""

import math
import struct
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np
from numpy.typing import NDArray
from osgeo import osr

from geodacat.extract.crs import identify, read_crs
from geodacat.extract.model import Crs, Dataset, placed
from geodacat.extract.points import Header, Points, read_header, read_points
from geodacat.formats import Format
from geodacat.geometry import ground_size, place
from geodacat.paths import extended

Array = NDArray[Any]
LOOKED_AT = 200_000  # points, for what the header does not say
PROJECTED, GEOGRAPHIC, VERTICAL = 3072, 2048, 4096  # keys of GeoTIFF
USER_DEFINED = 32767
WKT = 2112
CLASSES = {
    0: "never classified", 1: "unclassified", 2: "ground", 3: "low vegetation",
    4: "medium vegetation", 5: "high vegetation", 6: "building", 7: "low noise", 8: "key point",
    9: "water", 10: "rail", 11: "road", 12: "overlap", 13: "wire guard", 14: "wire conductor",
    15: "transmission tower", 16: "wire connector", 17: "bridge", 18: "high noise",
}  # fmt: skip
NOISE = (7, 18)
# As most programs show the classes of the ASPRS.
COLOURS = {
    0: (160, 160, 160), 1: (176, 176, 176), 2: (166, 124, 82), 3: (176, 214, 112),
    4: (108, 178, 74), 5: (34, 120, 52), 6: (226, 92, 60), 7: (200, 60, 200), 8: (240, 200, 60),
    9: (64, 132, 214), 10: (120, 90, 160), 11: (92, 96, 104), 12: (206, 206, 150),
    13: (240, 170, 60), 14: (250, 214, 40), 15: (40, 60, 140), 16: (250, 140, 40),
    17: (150, 60, 50), 18: (230, 60, 180),
}  # fmt: skip
OWN_COLOURS = (  # for numbers that everybody uses as they like
    (79, 121, 167), (242, 142, 43), (89, 161, 79), (225, 87, 89), (118, 183, 178), (237, 201, 72),
    (176, 122, 161), (156, 117, 95), (255, 157, 167), (186, 176, 172),
)  # fmt: skip


def crs_of(header: Header) -> Crs | None:
    wkt = header.records.get(("LASF_Projection", WKT))
    if wkt:
        try:
            if found := identify(wkt.split(b"\0")[0].decode("utf-8", errors="replace").strip()):
                return found
        except RuntimeError:
            pass  # text that no library understands; perhaps there are keys as well
    return from_keys(header.records.get(("LASF_Projection", 34735), b""))


def from_keys(data: bytes) -> Crs | None:
    """The way GeoTIFF names a coordinate system: numbered keys with the codes of EPSG."""
    values = struct.unpack(f"<{len(data) // 2}H", data[: len(data) // 2 * 2])
    keys = {values[i]: values[i + 3] for i in range(4, len(values) - 3, 4) if values[i + 1] == 0}
    for key in (PROJECTED, GEOGRAPHIC):
        code = keys.get(key, 0)
        if 0 < code < USER_DEFINED:
            return from_code(code)
    return None


def from_code(code: int) -> Crs | None:
    srs = osr.SpatialReference()
    try:
        srs.ImportFromEPSG(code)
    except RuntimeError:
        return None
    return read_crs(srs)


# ---------- facts ----------


def colour_of(code: int) -> tuple[int, int, int]:
    return COLOURS.get(code) or OWN_COLOURS[code % len(OWN_COLOURS)]


def few(values: Array, most: int = 200_000) -> Array:
    """Enough of them for a statistic."""
    return values[:: max(1, len(values) // most)]


def has_colours(found: Points) -> bool:
    """Some programs write the same colour for every point, which is none."""
    return found.colours is not None and bool(few(found.colours).std(axis=0).max(initial=0) > 2)


def looks_of(found: Points, from_above: bool | None = None) -> list[str]:
    """How this cloud can be shown. The first is the usual one."""
    looks = ["colours"] if has_colours(found) else []
    looks.append("heights")
    if len(set(np.flatnonzero(np.bincount(found.classes)).tolist()) - set(NOISE)) > 1:
        looks.append("classes")
    if len(found.intensity) and np.ptp(np.percentile(few(found.intensity), (2, 98))) > 0:
        looks.append("intensity")
    if from_above is not None:
        looks.append("side" if from_above else "above")
    return looks


def shares(classes: Array) -> list[dict[str, Any]]:
    """From a sample, so these are shares and not counts."""
    codes, numbers = np.unique(classes, return_counts=True)
    return [
        {"code": int(c), "name": CLASSES.get(int(c), f"class {c}"),
         "share": float(n / len(classes)), "colour": "#" + bytes(colour_of(int(c))).hex()}
        for c, n in sorted(zip(codes, numbers, strict=True), key=lambda x: -x[1])
    ]  # fmt: skip


def measured(
    header: Header, found: Points, keep: Array, crs: str | None, from_above: bool
) -> dict[str, Any]:
    """What an even selection of all points says better than a first look."""
    heights = found.places[keep, 2]
    return {
        "looks": looks_of(found, from_above),
        "has_colours": has_colours(found),
        "classes": shares(found.classes),
        "heights": [float(heights.min()), float(heights.max())],
        "density": density(header, found, crs),
    }


def corners_of(low: tuple[float, ...], high: tuple[float, ...]) -> list[tuple[float, float]]:
    return [(low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1])]


def read_las(path: Path, fmt: Format) -> list[Dataset]:
    header = read_header(path)
    crs = crs_of(header)
    key = crs.key if crs else None
    corners = corners_of(header.low, header.high) if header.count else []
    facts: dict[str, Any] = {
        "extent": [*header.low[:2], *header.high[:2]] if header.count else None,
        "heights": [header.low[2], header.high[2]] if header.count else None,
        "version": f"LAS {header.version}",
        "compression": "COPC" if header.is_copc else "LAZ" if header.packed else None,
        "software": header.software or None,
        "point_format": header.format,
        "created": header.created,
        "has_coordinates": header.count > 0,
    }
    if header.count:
        seen = read_points(path, header, LOOKED_AT)
        real = seen.places[~np.isin(seen.classes, NOISE), 2]
        if len(real):  # a bird or a wrong echo says nothing about the place
            facts["heights"] = [float(real.min()), float(real.max())]
        facts |= {
            "has_colours": has_colours(seen), "returns": seen.returns,
            "classes": shares(seen.classes), "density": density(header, seen, key),
        }  # fmt: skip
    return [
        Dataset(
            layer="", name=stem(path), kind="pointcloud", format=fmt.name,
            geometry_type="Point", feature_count=header.count, facts=facts,
            **placed(place(corners, key), crs),
        )
    ]  # fmt: skip


def stem(path: Path) -> str:
    """`terrain.copc.laz` is called terrain."""
    return path.name.split(".copc.")[0] if ".copc." in path.name.lower() else path.stem


def density(header: Header, found: Points, crs: str | None) -> float | None:
    """Points per square metre where there are any, from the cells that a sample fills."""
    west, south = header.low[:2]
    wide, high = header.high[0] - west, header.high[1] - south
    places = found.places
    if len(places) < 100 or wide <= 0 or high <= 0:
        return None
    # Points of one piece lie together, so that only the number of pieces counts.
    alone = len(places) / 12 if found.even else found.pieces / 3
    side = math.sqrt(wide * high / max(1, alone))
    cells = np.floor((places[:, :2] - [west, south]) / side).astype(np.int64)
    used = len(np.unique(cells[:, 0] * 1_000_003 + cells[:, 1]))
    middle = (west + wide / 2, south + high / 2)
    metres = ground_size(middle, (middle[0] + side, middle[1]), (middle[0], middle[1] - side), crs)
    area = used * (metres or side) ** 2
    return float(header.count / area) if area > 0 else None


# ---------- E57 ----------

PAGE = 1024  # the last 4 bytes of each page are a checksum
E57 = "{http://www.astm.org/COMMIT/E57/2010-e57-v1.0}"
LARGEST_XML = 60_000_000


def read_e57(path: Path, fmt: Format) -> list[Dataset]:
    """What the description at the end of the file says. The points themselves stay unread."""
    with Path(extended(path)).open("rb") as file:
        head = file.read(48)
        if head[:8] != b"ASTM-E57" or len(head) < 48:
            raise RuntimeError("This is not an E57 file.")
        at, length, page = struct.unpack_from("<24xQQQ", head)[:3]
        if length > LARGEST_XML or page != PAGE:
            raise RuntimeError("This E57 file is built in a way GeoDaCat does not know.")
        file.seek(at // PAGE * PAGE)
        pages = file.read((length // (PAGE - 4) + 2) * PAGE)
    body = b"".join(pages[i : i + PAGE - 4] for i in range(0, len(pages), PAGE))
    root = ElementTree.fromstring(body[at % PAGE :][:length])
    scans, count = [], 0
    low, high = [math.inf] * 3, [-math.inf] * 3
    for scan in root.findall(f"{E57}data3D/{E57}vectorChild"):
        points = scan.find(f"{E57}points")
        number = int(points.get("recordCount", "0")) if points is not None else 0
        count += number
        scans.append({"name": scan.findtext(f"{E57}name") or "", "points": number})
        bounds = scan.find(f"{E57}cartesianBounds")
        if bounds is None:
            continue
        moved = [value(scan, f"{E57}pose/{E57}translation/{E57}{a}") for a in "xyz"]
        for i, axis in enumerate("xyz"):
            low[i] = min(low[i], value(bounds, f"{E57}{axis}Minimum") + moved[i])
            high[i] = max(high[i], value(bounds, f"{E57}{axis}Maximum") + moved[i])
    known = math.isfinite(sum(low) + sum(high))
    described = (root.findtext(f"{E57}coordinateMetadata") or "").strip()
    crs = None
    if described:
        srs = osr.SpatialReference()
        try:
            srs.SetFromUserInput(described)
            crs = read_crs(srs)
        except RuntimeError:
            pass
    return [
        Dataset(
            layer="", name=path.stem, kind="pointcloud", format=fmt.name, geometry_type="Point",
            feature_count=count,
            facts={
                "extent": [*low[:2], *high[:2]] if known else None,
                "heights": [low[2], high[2]] if known else None,
                "has_coordinates": known,
                "scans": scans[:200],
                "scan_count": len(scans),
                "software": (root.findtext(f"{E57}e57LibraryVersion") or "")[:200] or None,
            },
            **placed(place(corners_of(tuple(low), tuple(high)) if known else [],
                           crs.key if crs else None), crs),
        )
    ]  # fmt: skip


def value(node: ElementTree.Element, path: str) -> float:
    """Numbers may be written in full or left out when they are 0."""
    written = node.findtext(path)
    return float(written) if written and written.strip() else 0.0
