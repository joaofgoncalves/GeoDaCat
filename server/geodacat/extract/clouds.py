"""Point clouds: LAS, LAZ, COPC and E57. Runs only in a worker process.

LAS is simple enough to read here. `lazrs` unpacks LAZ.
"""

import math
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np
from numpy.typing import NDArray
from osgeo import osr

from geodacat.extract.crs import identify, read_crs
from geodacat.extract.model import MAX_TEXT, Crs, Dataset, NotSpatial, placed
from geodacat.formats import Format
from geodacat.geometry import ground_size, place
from geodacat.paths import extended

Array = NDArray[Any]
LOOKED_AT = 60_000  # points, for what the header does not say
RUN = 5_000  # points read in one piece; packed files can only begin at certain places
PROJECTED, GEOGRAPHIC, VERTICAL = 3072, 2048, 4096  # keys of GeoTIFF
USER_DEFINED = 32767
WKT = 2112
CLASSES = {
    0: "never classified", 1: "unclassified", 2: "ground", 3: "low vegetation",
    4: "medium vegetation", 5: "high vegetation", 6: "building", 7: "low noise", 8: "key point",
    9: "water", 10: "rail", 11: "road", 12: "overlap", 13: "wire guard", 14: "wire conductor",
    15: "transmission tower", 16: "wire connector", 17: "bridge", 18: "high noise",
}  # fmt: skip
COLOUR_AT = {2: 20, 3: 28, 5: 28, 7: 30, 8: 30, 10: 30}  # bytes into a point, by its format
NOISE = (7, 18)


@dataclass(frozen=True)
class Header:
    version: str
    software: str
    created: str | None
    start: int  # of the points, bytes into the file
    format: int
    length: int  # of one point, in bytes
    count: int
    scale: tuple[float, float, float]
    offset: tuple[float, float, float]
    low: tuple[float, float, float]
    high: tuple[float, float, float]
    packed: bool
    records: dict[tuple[str, int], bytes]  # what else the file says about itself

    @property
    def is_copc(self) -> bool:
        return ("copc", 1) in self.records


def text(data: bytes) -> str:
    return data.split(b"\0")[0].decode("utf-8", errors="replace").strip()[:MAX_TEXT]


