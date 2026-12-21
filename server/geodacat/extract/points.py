"""Reads the points of LAS, LAZ and COPC files. Runs only in a worker process.

Neighbours in a file are neighbours on the ground, or at least in time. A few long runs of points
therefore show a few patches of the place and leave the rest empty. So the whole file is read, in
pieces that can be unpacked side by side, and every piece hands over the same share of its points.
When a file is too large for that, pieces are taken in an order that is evenly spread at any
moment, so that reading can end when the time is up.
"""

import math
import struct
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

import lazrs
import numpy as np
from numpy.typing import NDArray

from geodacat.extract.model import MAX_TEXT, NotSpatial
from geodacat.paths import extended

Array = NDArray[Any]
COLOUR_AT = {2: 20, 3: 28, 5: 28, 7: 30, 8: 30, 10: 30}  # bytes into a point, by its format
PIECE = 50_000  # points; the usual size in packed files
AT_ONCE = 2_000_000  # points unpacked together
SMALLEST_SHARE = 0.1  # of a piece; below that, more and shorter pieces are read
SHORT = 2_000  # points of such a piece
MOST_PIECES = 4_000
LAYERED = 6  # from this format on, a packed piece can only be read as a whole
MOST_PAGES = 2_000  # of the index of a COPC file
TOO_LONG = 8_000_000  # points of one piece; a few old programs pack a whole file as one
# What the pictures and facts need. Times and the like stay packed, which saves work.
NEEDED = lazrs.DecompressionSelection(
    lazrs.SELECTIVE_DECOMPRESS_XY_RETURNS_CHANNEL | lazrs.SELECTIVE_DECOMPRESS_Z
    | lazrs.SELECTIVE_DECOMPRESS_CLASSIFICATION | lazrs.SELECTIVE_DECOMPRESS_INTENSITY
    | lazrs.SELECTIVE_DECOMPRESS_RGB
)  # fmt: skip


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


# ---------- pieces of a file ----------


@dataclass(frozen=True)
class Piece:
    at: int  # bytes into the file
    size: int  # in bytes
    count: int  # points


@dataclass(frozen=True)
class Points:
    places: NDArray[np.float64]  # x, y, z
    classes: NDArray[np.uint8]
    intensity: NDArray[np.uint16]
    colours: NDArray[np.uint8] | None
    returns: int
    even: bool = True  # every part of the file had its say
    pieces: int = 1  # from which the points come; when not even, there is nothing between them


