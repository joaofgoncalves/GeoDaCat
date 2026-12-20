"""Drawings and building models: DWG and IFC. DXF is read by GDAL. Runs only in a worker process."""

import io
import math
import re
import struct
from collections import Counter
from pathlib import Path
from typing import Any

from PIL import Image

from geodacat.extract.meshes import identify_text
from geodacat.extract.model import MAX_TEXT, Crs, Dataset, placed
from geodacat.formats import Format
from geodacat.geometry import place
from geodacat.paths import extended
from geodacat.preview.image import NoPreview

VERSIONS = {
    "AC1009": "R11/R12", "AC1012": "R13", "AC1014": "R14", "AC1015": "2000", "AC1018": "2004",
    "AC1021": "2007", "AC1024": "2010", "AC1027": "2013", "AC1032": "2018",
}  # fmt: skip
CHUNK = 8_000_000
AROUND = 60.0  # metres around the one point that a building model gives


def version_name(code: str) -> str:
    return f"AutoCAD {VERSIONS[code]}" if code in VERSIONS else code


# ---------- DWG ----------


def read_dwg(path: Path, fmt: Format) -> list[Dataset]:
    """Nothing free reads the shapes of new drawings. This is better than nothing."""
    with Path(extended(path)).open("rb") as file:
        code = file.read(6).decode("ascii", errors="replace")
    if not re.fullmatch(r"AC\d{4}|AC\d\.\d+|MC0\.0", code):
        raise RuntimeError("This is not a DWG file.")
    return [
        Dataset(
            layer="", name=path.stem, kind="cad", format=fmt.name, placement="no-crs",
            facts={"version": version_name(code), "only_described": True},
        )
    ]  # fmt: skip


