"""When data are from, as ISO: a day `2005-03-14`, a month `2005-03`, a year `2005`, or a period
of such, `2001/2010`. Its end may be open: `2015-06-23/..`.

Names are read by numbers alone, so it works in any language. They are guesses, and strict ones:
what may mean two things says no more than its year.
"""

import re
from calendar import monthrange
from collections.abc import Iterable, Iterator
from contextlib import suppress
from datetime import UTC, date, datetime
from typing import Any

OLDEST = 1850
OPEN = ".."
LAST = "9999-12-30"  # of a period without an end

YEAR = r"1[89]\d\d|20\d\d"
MONTH = r"0[1-9]|1[0-2]"
DAY = r"0[1-9]|[12]\d|3[01]"
# Not followed by a unit: "grid_2000m", "2000x2000" and "1950-2000m" are sizes.
UNIT = r"\s?(?:[ckm]?m|px|x\d|k|dpi)(?![a-z])"
YEARS = re.compile(rf"(?<!\d)(?<!\dx)({YEAR})(?!\d)(?!{UNIT})(?!-\d{{4}}{UNIT})", re.IGNORECASE)
DAYS = re.compile(rf"(?<!\d)({YEAR})([-_.]?)({MONTH})\2({DAY})(?!\d)(?!{UNIT})", re.IGNORECASE)
DAYS_FIRST = re.compile(rf"(?<!\d)({DAY})([-_.])({MONTH})\2({YEAR})(?!\d)")
MONTHS = re.compile(rf"(?<!\d)({YEAR})([-_.])({MONTH})(?!\d)(?!\2\d)(?!{UNIT})", re.IGNORECASE)
MONTHS_FIRST = re.compile(rf"(?<!\d)(?<!\d[-_.])({MONTH})[-.]({YEAR})(?!\d)")
SIX_DIGITS = re.compile(rf"(?<!\d)({YEAR})({MONTH})(?!\d)")
# Years that are part of a name: a network of protected areas, coordinate and height systems.
NAMES = re.compile(
    r"(?<![a-z])(?:(?:natura|n)[\s_-]?2000|(?:etrs|itrf|wgs|grs|nad|navd|ngvd|sirgas|egm|cgcs|jgd"
    r"|gda|nzgd|evrf|datum)[\s_-]?(?:19|20)\d\d)(?!\d)",
    re.IGNORECASE,
)
# How archives are often ordered: `2019/07/14`.
IN_FOLDERS = re.compile(rf"(?:^|/)({YEAR})/({MONTH})(?:/({DAY}))?(?=/|$)")
LONGEST_GAP = 4  # signs between the two ends of a period: "-", "_to_"

Found = tuple[int, int, str]  # where it begins and ends in the text, and what it says


def is_right(iso: str) -> bool:
    """Whether such a day, month, year or period exists."""
    if "/" in iso:
        first, _, last = iso.partition("/")
        return is_right(first) and (
            last == OPEN or (is_right(last) and first_day(first) <= last_day(last))
        )
    if not re.fullmatch(r"\d{4}(-\d\d(-\d\d)?)?", iso):
        return False
    with suppress(ValueError):
        return date.fromisoformat(first_day(iso)).year >= 1000
    return False


def first_day(dated: str) -> str:
    first = dated.partition("/")[0]
    return f"{first}-01-01"[:10] if len(first) == 4 else f"{first}-01"[:10]


def last_day(dated: str) -> str:
    last = dated.rpartition("/")[2]
    if last == OPEN:
        return LAST
    if len(last) == 4:
        return f"{last}-12-31"
    if len(last) == 7:
        return f"{last}-{monthrange(int(last[:4]), int(last[5:]))[1]:02d}"
    return last


def last_year(dated: str) -> int:
    """The year to show and to sort by. Of what goes on, this one."""
    return datetime.now(UTC).year if dated.endswith(OPEN) else int(last_day(dated)[:4])


def period(first: str | None, last: str | None) -> str | None:
    """Of two moments in ISO form. None when they make no sense together."""
    first, last = (first or "")[:10], (last or "")[:10]
    if first == last or not (first and last):
        found = first or last
        found = f"{first}/{OPEN}" if first and not last else found
    else:
        found = f"{first}/{last}"
    return found if is_right(found) else None


# ---------- names ----------


def believable(year: str) -> bool:
    return OLDEST <= int(year) <= datetime.now(UTC).year + 1


def days_in(text: str) -> Iterator[Found]:
    for m in DAYS.finditer(text):
        # Eight digits in a row are often a number, so they must be of our time.
        if believable(m[1]) and (m[2] or int(m[1]) >= 1950):
            yield m.start(), m.end(), f"{m[1]}-{m[3]}-{m[4]}"
    for m in DAYS_FIRST.finditer(text):
        # 03-04-2005 is in March for some and in April for others.
        if believable(m[4]) and (int(m[1]) > 12 or m[1] == m[3]):
            yield m.start(), m.end(), f"{m[4]}-{m[3]}-{m[1]}"


