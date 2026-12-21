"""Guesses what a dataset is about, and from which year, by the words people use.

A guess is shown as such, with its reason, and never overrides what the data itself says. The
words are in `themes.toml`; users add their own.
"""

import re
import tomllib
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

# The last part: letters of other scripts.
PIECES = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_a-zA-Z]+")
DATE = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?!\d)")
# Not followed by a unit: "grid_2000m" and "2000x2000" are sizes.
YEAR = re.compile(
    r"(?<!\d)(?<!\dx)(1[89]\d\d|20\d\d)(?!\d)(?!\s?(?:m|km|px|x\d|k|dpi)(?![a-z]))", re.I
)
OLDEST = 1850
LETTERS = str.maketrans({"ß": "ss", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "œ": "oe", "Œ": "OE",
                         "ł": "l", "Ł": "L", "đ": "d", "Đ": "D"})  # fmt: skip


def plain(text: str) -> str:
    """Without accents, and with letters that are not made of two parts written out."""
    parts = unicodedata.normalize("NFKD", text.translate(LETTERS))
    return "".join(c for c in parts if not unicodedata.combining(c))


def split_words(text: str) -> list[str]:
    """`Lisboa_DTM_2019` and `LandCoverMap` become their words, in lower case."""
    ascii_text = plain(text)
    words = [w.lower() for w in PIECES.findall(ascii_text)]
    return words or [w.lower() for w in re.findall(r"\w+", ascii_text)]


# ---------- what words say ----------


@dataclass(frozen=True)
class Theme:
    name: str
    is_source: bool  # imagery shows something, and what it shows says more


@dataclass(frozen=True)
class Vocabulary:
    themes: dict[str, Theme]
    words: dict[str, str]  # to the name of the theme; so are the others
    weak: dict[str, tuple[str, ...]]
    columns: dict[str, str]
    stated: dict[str, str]  # official lists that metadata refer to

    def of(self, word: str, beyond: int = 2) -> str | None:
        """The word itself, or the longest beginning of it that says something. For words written
        together, `beyond` is where the last of them begins: they have to say it together."""
        if found := self.words.get(word):
            return found
        for end in range(len(word), beyond, -1):
            if found := self.words.get(word[:end] + "*"):
                return found
        return None


@lru_cache(maxsize=1)
def vocabulary() -> Vocabulary:
    entries = tomllib.loads(Path(__file__).with_name("themes.toml").read_text(encoding="utf-8"))
    themes: dict[str, Theme] = {}
    words: dict[str, str] = {}
    columns: dict[str, str] = {}
    stated: dict[str, str] = {}
    weak: dict[str, tuple[str, ...]] = {}
    for entry in entries["theme"]:
        name = entry["name"]
        themes[name] = Theme(name, entry.get("source", False))
        words |= dict.fromkeys(entry["words"].split(), name)
        columns |= dict.fromkeys(entry.get("columns", "").split(), name)
        stated |= dict.fromkeys((*entry.get("topics", ()), *entry.get("inspire", ())), name)
        for word in entry.get("weak", "").split():
            weak[word] = (*weak.get(word, ()), name)
    return Vocabulary(themes, words, weak, columns, stated)


# Between the words of a phrase. Single letters stay, because they are part of names: S2A.
BETWEEN = (
    "al an and by da das de del della der des di do dos du el et for in la las le les los of on "
    "the to und von"
)
FILLERS = frozenset(BETWEEN.split())


@dataclass(frozen=True)
class Phrase:
    """One to three neighbouring words, written together and as a person would read them. "Uso do
    Solo", "land_cover" and "s2a" are cut apart by `split_words`."""

    word: str
    shown: str
    places: tuple[int, ...]
    last: int  # where its last word begins


def phrases(text: str) -> list[Phrase]:
    """The longest first: a "sea surface temperature" is not about the weather."""
    words = [word for word in split_words(text) if word not in FILLERS]
    return [
        Phrase("".join(some), shown(some), tuple(range(i, i + size)), len("".join(some[:-1])))
        for size in (3, 2, 1)
        for i in range(len(words) - size + 1)
        for some in [words[i : i + size]]
    ]


def shown(words: list[str]) -> str:
    """`s2a` and `lc08` stay in one piece."""
    apart = not any(word.isdigit() for word in words)
    return (" " if apart else "").join(words)


@dataclass
class Evidence:
    """Points for each theme, and what they were given for."""

    points: dict[str, float] = field(default_factory=dict)
    because: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # where and which word
    sure: set[str] = field(default_factory=set)  # themes with a word that needs no support
    stated: set[str] = field(default_factory=set)
    taught: set[str] = field(default_factory=set)  # by words of the user
    seen: set[tuple[str, str, str]] = field(default_factory=set)

    def add(self, theme: str, points: float, where: str, word: str) -> None:
        if (theme, where, word) in self.seen:
            return
        self.seen.add((theme, where, word))
        self.points[theme] = self.points.get(theme, 0) + points
        self.because.setdefault(theme, []).append((where, word))

    def words(
        self, text: str, where: str, strong: float, weak: float, own: Mapping[str, str]
    ) -> None:
        """`own` are the words of the user. An empty theme says that a word means nothing."""
        known = vocabulary()
        used: set[int] = set()
        some = phrases(text)
        for phrase in some:  # what the user says comes before all of ours
            theme = own.get(phrase.word)
            if theme is None or used.intersection(phrase.places):
                continue
            used.update(phrase.places)
            if theme:
                self.add(theme, OWN_WORD * strong, where, phrase.shown)
                self.sure.add(theme)
                self.taught.add(theme)
        for phrase in some:
            if used.intersection(phrase.places):
                continue
            if theme := known.of(phrase.word, max(2, phrase.last)):
                used.update(phrase.places)
                points = strong * (SOURCE if known.themes[theme].is_source else 1)
                again = any(place == where for place, _ in self.because.get(theme, ()))
                self.add(theme, points / 2 if again else points, where, phrase.shown)
                self.sure.add(theme)
        for phrase in some:
            if not used.intersection(phrase.places):
                for theme in known.weak.get(phrase.word, ()):
                    self.add(theme, weak, where, phrase.shown)


