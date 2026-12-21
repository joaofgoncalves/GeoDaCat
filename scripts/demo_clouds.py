"""Makes a few point clouds of invented places: a survey from the air and a scanned room.

python scripts/demo_clouds.py FOLDER

The survey is stored in blocks, as many programs do, so that a preview of a few runs of points
would show gaps.
"""

import struct
import sys
from pathlib import Path
from typing import Any

import numpy as np

WEST, SOUTH = -87_000.0, -100_000.0  # EPSG:3763, in Lisbon
Array = Any


def write(path: Path, places: Array, classes: Array, colours: Array | None, code: int) -> None:
    """LAS 1.2, which nearly every program reads. No packing, so nothing else is needed."""
    kind, length = (2, 26) if colours is not None else (0, 20)
    low, high = places.min(axis=0), places.max(axis=0)
    offset = np.floor(low)
    table = np.zeros((len(places), length), dtype=np.uint8)
    table[:, :12] = np.round((places - offset) * 1000).astype("<i4").view(np.uint8).reshape(-1, 12)
    table[:, 14] = 0x09
    table[:, 15] = classes
    if colours is not None:
        table[:, 20:26] = (colours.astype("<u2") * 257).view(np.uint8).reshape(-1, 6)
    keys = struct.pack("<8H", 1, 1, 0, 1, 3072, 0, 1, code)
    record = struct.pack("<2x16sHH32x", b"LASF_Projection", 34735, len(keys)) + keys
    start = 227 + (len(record) if code else 0)
    header = bytearray(227)
    struct.pack_into("<4s20xBB32s32sHHHII", header, 0, b"LASF", 1, 2, b"demo", b"GeoDaCat demo",
                     100, 2024, 227, start, 1 if code else 0)  # fmt: skip
    struct.pack_into("<BHI", header, 104, kind, length, len(places))
    struct.pack_into("<12d", header, 131, 0.001, 0.001, 0.001, *offset,
                     high[0], low[0], high[1], low[1], high[2], low[2])  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(header) + (record if code else b"") + table.tobytes())


def survey(random: np.random.Generator, count: int = 700_000, side: float = 240.0) -> Any:
    x, y = random.random(count) * side, random.random(count) * side
    z = 60 + 25 * np.sin(x / 70) * np.cos(y / 55) + random.normal(0, 0.05, count)
    classes = np.full(count, 2, dtype=np.uint8)
    built = (x % 80 < 14) & (y % 60 < 10)
    z[built] += 7
    classes[built] = 6
    wood = (np.hypot(x - 170, y - 160) < 55) & (random.random(count) < 0.7) & ~built
    z[wood] += 12 * random.random(int(wood.sum())) ** 0.4
    classes[wood] = 5
    shades = {2: (150, 140, 90), 5: (60, 100, 45), 6: (185, 90, 65)}
    colours = np.array([shades.get(i, (0, 0, 0)) for i in range(7)])[classes]
    pond = np.hypot(x - 60, y - 190) < 22  # water gives no echo
    order = np.argsort((y // 12) * 1000 + x // 12, kind="stable")
    order = order[~pond[order]]
    return np.column_stack([x + WEST, y + SOUTH, z])[order], classes[order], colours[order]


def room(random: np.random.Generator, count: int = 300_000) -> Array:
    size = np.array([8.0, 5.0, 2.7])
    places = random.random((count, 3)) * size
    side = random.integers(0, 6, count)
    places[np.arange(count), side // 2] = np.where(side % 2, size[side // 2], 0)
    table = np.column_stack([1 + 1.6 * random.random((20_000, 1)), random.random((20_000, 1)) + 2,
                             np.full((20_000, 1), 0.75)])  # fmt: skip
    return np.vstack([places, table])


def build(root: Path) -> None:
    random = np.random.default_rng(3)
    places, classes, colours = survey(random)
    write(root / "Survey_2024.las", places, classes, colours, 3763)
    inside = room(random)
    write(root / "Meeting_room.las", inside, np.zeros(len(inside), np.uint8), None, 0)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
