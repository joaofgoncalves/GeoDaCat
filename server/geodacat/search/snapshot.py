"""The searchable columns of all datasets, in memory (ADR 10)."""

import sqlite3
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import cached_property
from typing import Any

import numpy as np
from numpy.typing import NDArray

from geodacat.catalog import dates, hints
from geodacat.databases import has_files
from geodacat.organise.edits import ASIDE, DATED

Ints = NDArray[np.int64]
Floats = NDArray[np.float64]
Days = NDArray[np.datetime64]

NEVER = np.datetime64("9999-12-31")  # stands for datasets without a date
FAR = np.datetime64("9999-01-01")  # what ends later goes on
CLOUDS = (  # upper limit in per cent, label
    (1, "up to 1%"), (10, "1 to 10%"), (30, "10 to 30%"), (60, "30 to 60%"), (101, "over 60%"),
)  # fmt: skip
NOTHING = ""  # the label of datasets without a value, for example without a theme
RESOLUTIONS = (  # upper limit in metres, label
    (0.5, "up to 50 cm"), (2, "50 cm to 2 m"), (5, "2 to 5 m"), (15, "5 to 15 m"),
    (50, "15 to 50 m"), (250, "50 to 250 m"), (1500, "250 m to 1.5 km"),
    (float("inf"), "over 1.5 km"),
)  # fmt: skip


@dataclass(frozen=True)
class Coded:
    """A text column: the different values once, and for each dataset the number of its value."""

    labels: list[str]
    codes: Ints

    @classmethod
    def of(cls, values: list[str | None]) -> "Coded":
        numbers: dict[str, int] = {}
        codes = [numbers.setdefault(value or NOTHING, len(numbers)) for value in values]
        return cls(list(numbers), np.asarray(codes, dtype=np.int64))


def shape_name(geometry: str | None) -> str | None:
    """`Multi Polygon Z` is a polygon to people."""
    if geometry is None:
        return None
    name = geometry.removeprefix("Multi ").removesuffix(" Z").removesuffix(" M").strip()
    return {"Line String": "Line", "Curve": "Line", "Surface": "Polygon"}.get(name, name)


@dataclass(frozen=True)
class Tags:
    """Which datasets have which tags, as pairs of positions."""

    names: list[str]
    datasets: Ints
    tags: Ints


@dataclass(frozen=True)
class Period:
    """From when each dataset is. `NEVER` when nobody knows."""

    first: Days
    last: Days
    by_month: NDArray[np.bool_]  # known better than by its year
    exact: NDArray[np.bool_]  # by the day, or it covers all of the time between two dates
    by_day: NDArray[np.bool_]  # these dates are days, not months or years

    @property
    def known(self) -> NDArray[np.bool_]:
        found: NDArray[np.bool_] = self.last < NEVER
        return found


@dataclass
class Snapshot:
    revision: int
    marks: int  # the state of tags, projects and texts
    seconds: float  # how long loading took
    loaded_at: float
    ids: Ints  # in rising order; all other columns follow this order
    uids: list[str]
    assets: Ints  # the file it is in; layers of one file share it
    sources: Ints
    folders: Ints
    sizes: Ints
    aside: NDArray[np.bool_]  # stay out of the results until somebody asks
    years: Ints  # 0 means unknown
    text: dict[str, Coded]
    order: dict[str, list[Any]]  # what to compare when sorting
    tags: Tags
    hints: Tags  # in the same form as tags
    of_data: Period
    of_file: Period  # the day on which its file was changed
    # Footprint parts: their id, the position of their dataset above, and their bounds.
    parts: Ints
    owners: Ints
    west: Floats
    south: Floats
    east: Floats
    north: Floats
    areas: Floats
    cache: dict[Any, Any] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.ids)

    def rank(self, key: str) -> Ints:
        """What to sort numbers by instead of the column itself. Equal values share a rank."""
        name = ("rank", key)
        if name not in self.cache:
            values = self.order[key]
            number = {value: i for i, value in enumerate(sorted(set(values)))}
            self.cache[name] = np.asarray([number[v] for v in values], dtype=np.int64)
        found: Ints = self.cache[name]
        return found

    def with_marks(self, db: sqlite3.Connection, marks: int) -> "Snapshot":
        """The same datasets after a change of tags, projects or texts."""
        ranks = {key: value for key, value in self.cache.items() if key[0] == "rank"}
        return replace(self, marks=marks, tags=load_tags(db, self.ids), cache=ranks)

    @cached_property
    def bounds(self) -> Floats:
        """West, south, east and north of each dataset. Empty ones have west > east."""
        result = np.empty((len(self), 4))
        result[:, :2], result[:, 2:] = np.inf, -np.inf
        np.minimum.at(result[:, 0], self.owners, self.west)
        np.minimum.at(result[:, 1], self.owners, self.south)
        np.maximum.at(result[:, 2], self.owners, self.east)
        np.maximum.at(result[:, 3], self.owners, self.north)
        return result


