"""Reads models that are written as text, often several hundred MB of it.

Libraries go through such a file line by line. Here whole blocks of numbers are read at once, which
takes a fraction of the time and of the memory. Runs only in a worker process.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from geodacat.extract.solids import Array
from geodacat.paths import extended

Ints = NDArray[np.int64]
Mask = NDArray[np.bool_]
BLOCK = 8_000_000  # bytes read at once
LONGEST = 18  # digits that a whole number of 64 bits can hold

GAP, DIGIT, POINT, MINUS, POWER, STRANGE = range(6)
MEANING = np.full(256, STRANGE, dtype=np.uint8)
MEANING[list(b" \t\r\n/+vtnf")] = GAP  # the letters are those at the beginning of lines
MEANING[list(b"0123456789")] = DIGIT
MEANING[ord(".")], MEANING[ord("-")] = POINT, MINUS
MEANING[list(b"eE")] = POWER
SPACES = bytes.maketrans(b"vtnf/", b"     ")
TENS = 10.0 ** np.arange(LONGEST + 1)


class Unusual(Exception):
    """Written in a way that is not known here. Another reader may know it."""


def blocks_of(path: Path) -> Iterator[bytes]:
    """The file in pieces that end with a line."""
    rest = b""
    with Path(extended(path)).open("rb") as file:
        if file.read(3) != b"\xef\xbb\xbf":
            file.seek(0)
        while block := file.read(BLOCK):
            end = block.rfind(b"\n") + 1
            if end == 0:
                rest += block
                continue
            yield rest + block[:end]
            rest = block[end:]
    if rest.strip():
        yield rest + b"\n"


@dataclass(frozen=True)
class Block:
    text: NDArray[np.uint8]
    starts: Ints
    ends: Ints
    first: NDArray[np.uint8]  # the first two letters of each line, after spaces
    second: NDArray[np.uint8]

    @classmethod
    def of(cls, data: bytes) -> "Block":
        text = np.frombuffer(data, np.uint8)
        ends = np.flatnonzero(text == ord("\n"))
        starts = np.concatenate([[0], ends[:-1] + 1])
        begin = starts.copy()
        for _ in range(64):
            early = np.flatnonzero((text[begin] == ord(" ")) | (text[begin] == ord("\t")))
            if len(early) == 0:
                break
            begin[early] += 1  # never beyond the end of the line, which is no space
        return cls(text, starts, ends, text[begin], text[np.minimum(begin + 1, len(text) - 1)])

    @property
    def is_apart(self) -> Mask:
        """The first word of the line is a single letter."""
        found: Mask = (self.second == ord(" ")) | (self.second == ord("\t"))
        return found

    def line(self, number: int) -> str:
        data = self.text[self.starts[number] : self.ends[number]].tobytes()
        return data.decode("utf-8", errors="replace").strip()


@dataclass(frozen=True)
class Lines:
    """Lines of one sort out of a block, one after the other."""

    text: NDArray[np.uint8]
    starts: Ints
    meaning: NDArray[np.uint8]

    @classmethod
    def of(cls, block: Block, wanted: Mask) -> "Lines":
        starts, ends = block.starts, block.ends
        (at,) = np.nonzero(wanted)
        if at[-1] - at[0] + 1 == len(at):  # usually they stand together
            text = block.text[starts[at[0]] : ends[at[-1]] + 1]
            first = starts[at] - starts[at[0]]
        else:
            sizes = ends - starts + 1
            text = block.text[np.repeat(wanted, sizes)]
            first = np.concatenate([[0], np.cumsum(sizes[at])[:-1]])
        meaning = MEANING[text]
        if (meaning == STRANGE).any():
            raise Unusual("There is something else among the numbers.")
        return cls(text, first, meaning)

    @property
    def has_powers(self) -> bool:
        return bool((self.meaning == POWER).any())

    def words(self) -> tuple[Ints, Ints]:
        """Where each number begins and ends, without its sign."""
        inside = (self.meaning == DIGIT) | (self.meaning == POINT)
        return edges_of(inside)

    def per_line(self, at: Ints) -> Ints:
        """How many of these places are on each line."""
        before = np.searchsorted(at, self.starts)
        return np.diff(before, append=len(at))

    def floats(self) -> tuple[Array, Ints]:
        """All numbers, and how many are on each line."""
        if self.has_powers:
            begins, _ = edges_of(self.meaning != GAP)
            values = np.fromstring(self.text.tobytes().translate(SPACES), sep=" ")
            if len(values) != len(begins):
                raise Unusual("There is something else among the numbers.")
            return values, self.per_line(begins)
        begins, ends = self.words()
        if len(begins) == 0:
            return np.zeros(0), np.zeros(len(self.starts), dtype=np.int64)
        wide = ends - begins
        if wide.max() > LONGEST:
            values = np.fromstring(self.text.tobytes().translate(SPACES), sep=" ")
            if len(values) != len(begins):
                raise Unusual("There is something else among the numbers.")
            return values, self.per_line(begins)
        whole = np.zeros(len(begins), dtype=np.int64)
        behind = np.zeros(len(begins), dtype=np.int64)  # digits after the point
        after = np.zeros(len(begins), dtype=bool)
        for column in range(int(wide.max())):
            here = slice(None) if column < wide.min() else np.flatnonzero(wide > column)
            letter = self.text[begins[here] + column]
            is_digit = letter != ord(".")
            old = whole[here]
            whole[here] = np.where(is_digit, old * 10 + letter.astype(np.int64) - 48, old)
            behind[here] += after[here] & is_digit
            after[here] |= ~is_digit
        values = whole / TENS[behind]
        return np.where(self.is_negative(begins), -values, values), self.per_line(begins)

    def integers(self) -> tuple[Ints, Ints]:
        if self.has_powers or (self.meaning == POINT).any():
            raise Unusual("The number of a corner has to be whole.")
        begins, ends = self.words()
        values = np.zeros(len(begins), dtype=np.int64)
        if len(begins) == 0:
            return values, self.per_line(begins)
        wide = ends - begins
        if wide.max() > LONGEST:
            raise Unusual("The number of a corner is too large.")
        for column in range(int(wide.max())):
            here = slice(None) if column < wide.min() else np.flatnonzero(wide > column)
            values[here] = values[here] * 10 + self.text[begins[here] + column] - 48
        return np.where(self.is_negative(begins), -values, values), self.per_line(begins)

    def is_negative(self, begins: Ints) -> Mask:
        # Every line begins with a letter, so there is always something before a number.
        found: Mask = self.meaning[begins - 1] == MINUS
        return found


def edges_of(inside: Mask) -> tuple[Ints, Ints]:
    change = np.flatnonzero(inside[1:] != inside[:-1]) + 1
    if len(inside) and inside[0]:
        change = np.concatenate([[0], change])
    if len(change) % 2:
        change = np.append(change, len(inside))
    return change[::2], change[1::2]
