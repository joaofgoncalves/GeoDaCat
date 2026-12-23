"""Finds out which of the files in a folder are the ones that an entry has lost.

Names, sizes and dates are known from listings. Content is known only for files that are in the
catalogue already. Several equal files are told apart by the move that their neighbours made.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import IntEnum

from geodacat.crawl.moves import ends_of
from geodacat.paths import bare, separator_of

Parts = tuple[str, ...]
Move = tuple[Parts, Parts]  # the folders that differ: from, to
MANY = 3  # files that made the same move before it counts as evidence for another one
MOVES_TRIED = 50


class Level(IntEnum):
    certain = 0  # the same content, or the same names, sizes and dates
    likely = 1  # the same name and size, or the same name after the same move as its neighbours
    possible = 2  # the same name only
    copy = 3  # fits, but was in the catalogue before the other one vanished


def parts_of(root: str, path: str) -> Parts:
    """The full path in lower case, as a list of folders and the name."""
    return tuple(p for p in f"{root}/{path}".replace("\\", "/").lower().split("/") if p)


@dataclass(frozen=True, eq=False)  # each is itself, which makes a fast key
class Lost:
    """An entry whose file is gone."""

    id: int
    uid: str
    source_id: int
    root: str
    path: str
    name: str
    format: str
    size: int
    signature: str
    fingerprint: str | None
    seen_at: str  # the last scan that found it; empty when nobody knows


@dataclass(frozen=True, eq=False)
class Found:
    """A file that may be the one. `entry` is set when the catalogue knows it already."""

    root: str
    path: str
    folder: str
    name: str
    format: str
    members: tuple[str, ...]
    size: int
    modified_at: str
    signature: str
    cloud_only: bool
    source_id: int | None
    entry: int | None = None
    fingerprint: str | None = None
    made_at: str = ""  # when its entry was made


@dataclass(frozen=True)
class Pair:
    lost: Lost
    found: Found
    level: Level


@dataclass
class Plan:
    pairs: list[Pair] = field(default_factory=list)
    unclear: list[tuple[Lost, int]] = field(default_factory=list)  # with how many files that fit
    nothing: list[Lost] = field(default_factory=list)


def move_between(old: Parts, new: Parts) -> Move:
    """`d:/gis/rivers/a.shp` to `e:/old/rivers/a.shp` is the move from `d:/gis` to `e:/old`."""
    same = 0
    while same < min(len(old), len(new)) and old[-1 - same] == new[-1 - same]:
        same += 1
    return old[: len(old) - same], new[: len(new) - same]


def agreement(old: Parts, new: Parts) -> int:
    """How many of the last parts of two paths are the same."""
    return len(old) - len(move_between(old, new)[0])


class Matcher:
    def __init__(self, found: Iterable[Found]) -> None:
        self.by_signature: dict[str, list[Found]] = defaultdict(list)
        self.by_content: dict[str, list[Found]] = defaultdict(list)
        self.by_name: dict[tuple[str, str], list[Found]] = defaultdict(list)
        self.paths: dict[Found, Parts] = {}
        for file in found:
            self.paths[file] = parts_of(file.root, file.path)
            self.by_signature[file.signature].append(file)
            self.by_name[file.name.lower(), file.format].append(file)
            if file.fingerprint:
                for form in {file.fingerprint, ends_of(file.fingerprint)}:
                    self.by_content[form].append(file)

    def options(self, lost: Lost) -> list[tuple[Level, Found]]:
        """All files that fit, each with the best reason."""
        levels: dict[Found, Level] = {}
        for file in self.by_name.get((lost.name.lower(), lost.format), ()):
            levels[file] = Level.likely if file.size == lost.size else Level.possible
        for file in self.by_signature.get(lost.signature, ()):
            levels[file] = Level.certain
        if lost.fingerprint:
            for file in self.by_content.get(lost.fingerprint, ()):
                levels[file] = Level.certain
        return [
            (Level.copy if file.made_at and file.made_at < lost.seen_at else level, file)
            for file, level in levels.items()
            if file.entry != lost.id
        ]

    def match(self, losts: Iterable[Lost]) -> Plan:
        plan = Plan()
        chosen: list[Pair] = []
        open_: list[tuple[Lost, list[tuple[Level, Found]]]] = []
        moves: Counter[Move] = Counter()
        for lost in losts:
            options = self.options(lost)
            if not options:
                plan.nothing.append(lost)
                continue
            old = parts_of(lost.root, lost.path)
            best = self.single_best(old, options)
            if best and best[0] <= Level.likely:
                chosen.append(Pair(lost, best[1], best[0]))
                moves[move_between(old, self.paths[best[1]])] += 1
            else:
                open_.append((lost, options))
        likely_moves = [m for m, n in moves.most_common(MOVES_TRIED) if n >= MANY]
        for lost, options in open_:
            pair = self.by_neighbours(lost, options, likely_moves)
            if pair is None and (best := self.single_best(parts_of(lost.root, lost.path), options)):
                pair = Pair(lost, best[1], best[0])
            if pair:
                chosen.append(pair)
            else:
                plan.unclear.append((lost, len(options)))
        self.one_to_one(chosen, plan)
        return plan

    def single_best(
        self, old: Parts, options: list[tuple[Level, Found]]
    ) -> tuple[Level, Found] | None:
        """The option with the best reason and the most similar folders. None if two are equal."""
        ranked = sorted((level, -agreement(old, self.paths[f]), i)
                        for i, (level, f) in enumerate(options))  # fmt: skip
        if len(ranked) > 1 and ranked[0][:2] == ranked[1][:2]:
            return None
        return options[ranked[0][2]]

    def by_neighbours(
        self, lost: Lost, options: list[tuple[Level, Found]], moves: list[Move]
    ) -> Pair | None:
        old = parts_of(lost.root, lost.path)
        at = {self.paths[file]: (level, file) for level, file in options if level != Level.copy}
        for before, after in moves:
            if old[: len(before)] == before and (hit := at.get(after + old[len(before) :])):
                return Pair(lost, hit[1], min(hit[0], Level.likely))
        return None

    def one_to_one(self, chosen: list[Pair], plan: Plan) -> None:
        """A file can only be one of the lost ones. The best reason wins, and equals both lose."""
        wanted: dict[Found, list[tuple[int, int, int]]] = defaultdict(list)
        for i, pair in enumerate(chosen):
            old = parts_of(pair.lost.root, pair.lost.path)
            rank = (int(pair.level), -agreement(old, self.paths[pair.found]), i)
            wanted[pair.found].append(rank)
        for ranks in wanted.values():
            ranks.sort()
            clear = len(ranks) == 1 or ranks[0][:2] != ranks[1][:2]
            for place, (_, _, i) in enumerate(ranks):
                if clear and place == 0:
                    plan.pairs.append(chosen[i])
                else:
                    plan.unclear.append((chosen[i].lost, 1))
        plan.pairs.sort(
            key=lambda pair: (pair.level, pair.lost.root.lower(), pair.lost.path.lower())
        )


def moves_of(pairs: Iterable[Pair]) -> list[tuple[str, str, int]]:
    """The moves in a plan as people would say them, the largest first."""
    counts: Counter[tuple[str, str]] = Counter()
    for pair in pairs:
        first, second = separator_of(pair.lost.root), separator_of(pair.found.root)
        old = full_path(pair.lost.root, pair.lost.path).split(first)
        new = full_path(pair.found.root, pair.found.path).split(second)
        while len(old) > 1 and len(new) > 1 and old[-1].lower() == new[-1].lower():
            old.pop()
            new.pop()
        counts[first.join(old), second.join(new)] += 1
    return [(old, new, n) for (old, new), n in counts.most_common()]


def full_path(root: str, path: str) -> str:
    separator = separator_of(root)
    inside = path.rstrip("/").replace("/", separator)
    return f"{bare(root)}{separator}{inside}" if inside else bare(root)