def dwg_picture(path: Path) -> Image.Image:
    """The small picture that AutoCAD keeps in the file."""
    with Path(extended(path)).open("rb") as file:
        head = file.read(0x11)
        if len(head) < 0x11:
            raise NoPreview("The file is cut off.")
        file.seek(struct.unpack_from("<I", head, 0x0D)[0] + 20)  # behind a marker and the size
        count = file.read(1)
        table = file.read(9 * count[0]) if count else b""
        for i in range(len(table) // 9):
            kind, start, size = struct.unpack_from("<BII", table, 9 * i)
            if kind not in (2, 6) or not 0 < size < 50_000_000:
                continue
            file.seek(start)
            data = file.read(size)
            if kind == 2:  # a bitmap without the header of a file
                length = struct.unpack_from("<I", data)[0]
                bits = struct.unpack_from("<H", data, 14)[0]
                used = struct.unpack_from("<I", data, 32)[0] or (1 << bits if bits <= 8 else 0)
                data = struct.pack("<2sIII", b"BM", 14 + size, 0, 14 + length + 4 * used) + data
            try:
                return Image.open(io.BytesIO(data)).convert("RGBA")
            except OSError:
                continue
    raise NoPreview("The drawing has no picture in it, and GeoDaCat cannot draw its content.")


# ---------- IFC ----------

ENTITY = re.compile(rb"=\s*(IFC[A-Z0-9]+)\s*\(", re.I)
PLACE = re.compile(
    rb"=\s*(IFCSITE|IFCPROJECT|IFCMAPCONVERSION|IFCPROJECTEDCRS|IFCBUILDING)\s*\((.*?)\)\s*;",
    re.I | re.S,
)
COUNTED = {
    "IFCWALL": "walls", "IFCWALLSTANDARDCASE": "walls", "IFCSLAB": "slabs", "IFCDOOR": "doors",
    "IFCWINDOW": "windows", "IFCCOLUMN": "columns", "IFCBEAM": "beams", "IFCSPACE": "rooms",
    "IFCBUILDINGSTOREY": "storeys", "IFCSTAIR": "stairs", "IFCROOF": "roofs",
    "IFCBUILDING": "buildings",
    "IFCFURNISHINGELEMENT": "furniture", "IFCRAILING": "railings", "IFCBRIDGE": "bridges",
    "IFCROAD": "roads",
}  # fmt: skip


def arguments(text: bytes) -> list[str]:
    """The values in the brackets of an entity, without losing commas inside texts and lists."""
    found, depth, quoted, start = [], 0, False, 0
    written = text.decode("latin-1")
    for i, letter in enumerate(written):
        if letter == "'":
            quoted = not quoted
        elif not quoted and letter in "()":
            depth += 1 if letter == "(" else -1
        elif letter == "," and not quoted and depth == 0:
            found.append(written[start:i].strip())
            start = i + 1
    return [*found, written[start:].strip()]


def words(value: str) -> str:
    r"""`'Caf\X2\00E9\X0\'` is how IFC writes `Café`."""
    if not value.startswith("'"):
        return ""
    text = re.sub(
        r"\\X2\\([0-9A-F]+)\\X0\\",
        lambda m: bytes.fromhex(m[1]).decode("utf-16-be", errors="replace"), value.strip("'"),
    )  # fmt: skip
    return text.replace("''", "'")[:MAX_TEXT]


def degrees(value: str) -> float | None:
    """`(38,42,30,500000)` is degrees, minutes, seconds and millionths."""
    numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", value)]
    if len(numbers) < 3:
        return None
    parts = [*numbers, 0.0][:4]
    sign = -1 if any(n < 0 for n in parts) else 1
    d, m, s, millionths = (abs(n) for n in parts)
    return sign * (d + m / 60 + (s + millionths / 1e6) / 3600)


def read_ifc(path: Path, fmt: Format) -> list[Dataset]:
    counts: Counter[str] = Counter()
    named: dict[str, list[list[str]]] = {}
    with Path(extended(path)).open("rb") as file:
        head = file.read(20_000)
        if b"ISO-10303-21" not in head[:200]:
            raise RuntimeError("This is not an IFC file.")
        file.seek(0)
        rest = b""
        while chunk := file.read(CHUNK):
            block = rest + chunk
            end = block.rfind(b";") + 1
            block, rest = block[:end], block[end:]
            counts.update(name.decode().upper() for name in ENTITY.findall(block))
            for name, values in PLACE.findall(block):
                found = named.setdefault(name.decode().upper(), [])
                if len(found) < 20:
                    found.append(arguments(values))
    if not counts:
        raise RuntimeError("The model is empty.")
    schema = re.search(rb"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", head)
    program = re.search(rb"FILE_NAME\s*\((.*?)\)\s*;", head, re.S)
    about = arguments(program[1]) if program else []
    status = ifc_place(named)
    parts: Counter[str] = Counter()
    for name, number in counts.items():
        if name in COUNTED:
            parts[COUNTED[name]] += number
    project = next(iter(named.get("IFCPROJECT", [])), [])
    return [
        Dataset(
            layer="", name=path.stem, kind="cad", format=fmt.name,
            feature_count=sum(counts.values()),
            facts={
                "version": schema[1].decode("latin-1") if schema else None,
                "title": words(project[2]) if len(project) > 2 else None,
                "software": words(about[5]) if len(about) > 5 else None,
                "kinds": [{"name": k, "count": n} for k, n in parts.most_common()],
                "only_described": True,
            },
            **status,
        )
    ]  # fmt: skip


def ifc_place(named: dict[str, list[list[str]]]) -> dict[str, Any]:
    """From the coordinates of a survey if there are any, else from the degrees of the site."""
    for values in named.get("IFCMAPCONVERSION", []):
        system: Crs | None = None
        for other in named.get("IFCPROJECTEDCRS", []):
            system = system or identify_text(words(other[0]))
        try:
            east, north = float(values[2]), float(values[3])
        except (IndexError, ValueError):
            continue
        if system and (east or north):
            return placed(place(square(east, north, AROUND, AROUND), system.key), system)
    for values in named.get("IFCSITE", []):
        if len(values) > 10 and (lat := degrees(values[9])) and (lon := degrees(values[10])):
            wgs84 = identify_text("EPSG:4326")
            high = AROUND / 111_320
            wide = high / max(0.1, math.cos(math.radians(lat)))
            return placed(place(square(lon, lat, wide, high), "EPSG:4326"), wgs84)
    return {"placement": "no-crs"}


def square(x: float, y: float, wide: float, high: float) -> list[tuple[float, float]]:
    return [(x - wide, y - high), (x + wide, y - high), (x + wide, y + high), (x - wide, y + high)]
