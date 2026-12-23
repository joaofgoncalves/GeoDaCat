"""Which libraries a program for Linux needs, read from the program itself."""

import re
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

LOAD, DYNAMIC = 1, 2  # kinds of segments
NEEDED, STRINGS = 1, 5  # kinds of entries
VERSION = re.compile(rb"\bGLIBC_2\.(\d+)\b")


def is_elf(path: Path) -> bool:
    with path.open("rb") as file:
        return file.read(4) == b"\x7fELF"


def needs(path: Path) -> list[str]:
    """Names such as `libgdal.so.39`. Empty when it needs none."""
    data = path.read_bytes()
    (offset,) = struct.unpack_from("<Q", data, 32)
    size, count = struct.unpack_from("<HH", data, 54)
    loaded, dynamic = [], None
    for i in range(count):
        kind, _, at, address, _, length, _, _ = struct.unpack_from(
            "<IIQQQQQQ", data, offset + i * size
        )
        if kind == LOAD:
            loaded.append((address, at, length))
        elif kind == DYNAMIC:
            dynamic = (at, length)
    if dynamic is None:
        return []
    entries = [struct.unpack_from("<QQ", data, dynamic[0] + i) for i in range(0, dynamic[1], 16)]
    where = next(value for kind, value in entries if kind == STRINGS)
    strings = next(where - a + at for a, at, length in loaded if a <= where < a + length)

    def text(position: int) -> str:
        start = strings + position
        return data[start : data.index(b"\0", start)].decode()

    return [text(value) for kind, value in entries if kind == NEEDED]


def newest_glibc(path: Path) -> int:
    """The second number of the newest glibc that it asks for, such as 28."""
    return max((int(n) for n in VERSION.findall(path.read_bytes())), default=0)


@dataclass
class Closure:
    libraries: dict[str, Path] = field(default_factory=dict)  # name that is asked for, its file
    outside: dict[str, set[str]] = field(default_factory=dict)  # name, who asks for it


def closure(starting: Iterable[Path], folder: Path) -> Closure:
    """Everything in the folder that these files need, and what is not there."""
    found, waiting, seen = Closure(), [p.resolve() for p in starting], set()
    while waiting:
        path = waiting.pop()
        if path in seen:
            continue
        seen.add(path)
        for name in needs(path):
            if (folder / name).exists():
                found.libraries[name] = (folder / name).resolve()
                waiting.append(found.libraries[name])
            elif not (path.parent / name).exists():
                found.outside.setdefault(name, set()).add(path.name)
    return found