def plain_pieces(header: Header, size: int, wanted: int) -> list[Piece]:
    """An unpacked file can be read anywhere. `size` is that of the file."""
    count = min(header.count, max(0, size - header.start) // header.length)
    share = wanted / max(1, count)
    if share >= SMALLEST_SHARE:
        firsts = np.arange(0, count, PIECE)
        long = PIECE
    else:
        number = min(MOST_PIECES, max(1, wanted // SHORT))
        firsts = (np.arange(number) * (count / number)).astype(np.int64)
        long = SHORT
    return [
        Piece(header.start + int(first) * header.length, min(long, count - int(first))
              * header.length, min(long, count - int(first)))
        for first in firsts
    ]  # fmt: skip


def packed_pieces(file: BinaryIO, header: Header, wanted: int) -> list[Piece]:
    record = header.records.get(("laszip encoded", 22204))
    if record is None:
        raise RuntimeError("The file does not say how it was packed.")
    if header.is_copc and (found := copc_pieces(file, header, wanted)):
        return found
    file.seek(header.start)
    try:
        table = lazrs.read_chunk_table(file, lazrs.LazVlr(record))
    except lazrs.LazrsError:
        return []  # written without an index, by a program that could not go back in the file
    if any(count > TOO_LONG for count, _ in table):
        return []
    pieces, at, left = [], header.start + 8, header.count
    for count, size in table:  # the last one says that it is full, though it may not be
        if left <= 0:
            break
        pieces.append(Piece(at, size, min(count, left)))
        at += size
        left -= count
    if wanted / max(1, header.count) >= SMALLEST_SHARE or len(pieces) < 2:
        return pieces
    # Only the beginning of each piece, but of as many as possible.
    number = min(len(pieces), MOST_PIECES, max(1, wanted // SHORT))
    each = max(SHORT, wanted // number)
    some = [pieces[int(i * len(pieces) / number)] for i in range(number)]
    whole = header.format >= LAYERED
    return [Piece(p.at, p.size if whole else shortened(p, each), min(each, p.count)) for p in some]


def shortened(piece: Piece, count: int) -> int:
    """Bytes that surely hold the first points of a piece. Some are packed worse than others."""
    return min(piece.size, int(piece.size * count / max(1, piece.count) * 3) + 65_536)


def copc_pieces(file: BinaryIO, header: Header, wanted: int) -> list[Piece]:
    """Such a file holds overviews: each level of its tree is a finer and even selection."""
    about = header.records["copc", 1]
    if len(about) < 56:
        return []
    pages = [struct.unpack_from("<QQ", about, 40)]
    seen: set[int] = set()
    levels: dict[int, list[Piece]] = {}
    while pages and len(seen) < MOST_PAGES:
        at, size = pages.pop(0)
        if at in seen or size > 50_000_000:
            continue
        seen.add(at)
        file.seek(at)
        data = file.read(size)
        for level, _, _, _, place, long, count in struct.iter_unpack(
            "<4iQii", data[: len(data) // 32 * 32]
        ):
            if count == -1:
                pages.append((place, long))
            elif count > 0 and long > 0:
                levels.setdefault(level, []).append(Piece(place, long, count))
    chosen: list[Piece] = []
    total = 0
    for level in sorted(levels):
        if total >= wanted:
            break
        chosen += levels[level]  # whole levels only: half a level would leave gaps
        total += sum(piece.count for piece in levels[level])
    return chosen


def spread(pieces: list[Piece]) -> Iterator[list[Piece]]:
    """Pieces to unpack together. Each round covers the whole file, between those before it."""
    total = sum(piece.count for piece in pieces)
    rounds = 1
    while rounds * AT_ONCE < total and rounds < 64:
        rounds *= 2
    bits = rounds.bit_length() - 1
    for number in range(rounds):
        first = int(format(number, f"0{bits}b")[::-1], 2) if bits else 0
        together: list[Piece] = []
        for piece in pieces[first::rounds]:
            together.append(piece)
            if sum(p.count for p in together) >= AT_ONCE:
                yield together
                together = []
        if together:
            yield together


def one_after_the_other(file: BinaryIO, header: Header) -> Iterator[Array]:
    """For packed files without pieces. Slow, but it works for all of them."""
    file.seek(header.start)
    unpack = lazrs.LasZipDecompressor(file, header.records["laszip encoded", 22204])
    for first in range(0, header.count, AT_ONCE // 4):
        room = np.zeros(min(AT_ONCE // 4, header.count - first) * header.length, dtype=np.uint8)
        unpack.decompress_many(room)
        yield room.reshape(-1, header.length)


def table_of(file: BinaryIO, header: Header, pieces: list[Piece]) -> Array:
    """The bytes of some pieces, with one line per point."""
    parts = []
    for piece in pieces:
        file.seek(piece.at)
        parts.append(file.read(piece.size))
    if not header.packed:
        data = np.frombuffer(b"".join(parts), dtype=np.uint8)
        return data[: len(data) // header.length * header.length].reshape(-1, header.length)
    record = header.records["laszip encoded", 22204]
    room = np.zeros(sum(p.count for p in pieces) * header.length, dtype=np.uint8)
    known = [(piece.count, piece.size) for piece in pieces]
    lazrs.decompress_points_with_chunk_table(b"".join(parts), record, room, known, NEEDED)
    return room.reshape(-1, header.length)


# ---------- points ----------


def read_points(path: Path, header: Header, wanted: int, seconds: float = 60.0) -> Points:
    """About `wanted` points, the same share of every part of the file."""
    until = time.monotonic() + seconds
    rng = np.random.default_rng(11)  # the same file always gives the same points
    used = filled = 0
    with Path(extended(path)).open("rb") as file:
        size = Path(extended(path)).stat().st_size
        if header.packed:
            pieces = packed_pieces(file, header, wanted)
        else:
            pieces = plain_pieces(header, size, wanted)
        total = sum(piece.count for piece in pieces) or header.count
        share = min(1.0, wanted / max(1, total))
        room = np.empty((math.ceil(total * share), header.length), dtype=np.uint8)
        tables = (
            ((table_of(file, header, together), len(together)) for together in spread(pieces))
            if pieces
            else ((table, 0) for table in one_after_the_other(file, header))
        )
        ended = True
        for table, number_of in tables:
            used += number_of
            if share < 1:
                # Not every n-th, or the pattern of a scanner could fall in step with it.
                number = int(len(table) * share)
                table = table[((np.arange(number) + rng.random(number)) / share).astype(np.int64)]
            room[filled : filled + len(table)] = table
            filled += len(table)
            if time.monotonic() > until:
                ended = used == len(pieces) and bool(pieces)
                break
    # The levels of a COPC file are even by themselves, though they leave most points out.
    even = ended and (header.is_copc or total >= header.count * 0.99)
    return points_of(room[:filled], header, even, max(1, used))


def points_of(table: Array, header: Header, even: bool, pieces: int) -> Points:
    whole = table[:, :12].copy().view("<i4").astype(np.float64)
    places = whole * np.array(header.scale) + np.array(header.offset)
    modern = header.format >= LAYERED
    classes = table[:, 16] if modern else table[:, 15] & 0x1F
    returns = (table[:, 14] >> 4) if modern else (table[:, 14] >> 3) & 0x07
    colours = None
    at = COLOUR_AT.get(header.format)
    if at is not None and header.length >= at + 6:
        values = table[:, at : at + 6].copy().view("<u2")
        if len(values) and values.max() > 0:
            # Meant to use 16 bits, but many programs write 8.
            colours = (values >> 8 if values.max() > 255 else values).astype(np.uint8)
    return Points(
        places, classes.astype(np.uint8), table[:, 12:14].copy().view("<u2")[:, 0], colours,
        int(returns.max(initial=0)), even, pieces,
    )  # fmt: skip