def current_revision(db: sqlite3.Connection) -> tuple[int, int]:
    number, marks = db.execute("SELECT number, marks FROM revision").fetchone()
    return int(number), int(marks)


def locate(ids: Ints, wanted: Ints) -> tuple[Ints, NDArray[np.bool_]]:
    """Where each wanted id is in the rising `ids`, and which of them are there at all."""
    at = np.searchsorted(ids, wanted)
    known = at < len(ids)
    known[known] = ids[at[known]] == wanted[known]
    return at.astype(np.int64), known


def load_tags(db: sqlite3.Connection, ids: Ints) -> Tags:
    names = db.execute("SELECT id, name FROM tag ORDER BY id").fetchall()
    pairs = db.execute("SELECT dataset_id, tag_id FROM dataset_tag").fetchall()
    table = np.asarray([tuple(pair) for pair in pairs], dtype=np.int64).reshape(-1, 2)
    datasets, known = locate(ids, table[:, 0])
    tags = np.searchsorted(np.asarray([row["id"] for row in names], dtype=np.int64), table[:, 1])
    return Tags([row["name"] for row in names], datasets[known], tags[known].astype(np.int64))


def load_hints(db: sqlite3.Connection, ids: Ints, found: list[int]) -> Tags:
    """What deserves a look. Copies are no property of one file, so they are looked up here."""
    numbers = np.asarray(found, dtype=np.int64)
    names = [*hints.NAMES.values(), "copies"]
    pairs = [np.nonzero(numbers & bit)[0] for bit in hints.NAMES]
    rows = db.execute(
        """SELECT d.id FROM asset a JOIN dataset d ON d.asset_id = a.id AND d.present = 1
           WHERE a.state <> 'missing' AND a.fingerprint IN (
             SELECT fingerprint FROM asset WHERE fingerprint IS NOT NULL AND state <> 'missing'
             GROUP BY fingerprint HAVING count(*) > 1)"""
    ).fetchall()
    at, known = locate(ids, np.asarray([row[0] for row in rows], dtype=np.int64))
    pairs.append(at[known])
    return Tags(
        names,
        np.concatenate(pairs).astype(np.int64),
        np.repeat(np.arange(len(names)), [len(p) for p in pairs]).astype(np.int64),
    )


PIECE = 5000  # rows
# The columns of the question below whose texts repeat: kinds, formats, systems, themes, dates.
TEXTS = frozenset((2, 3, 4, 5, 6, 7, 8, 15, 16, 17, 20, 24, 26))


def periods(dated: list[str | None]) -> Period:
    """Many datasets are from the same day, so each date is worked out once."""
    known = {
        one: (dates.first_day(one), dates.last_day(one), one)
        for one in dict.fromkeys(dated) if one
    }  # fmt: skip
    never = str(NEVER)
    ends = [known[one] if one else (never, never, "") for one in dated]
    return Period(
        np.asarray([first for first, _, _ in ends], dtype="datetime64[D]"),
        np.asarray([last for _, last, _ in ends], dtype="datetime64[D]"),
        np.asarray([len(one) != 4 and one != "" for _, _, one in ends], dtype=bool),
        np.asarray([len(one) > 7 for _, _, one in ends], dtype=bool),
        np.asarray([len(one.partition("/")[0]) == 10 for _, _, one in ends], dtype=bool),
    )