def months_in(text: str, known: Iterable[int]) -> Iterator[Found]:
    """Six digits say a month only when something else confirms the year: `tile_200010`."""
    for m in MONTHS.finditer(text):
        yield m.start(), m.end(), f"{m[1]}-{m[3]}"
    for m in MONTHS_FIRST.finditer(text):
        yield m.start(), m.end(), f"{m[2]}-{m[1]}"
    for m in SIX_DIGITS.finditer(text):
        if int(m[1]) in known:
            yield m.start(), m.end(), f"{m[1]}-{m[2]}"


def joined(text: str, found: Iterable[Found]) -> str | None:
    """The one thing that is said, or the period between two that stand together."""
    some = sorted(one for one in found if is_right(one[2]) and believable(one[2][:4]))
    said = list(dict.fromkeys(iso for _, _, iso in some))
    if len(said) == 1:
        return said[0]
    if len(some) == 2 and said[0] < said[1]:
        between = text[some[0][1] : some[1][0]]
        if len(between) <= LONGEST_GAP and not re.search(r"\d", between):
            return f"{said[0]}/{said[1]}"
    return None


def span_in(text: str, known: Iterable[int] = ()) -> str | None:
    """What a name says. The most exact wins; of several years without order, the latest."""
    known = set(known)
    text = NAMES.sub(lambda m: "x" * len(m[0]), text)
    years = [(m.start(), m.end(), m[1]) for m in YEARS.finditer(text) if believable(m[1])]
    if found := (
        joined(text, days_in(text)) or joined(text, months_in(text, known)) or joined(text, years)
    ):
        return found
    said = [iso[:4] for _, _, iso in (*days_in(text), *months_in(text, known), *years)]
    return max(said) if said else None


def when(
    name: str, folders: Iterable[str], stated: Iterable[str], told: str | None = None
) -> tuple[str, str] | None:
    """A date, and where it is from. `told` is what the file says about its content; `stated`
    are the dates of its metadata, which may be those of a publication, so only years count."""
    if told and is_right(told):
        return told, "metadata"
    folders = list(folders)
    years = {int(y) for text in (*stated, *folders) for y in YEARS.findall(text) if believable(y)}
    if found := span_in(name, years):
        return found, "name"
    if known := [y[:4] for text in stated if (y := span_in(text))]:
        return max(known), "metadata"
    ordered = IN_FOLDERS.findall("/".join(folders))
    for folder in reversed(folders):
        if found := span_in(folder, years):
            deeper = ["-".join(filter(None, parts)) for parts in ordered if parts[0] == found]
            return next((d for d in reversed(deeper) if is_right(d)), found), "folder"
    return None


def of_layer(service: dict[str, Any]) -> str | None:
    """The time that a layer of a web service covers."""
    if period_ := service.get("period"):
        return period(*period_[:2])
    if not (time := service.get("time")):
        return None
    ends = [value.split("/")[:2] for value in time["values"] or [time["default"]]]
    # Forecasts reach into the future. "current" and the like are no dates.
    firsts = [one[0][:10] for one in ends if is_right(one[0][:10])]
    lasts = [one[-1][:10] for one in ends if is_right(one[-1][:10])]
    return period(min(firsts), max(lasts)) if firsts and lasts else None


# ---------- NetCDF ----------

SINCE = re.compile(
    r"(second|minute|hour|day|month|year)s?\s+since\s+(\d{1,4})-(\d{1,2})-(\d{1,2})", re.IGNORECASE
)
SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86_400}
OTHER_CALENDARS = {"noleap": 365.0, "365_day": 365.0, "360_day": 360.0, "all_leap": 366.0,
                   "366_day": 366.0, "julian": 365.25}  # fmt: skip


def counted(units: str, calendar: str, values: list[float]) -> str | None:
    """The period of a time axis, such as `days since 1900-01-01`."""
    said = SINCE.match(units.strip())
    if not said or not values:
        return None
    unit, (year, month, day) = said[1].lower(), (int(n) for n in said.groups()[1:])
    ends = []
    for value in (min(values), max(values)):
        if unit in ("month", "year"):
            months = year * 12 + month - 1 + int(value * (12 if unit == "year" else 1))
            ends.append(f"{months // 12:04d}-{months % 12 + 1:02d}")
        elif length := OTHER_CALENDARS.get(calendar.strip().lower()):
            # Of calendars without leap years and the like, only the year is certain.
            days = value * SECONDS[unit] / 86_400
            ends.append(f"{int(year + (month - 1) / 12 + day / 372 + days / length):04d}")
        else:
            try:
                start = date(max(1, year), month, day).toordinal()
                ends.append(
                    date.fromordinal(start + int(value * SECONDS[unit] // 86_400)).isoformat()
                )
            except (ValueError, OverflowError):
                return None
    first, last = ends
    found = first if first == last else f"{first}/{last}"
    return found if is_right(found) and int(first[:4]) >= OLDEST else None