def read_header(path: Path) -> Header:
    size = Path(extended(path)).stat().st_size
    with Path(extended(path)).open("rb") as file:
        raw = file.read(375)
        if raw[:4] != b"LASF":
            if raw.lstrip()[:2].upper() in (b"~V", b"#~", b"# "):
                raise NotSpatial  # measurements of a borehole use the same ending
            raise RuntimeError("This is not a LAS file.")
        if len(raw) < 227:
            raise RuntimeError("The file is cut off.")
        major, minor = raw[24], raw[25]
        day, year = struct.unpack_from("<HH", raw, 90)
        head, start, number = struct.unpack_from("<HII", raw, 94)
        kind, length, count = struct.unpack_from("<BHI", raw, 104)
        values = struct.unpack_from("<12d", raw, 131)
        later = (0, 0)
        if minor >= 4 and len(raw) >= 255:
            later = struct.unpack_from("<QI", raw, 235)
            count = struct.unpack_from("<Q", raw, 247)[0] or count
        records: dict[tuple[str, int], bytes] = {}
        file.seek(head)
        for _ in range(min(number, 500)):
            about = file.read(54)
            if len(about) < 54:
                raise RuntimeError("The file is cut off.")
            owner, code, following = struct.unpack("<2x16sHH32x", about)
            records[text(owner), code] = file.read(following)
        if 0 < later[0] < size:
            file.seek(later[0])
            for _ in range(min(later[1], 500)):
                head_of = file.read(60)
                if len(head_of) < 60:
                    break
                owner, code, long = struct.unpack("<2x16sHQ32x", head_of)
                if long > 5_000_000:  # the index of a COPC file
                    file.seek(long, 1)
                    continue
                records.setdefault((text(owner), code), file.read(long))
    if length == 0 or any(not math.isfinite(v) for v in values):
        raise RuntimeError("The header of the file is damaged.")
    x2, x1, y2, y1, z2, z1 = values[6:]
    return Header(
        version=f"{major}.{minor}", software=text(raw[58:90]),
        created=f"{year}-{day:03d}" if 1990 <= year <= 2200 and 0 < day <= 366 else None,
        start=start, format=kind & 0x3F, length=length, count=count,
        scale=values[:3], offset=values[3:6], low=(x1, y1, z1), high=(x2, y2, z2),
        packed=bool(kind & 0x80) or ("laszip encoded", 22204) in records, records=records,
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


# ---------- points ----------


def raw_points(path: Path, header: Header, runs: list[tuple[int, int]]) -> Iterator[Array]:
    """The bytes of some runs of points, each as a table with one line per point."""
    with Path(extended(path)).open("rb") as file:
        if not header.packed:
            for first, number in runs:
                file.seek(header.start + first * header.length)
                data = np.frombuffer(file.read(number * header.length), dtype=np.uint8)
                yield data[: len(data) // header.length * header.length].reshape(-1, header.length)
            return
        import lazrs

        record = header.records.get(("laszip encoded", 22204))
        if record is None:
            raise RuntimeError("The file does not say how it was packed.")
        file.seek(header.start)
        unpack = lazrs.LasZipDecompressor(file, record)
        for first, number in runs:
            unpack.seek(first)
            room = np.zeros(number * header.length, dtype=np.uint8)
            unpack.decompress_many(room)
            yield room.reshape(-1, header.length)


def spread(count: int, wanted: int) -> list[tuple[int, int]]:
    """Runs of points from the whole file, because neighbours in a file are neighbours on the
    ground."""
    if count <= wanted:
        return [(i, min(RUN * 10, count - i)) for i in range(0, count, RUN * 10)]
    number = max(1, wanted // RUN)
    step = count / number
    return [(int(i * step), min(RUN, count - int(i * step))) for i in range(number)]


@dataclass(frozen=True)
class Points:
    places: NDArray[np.float64]  # x, y, z
    classes: NDArray[np.uint8]
    colours: NDArray[np.uint8] | None
    returns: int


def read_points(path: Path, header: Header, wanted: int) -> Points:
    """Up to about `wanted` points from all over the file."""
    tables = list(raw_points(path, header, spread(header.count, wanted)))
    table = np.concatenate(tables) if tables else np.zeros((0, header.length), dtype=np.uint8)
    whole = table[:, :12].copy().view("<i4").astype(np.float64)
    places = whole * np.array(header.scale) + np.array(header.offset)
    modern = header.format >= 6
    classes = table[:, 16] if modern else table[:, 15] & 0x1F
    returns = (table[:, 14] >> 4) if modern else (table[:, 14] >> 3) & 0x07
    colours = None
    at = COLOUR_AT.get(header.format)
    if at is not None and header.length >= at + 6:
        values = table[:, at : at + 6].copy().view("<u2")
        if len(values) and values.max() > 0:
            # Meant to use 16 bits, but many programs write 8.
            colours = (values >> 8 if values.max() > 255 else values).astype(np.uint8)
    return Points(places, classes.astype(np.uint8), colours, int(returns.max(initial=0)))


@lru_cache(maxsize=1)
def cached_points(path: str, changed: int, wanted: int) -> tuple[Header, Points]:
    header = read_header(Path(path))
    return header, read_points(Path(path), header, wanted)


def points_to_draw(path: Path, wanted: int) -> tuple[Header, Points]:
    """Kept for a moment, because the same cloud is often drawn several times in a row."""
    return cached_points(str(path), Path(extended(path)).stat().st_mtime_ns, wanted)


# ---------- facts ----------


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
        codes, numbers = np.unique(seen.classes, return_counts=True)
        real = seen.places[~np.isin(seen.classes, NOISE), 2]
        if len(real):  # a bird or a wrong echo says nothing about the place
            facts["heights"] = [float(real.min()), float(real.max())]
        facts |= {
            "has_colours": seen.colours is not None,
            "returns": seen.returns,
            # From a sample, so these are shares and not counts.
            "classes": [
                {"code": int(c), "name": CLASSES.get(int(c), f"class {c}"),
                 "share": float(n / len(seen.classes))}
                for c, n in sorted(zip(codes, numbers, strict=True), key=lambda x: -x[1])
            ],
            "density": density(header, seen.places, key),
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


def density(header: Header, places: Array, crs: str | None) -> float | None:
    """Points per square metre where there are any, from the cells that a sample fills."""
    west, south = header.low[:2]
    wide, high = header.high[0] - west, header.high[1] - south
    if len(places) < 100 or wide <= 0 or high <= 0:
        return None
    side = math.sqrt(wide * high / max(1, len(places) / 12))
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