def days_of(moments: list[str]) -> Days:
    """The days of moments in UTC, by the clock of this computer. Its distance to UTC changes at
    most every quarter of an hour, so each of these is worked out once."""
    times = np.asarray([m[:19] for m in moments], dtype="datetime64[s]")
    unknown = np.isnat(times)
    times[unknown] = 0
    quarters, back = np.unique(times.astype(np.int64) // 900, return_inverse=True)
    here = []
    for quarter in quarters.tolist():
        try:
            local = datetime.fromtimestamp(quarter * 900, UTC).astimezone().date()
            here.append(np.datetime64(local))
        except (OSError, OverflowError, ValueError):  # Windows knows no clock before 1970
            here.append(np.datetime64(quarter * 900, "s").astype("datetime64[D]"))
    found: Days = np.asarray(here, dtype="datetime64[D]")[back]
    found[unknown] = NEVER
    return found


def columns_of(rows: sqlite3.Cursor, count: int, repeating: frozenset[int]) -> list[Any]:
    """The columns of an answer. It is read in pieces, and equal texts are kept once, because
    a hundred thousand rows would otherwise need far more memory than what remains of them."""
    columns: list[Any] = [[] for _ in range(count)]
    known: dict[str | None, str | None] = {}
    while piece := rows.fetchmany(PIECE):
        for i, values in enumerate(zip(*piece, strict=True)):
            columns[i].extend(map(known.setdefault, values, values) if i in repeating else values)
    return columns


def load(db: sqlite3.Connection) -> Snapshot:
    started = time.perf_counter()
    revision, marks = current_revision(db)
    rows = db.execute(
        f"""SELECT d.id, d.uid, d.kind, d.format, coalesce(o.crs, d.crs_code),
                  coalesce(o.crs_name, d.crs_name), coalesce(e.theme, d.theme), d.geometry_type,
                  coalesce(o.position, d.position), coalesce(e.year, d.year),
                  d.pixel_size, d.sort_name, a.source_id,
                  a.folder_id, a.size,
                  d.mission, d.level, d.tile, d.cloud, d.hints,
                  -- A date that the user corrected is right, so the moment must be wrong.
                  CASE WHEN e.year IS NULL THEN d.acquired END,
                  a.id, a.modified_at, a.path,
                  CASE WHEN s.online = 0 THEN 'offline' ELSE a.state END,
                  {ASIDE}, {DATED}
           FROM dataset d JOIN asset a ON a.id = d.asset_id JOIN source s ON s.id = a.source_id
           LEFT JOIN edit e ON e.dataset_id = d.id
           LEFT JOIN own_place o ON o.dataset_id = d.id WHERE d.present = 1 ORDER BY d.id"""
    )
    columns = columns_of(rows, 27, TEXTS)
    ids, uids, kinds, formats, crs, crs_names, themes, geometries = columns[:8]
    positions, years, pixels, names, sources, folders, sizes = columns[8:15]
    missions, levels, tiles, clouds, marks_, acquired, assets = columns[15:22]
    modified, paths, states, aside, dated = columns[22:]
    id_array = np.asarray(ids, dtype=np.int64)

    limits = [limit for limit, _ in RESOLUTIONS]
    labels = [label for _, label in RESOLUTIONS]
    resolution = [labels[int(np.searchsorted(limits, p))] if p else None for p in pixels]
    cloud_limits = [limit for limit, _ in CLOUDS]
    cloudy = [
        None if c is None else CLOUDS[int(np.searchsorted(cloud_limits, c))][1] for c in clouds
    ]
    # Of services and databases we know only when they were asked, not when they changed.
    roots = db.execute("SELECT id, path FROM source").fetchall()
    of_files = {source_id for source_id, path in roots if has_files(path)}
    changed = days_of(
        [m if source in of_files else "" for m, source in zip(modified, sources, strict=True)]
    )
    certain = np.ones(len(changed), dtype=bool)
    crs_labels = [code or name for code, name in zip(crs, crs_names, strict=True)]

    parts = db.execute(
        "SELECT id, dataset_id, west, south, east, north, area FROM footprint_part ORDER BY id"
    )
    table = np.column_stack(
        [np.asarray(c, dtype=np.float64) for c in columns_of(parts, 7, frozenset())]
    )
    # Layers that are gone keep their footprint, but do not take part in searches.
    owners, known = locate(id_array, table[:, 1].astype(np.int64))
    table, owners = table[known], owners[known]

    return Snapshot(
        revision=revision,
        marks=marks,
        seconds=time.perf_counter() - started,
        loaded_at=time.monotonic(),
        ids=id_array,
        uids=uids,
        assets=np.asarray(assets, dtype=np.int64),
        sources=np.asarray(sources, dtype=np.int64),
        folders=np.asarray(folders, dtype=np.int64),
        sizes=np.asarray(sizes, dtype=np.int64),
        aside=np.asarray(aside, dtype=bool),
        years=np.asarray([y or 0 for y in years], dtype=np.int64),
        text={
            "kind": Coded.of(kinds),
            "format": Coded.of(formats),
            "crs": Coded.of(crs_labels),
            "theme": Coded.of(themes),
            "geometry": Coded.of([shape_name(g) for g in geometries]),
            "resolution": Coded.of(resolution),
            "position": Coded.of(positions),
            "state": Coded.of(states),
            "mission": Coded.of(missions),
            "level": Coded.of(levels),
            "tile": Coded.of(tiles),
            "cloud": Coded.of(cloudy),
        },
        order={
            "name": names,
            "kind": kinds,
            "format": formats,
            "crs": [c or NOTHING for c in crs_labels],
            "size": sizes,
            "modified": modified,
            "folder": [p.casefold() for p in paths],
            "year": [y or 0 for y in years],
            # Where only the year is known, before the days of that year.
            "acquired": [a or d or "" for a, d in zip(acquired, dated, strict=True)],
            "cloud": [-1.0 if c is None else c for c in clouds],
        },
        tags=load_tags(db, id_array),
        hints=load_hints(db, id_array, marks_),
        of_data=periods(dated),
        of_file=Period(changed, changed, certain, certain, certain),
        parts=table[:, 0].astype(np.int64),
        owners=owners,
        west=table[:, 2],
        south=table[:, 3],
        east=table[:, 4],
        north=table[:, 5],
        areas=table[:, 6],
    )