OWN_WORD = 5.0  # times as much as a word of ours
SOURCE = 0.75  # for what only says how the data was made
STATED = 12.0  # points for a theme that the metadata names from an official list
NAME, KEYWORD, FOLDER, COLUMN = (4.0, 1.5), (3.0, 1.0), (1.6, 0.4), 1.5
MOST_FOR_COLUMNS = 4.5
MANY_COLUMNS = 3  # that say the same are as good as a clear word
FEW_COLUMNS = 0.05  # of all; less is chance
ENOUGH = 3.0  # points without any word that is clear by itself
CLOSE = 0.6  # a second theme with this share of the points makes the first one doubtful
SHOWN = 4  # reasons


def recognise(
    name: str,
    folders: Iterable[str] = (),
    keywords: Iterable[str] = (),
    topics: Iterable[str] = (),
    columns: Iterable[str] = (),
    mission: str | None = None,
    own: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """The theme, how sure it is, and why. None when there is too little to go by.

    `taught`: by a word of the user. `stated`: the metadata name it from an official list.
    `likely`: a clear word. `unsure`: something else is nearly as likely, or only a folder or a few
    attributes speak for it."""
    own = own or {}
    known = vocabulary()
    found = Evidence()
    for topic in (*topics, *keywords):
        if theme := known.stated.get(re.sub(r"[^a-z]", "", plain(topic).lower())):
            found.add(theme, STATED, "metadata", topic.strip()[:60])
            found.sure.add(theme)
            found.stated.add(theme)
    found.words(name, "name", *NAME, own)
    if mission and "Imagery" not in found.points:
        found.add("Imagery", NAME[0] * SOURCE, "mission", mission)
        found.sure.add("Imagery")
    for keyword in keywords:
        found.words(keyword, "metadata", *KEYWORD, own)
    look_at_columns(found, list(columns))
    share = 1.0
    for folder in reversed(list(folders)):
        found.words(folder, "folder", FOLDER[0] * share, FOLDER[1] * share, own)
        share /= 2
    if not found.points:
        return None
    ranked = sorted(found.points, key=lambda theme: -found.points[theme])
    best = ranked[0]
    points = found.points[best]
    if best not in found.sure and points < ENOUGH:
        return None
    second = next((theme for theme in ranked[1:] if not is_source(theme)), None)
    is_close = second is not None and found.points[second] >= CLOSE * points
    where = {place for place, _ in found.because[best]}
    many = sum(place == "columns" for place, _ in found.because[best]) >= MANY_COLUMNS
    if best in found.taught:
        certainty = "taught"
    elif best in found.stated:
        certainty = "stated"
    elif is_close or not (many or (best in found.sure and where & {"name", "metadata", "mission"})):
        certainty = "unsure"
    else:
        certainty = "likely"
    return {
        "theme": best,
        "certainty": certainty,
        "because": [{"where": place, "word": word} for place, word in found.because[best][:SHOWN]],
        "other": second if certainty == "unsure" and is_close else None,
    }


def is_source(theme: str) -> bool:
    known = vocabulary().themes.get(theme)
    return known is not None and known.is_source


def look_at_columns(found: Evidence, columns: list[str]) -> None:
    """Attributes such as `precip` or `lithology` say something. Those that all data has, such
    as `name`, `area` or `height`, are not in the lists."""
    known = vocabulary()
    hits: dict[str, list[str]] = {}
    for column in columns[:500]:
        words = {phrase.word for phrase in phrases(column)} | {"".join(split_words(column))}
        for theme in sorted({known.columns[word] for word in words if word in known.columns}):
            hits.setdefault(theme, []).append(column)
    for theme, some in hits.items():
        if len(some) < FEW_COLUMNS * len(columns):
            continue
        most = int(MOST_FOR_COLUMNS / COLUMN)
        for column in some[:most]:
            found.add(theme, COLUMN, "columns", column)


def year_in(text: str) -> int | None:
    """The latest believable year in a text."""
    newest = datetime.now(UTC).year + 1
    found = [int(match[0]) for match in DATE.findall(text)] or [int(y) for y in YEAR.findall(text)]
    found = [year for year in found if OLDEST <= year <= newest]
    return max(found) if found else None


def year(name: str, folders: Iterable[str], dates: Iterable[str]) -> tuple[int, str] | None:
    if found := year_in(name):
        return found, "name"
    if known := [y for date in dates if (y := year_in(date))]:
        return max(known), "metadata"
    for folder in reversed(list(folders)):
        if found := year_in(folder):
            return found, "folder"
    return None
