"""Answers searches: which datasets match, how well, how many per filter, and where they are."""

import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from threading import Lock
from typing import Any, Literal

import numpy as np
import shapely
from numpy.typing import NDArray
from shapely.geometry.base import BaseGeometry

from geodacat.catalog.database import Catalogue
from geodacat.catalog.footprints import polygons
from geodacat.geometry import around
from geodacat.organise import projects
from geodacat.search import text
from geodacat.search.areas import BadArea, shape_of
from geodacat.search.query import DatasetArea, Query, Sort, terms
from geodacat.search.snapshot import (
    CLOUDS,
    FAR,
    NOTHING,
    RESOLUTIONS,
    Coded,
    Period,
    Snapshot,
    current_revision,
    load,
)

Mask = NDArray[np.bool_]
Ints = NDArray[np.int64]
Floats = NDArray[np.float64]

FACETS = (
    "kind", "tag", "theme", "mission", "level", "cloud", "tile", "format", "crs", "geometry",
    "resolution", "position", "state", "hint",
)  # fmt: skip
MANY = ("tag", "hint")  # of which a dataset can have several
RANGES = ("date",)
OLDEST_COPY = 3.0  # seconds that a copy may be behind while a scan is running
MOST_EXACT = 3000  # footprints for which the overlap is measured instead of estimated
CACHED = 64  # searches remembered per copy
SMALL = 9.0  # pixels; smaller footprints are counted instead of drawn
CELL = 72.0  # pixels


@dataclass(frozen=True)
class Found:
    """Datasets that match the text, place and area, before any filter is applied."""

    mask: Mask
    words: Floats | None  # how well the text fits, 0 to 1
    fit: Floats | None  # how well the footprint fits the area, 0 to 1


@dataclass(frozen=True)
class Result:
    snapshot: Snapshot
    matches: Mask
    found: Found
    hidden: int  # those that are hardly map data


class Engine:
    def __init__(self, catalogue: Catalogue, is_busy: Callable[[], bool] = lambda: False) -> None:
        self.catalogue = catalogue
        self.is_busy = is_busy
        self.loading = Lock()
        self.current: Snapshot | None = None

    def snapshot(self, db: sqlite3.Connection) -> Snapshot:
        with self.loading:
            known = self.current
            if known is not None:
                revision, marks = current_revision(db)
                age = time.monotonic() - known.loaded_at
                if known.revision == revision or (
                    self.is_busy() and age < min(OLDEST_COPY, 5 * known.seconds)
                ):
                    # What users change themselves has to show at once, also during a scan.
                    if known.marks != marks:
                        self.current = known = known.with_marks(db, marks)
                    return known
            self.current = fresh = load(db)
            return fresh

    def search(self, db: sqlite3.Connection, query: Query) -> Result:
        snapshot = self.snapshot(db)
        found = remember(
            snapshot,
            (
                "found",
                query.text,
                query.source,
                query.folder,
                query.project,
                query.area,
                query.relation,
            ),
            lambda: find(db, snapshot, query),
        )
        chosen = found.mask & all_choices(snapshot, query)
        aside = set_aside(snapshot, query)
        return Result(snapshot, chosen & ~aside, found, int((chosen & aside).sum()))


def remember[T](snapshot: Snapshot, key: Any, make: Callable[[], T]) -> T:
    """Paging, counts and map ask for the same search several times."""
    if key not in snapshot.cache:
        searches = [k for k in snapshot.cache if k[0] == "found"]
        if len(searches) >= CACHED:
            snapshot.cache.pop(searches[0], None)
        snapshot.cache[key] = make()
    result: T = snapshot.cache[key]
    return result


# ---------- text, place and area ----------


def find(db: sqlite3.Connection, snapshot: Snapshot, query: Query) -> Found:
    mask = np.ones(len(snapshot), dtype=bool)
    if query.source is not None:
        mask &= snapshot.sources == query.source
    if query.folder is not None:
        mask &= np.isin(snapshot.folders, folders_below(db, query.folder))
    if query.project is not None:
        members = np.asarray(projects.members(db, query.project), dtype=np.int64)
        mask &= np.isin(snapshot.ids, members)
    words = fit = None
    if wanted := terms(query.text):
        matches, points = text.match(db, wanted, snapshot.ids)
        mask &= matches
        words = points if any(not term.negative for term in wanted) else None
    if query.area is not None:
        area, itself = area_shape(db, snapshot, query)
        matches, fit = overlap(db, snapshot, area, query.relation, mask)
        mask &= matches
        if itself is not None:
            mask[itself] = False
    return Found(mask, words, fit)


def folders_below(db: sqlite3.Connection, folder: int) -> list[int]:
    rows = db.execute(
        """WITH RECURSIVE below (id) AS (
             SELECT ? UNION ALL SELECT f.id FROM folder f JOIN below b ON f.parent_id = b.id)
           SELECT id FROM below""",
        (folder,),
    )
    return [row[0] for row in rows]


def area_shape(
    db: sqlite3.Connection, snapshot: Snapshot, query: Query
) -> tuple[BaseGeometry, int | None]:
    """The area, and the position of the dataset it comes from."""
    assert query.area is not None
    if not isinstance(query.area, DatasetArea):
        return shape_of(query.area), None
    uid = str(query.area.uid)
    if uid not in snapshot.uids:
        raise BadArea("The dataset to compare with is no longer in the catalogue.")
    at = snapshot.uids.index(uid)
    shapes = load_shapes(db, snapshot.parts[snapshot.owners == at])
    if len(shapes) == 0:
        raise BadArea("The dataset to compare with has no place on the map.")
    return shapely.union_all(shapes), at


def load_shapes(db: sqlite3.Connection, parts: NDArray[np.int64]) -> NDArray[Any]:
    """The exact shapes of footprint parts, in the order of `parts`, which must rise. The copy in
    memory may be a moment older than the database while a scan runs. Parts that are gone since
    are empty, so they touch nothing and are not drawn."""
    rows = db.execute(
        """SELECT p.shape FROM json_each(?) j LEFT JOIN footprint_part p ON p.id = j.value
           ORDER BY j.value""",
        (json.dumps(parts.tolist()),),
    ).fetchall()
    shapes = np.asarray(shapely.from_wkb([row[0] for row in rows]), dtype=object)
    shapes[shapely.is_missing(shapes)] = shapely.Polygon()
    return shapes


def overlap(
    db: sqlite3.Connection, snapshot: Snapshot, area: BaseGeometry, relation: str, among: Mask
) -> tuple[Mask, Floats]:
    """Which datasets stand in this relation to the area, and how well they fit it (0 to 1)."""
    s = snapshot
    pieces = polygons(area)
    touching = np.zeros(len(s.parts), dtype=bool)
    inside = np.zeros(len(s.parts), dtype=bool)
    for piece in pieces:
        west, south, east, north = piece.bounds
        near = (s.east >= west) & (s.west <= east) & (s.north >= south) & (s.south <= north)
        touching |= near
        if abs(piece.area - (east - west) * (north - south)) < 1e-12 * max(1.0, piece.area):
            # A rectangle needs no exact test for parts whose bounds it contains.
            inside |= (
                near & (s.west >= west) & (s.east <= east) & (s.south >= south) & (s.north <= north)
            )
    touching &= among[s.owners]
    inside &= touching
    shared = np.where(inside, s.areas, 0.0)
    within = inside.copy()

    (open_parts,) = np.nonzero(touching & ~inside)
    if len(open_parts):
        shapes = load_shapes(db, s.parts[open_parts])
        shapely.prepare(area)
        hits = shapely.intersects(area, shapes)
        within[open_parts] = shapely.covers(area, shapes)
        touching[open_parts] = hits
        if hits.sum() <= MOST_EXACT:
            shared[open_parts[hits]] = shapely.area(shapely.intersection(shapes[hits], area))
        else:
            shared[open_parts] = np.where(hits, estimate(s, open_parts, area), 0.0)

    count = len(s)
    size = np.bincount(s.owners, weights=s.areas, minlength=count)
    common = np.bincount(s.owners, weights=shared, minlength=count)
    fit = np.clip(common / np.maximum(size + area.area - common, 1e-12), 0, 1)
    any_part = np.bincount(s.owners, weights=touching, minlength=count) > 0
    if relation == "intersects":
        return any_part, fit
    if relation == "within":
        outside = np.bincount(s.owners, weights=~within, minlength=count) > 0
        return any_part & ~outside, fit
    return any_part & covers(db, s, area, any_part), fit


def estimate(s: Snapshot, parts: NDArray[np.int64], area: BaseGeometry) -> Floats:
    """The shared area, as if both were rectangles. Good enough for the order of thousands."""
    west, south, east, north = area.bounds
    wide = np.minimum(s.east[parts], east) - np.maximum(s.west[parts], west)
    high = np.minimum(s.north[parts], north) - np.maximum(s.south[parts], south)
    found: Floats = np.minimum(np.maximum(wide, 0) * np.maximum(high, 0), s.areas[parts])
    return found


def covers(db: sqlite3.Connection, s: Snapshot, area: BaseGeometry, among: Mask) -> Mask:
    """Datasets whose whole footprint contains the area."""
    west, south, east, north = area.bounds
    box = s.bounds
    possible = among & (box[:, 0] <= west) & (box[:, 1] <= south)
    possible &= (box[:, 2] >= east) & (box[:, 3] >= north)
    result = np.zeros(len(s), dtype=bool)
    (parts,) = np.nonzero(possible[s.owners])
    if len(parts) == 0:
        return result
    shapes, owners = load_shapes(db, s.parts[parts]), s.owners[parts]
    alone = np.bincount(owners, minlength=len(s))[owners] == 1
    result[owners[alone]] = shapely.covers(shapes[alone], area)
    for owner in np.unique(owners[~alone]):
        result[owner] = shapely.covers(shapely.union_all(shapes[owners == owner]), area)
    return result


# ---------- filters and their counts ----------


def is_value(column: Coded, value: str) -> Mask:
    if value not in column.labels:
        return np.zeros(len(column.codes), dtype=bool)
    found: Mask = column.codes == column.labels.index(value)
    return found


def period_of(s: Snapshot, query: Query) -> Period:
    return s.of_file if query.choices.date_of == "file" else s.of_data


def in_time(s: Snapshot, query: Query) -> tuple[Mask, Mask] | None:
    """The datasets from the time that was asked for, and those that are perhaps from it, because
    only their month or year is known. None when no time was asked for."""
    asked = query.choices
    starts = [asked.day_from, asked.year_from and date(max(1, asked.year_from), 1, 1)]
    ends = [asked.day_to, asked.year_to and date(max(1, asked.year_to), 12, 31)]
    if not any((*starts, *ends)):
        return None
    start = np.datetime64(max((d for d in starts if d), default=date.min))
    end = np.datetime64(min((d for d in ends if d), default=date.max))
    when = period_of(s, query)
    touching: Mask = when.known & (when.last >= start) & (when.first <= end)
    if asked.day_from is None and asked.day_to is None:
        return touching, np.zeros(len(s), dtype=bool)
    sure = when.exact | ((when.first >= start) & (when.last <= end))
    return touching & sure, touching & ~sure


def covered(first: NDArray[np.int64], last: NDArray[np.int64]) -> tuple[NDArray[np.int64], Ints]:
    """How many of the periods each number from the first to the last lies in."""
    if len(first) == 0:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    low = int(first.min())
    begin = np.bincount(first - low, minlength=int(last.max()) - low + 2)
    begin[1:] -= np.bincount(last - low, minlength=len(begin) - 1)[: len(begin) - 1]
    numbers = np.cumsum(begin)[:-1]
    (some,) = np.nonzero(numbers)
    return some + low, numbers[some]


def choice(snapshot: Snapshot, query: Query, facet: str) -> Mask | None:
    """The datasets that one filter lets through. None when it is not used."""
    if facet == "date":
        found = in_time(snapshot, query)
        if found is None:
            return None
        certain, rough = found
        return certain | rough if query.choices.day_touches else certain
    wanted: frozenset[str] = getattr(query.choices, facet)
    if not wanted:
        return None
    if facet in MANY:
        tags = snapshot.tags if facet == "tag" else snapshot.hints
        chosen = np.asarray([name in wanted for name in tags.names], dtype=bool)
        mask = untagged(snapshot) if NOTHING in wanted else np.zeros(len(snapshot), dtype=bool)
        if len(chosen):
            mask[tags.datasets[chosen[tags.tags]]] = True
        return mask
    column = snapshot.text[facet]
    allowed = np.asarray([label in wanted for label in column.labels], dtype=bool)
    return allowed[column.codes] if len(column.labels) else np.zeros(0, dtype=bool)


def untagged(snapshot: Snapshot) -> Mask:
    mask = np.ones(len(snapshot), dtype=bool)
    mask[snapshot.tags.datasets] = False
    return mask


def all_choices(snapshot: Snapshot, query: Query, but: str | None = None) -> Mask:
    mask = np.ones(len(snapshot), dtype=bool)
    for facet in (*FACETS, *RANGES):
        if facet != but and (allowed := choice(snapshot, query, facet)) is not None:
            mask &= allowed
    return mask


def set_aside(snapshot: Snapshot, query: Query, asked: Sequence[str] = ()) -> Mask:
    """What stays hidden: plots, photos and models without a place, until somebody asks for them."""
    if query.pictures:
        return np.zeros(len(snapshot), dtype=bool)
    shown = snapshot.aside.copy()
    for position in {*asked, *query.choices.position} & {"picture", "missing"}:
        shown &= ~is_value(snapshot.text["position"], position)
    return shown


def count_facets(result: Result, query: Query) -> dict[str, list[tuple[str, int]]]:
    """For each filter, what it could be set to and how many datasets that would show.

    The filter's own setting is left out, so that its other values stay available.
    """
    s = result.snapshot
    base = result.found.mask.copy()
    shown = base & ~set_aside(s, query)
    # The number of hidden ones must stay visible, or nobody would look for them.
    with_hidden = base & ~set_aside(s, query, ("picture", "missing"))
    counts: dict[str, list[tuple[str, int]]] = {}
    for facet in FACETS:
        mask = (with_hidden if facet == "position" else shown) & all_choices(s, query, but=facet)
        if facet in MANY:
            marks = s.tags if facet == "tag" else s.hints
            labels = marks.names
            numbers = np.bincount(marks.tags[mask[marks.datasets]], minlength=len(labels))
        else:
            labels = s.text[facet].labels
            numbers = np.bincount(s.text[facet].codes[mask], minlength=len(labels))
        found = [(label, int(n)) for label, n in zip(labels, numbers, strict=True) if n]
        if facet == "tag" and found and (without := int((mask & untagged(s)).sum())):
            found.append((NOTHING, without))
        found.sort(key=order_of(facet))
        counts[facet] = found
    when, dated = period_of(s, query), shown & all_choices(s, query, but="date")
    counts["year"] = count_times(when, dated & when.known, "Y")
    counts["month"] = count_times(when, dated & when.by_month, "M")
    if found_then := in_time(s, query):
        counts["rough"] = [("", n)] if (n := int((dated & found_then[1]).sum())) else []
    return counts


def count_times(when: Period, mask: Mask, unit: Literal["Y", "M", "D"]) -> list[tuple[str, int]]:
    """Datasets for each year, month or day. Those of a period count in all of it. What goes on
    counts until today, and what lies in the future where it lies."""
    first = when.first[mask]
    last = np.where(
        when.last[mask] > FAR, np.maximum(first, np.datetime64("today")), when.last[mask]
    )
    kind = f"datetime64[{unit}]"
    values, numbers = covered(
        first.astype(kind).astype(np.int64), last.astype(kind).astype(np.int64)
    )
    return [(str(v), int(n)) for v, n in zip(values.astype(kind), numbers, strict=True)]


def days_with_data(result: Result, query: Query, month: str) -> list[str]:
    """The days of a month that data are from. "2001 to 2010" would mark them all and say
    nothing, so only what is known by the day counts."""
    when = period_of(result.snapshot, query)
    begin = np.datetime64(month).astype("datetime64[D]")
    end = (np.datetime64(month) + np.timedelta64(1, "M")).astype("datetime64[D]")
    end -= np.timedelta64(1, "D")
    mask = result.matches & when.by_day & (when.last >= begin) & (when.first <= end)
    clipped = replace(
        when, first=np.maximum(when.first, begin), last=np.minimum(when.last, end)
    )  # fmt: skip
    return [day for day, _ in count_times(clipped, mask, "D")]


def order_of(facet: str) -> Callable[[tuple[str, int]], Any]:
    if facet in ("resolution", "cloud"):
        labels = [label for _, label in (RESOLUTIONS if facet == "resolution" else CLOUDS)]
        return lambda entry: labels.index(entry[0]) if entry[0] else len(labels)
    return lambda entry: (entry[0] == "", -entry[1], entry[0])


# ---------- overview ----------

OVERVIEW = ("kind", "format", "theme", "mission", "crs", "resolution")


@dataclass(frozen=True)
class Group:
    value: str
    count: int
    size: int  # bytes on disk


@dataclass(frozen=True)
class Overview:
    files: int
    size: int
    groups: dict[str, list[Group]]
    sources: list[Group]  # by number
    hints: list[Group]
    spare: int  # bytes of copies, beyond the first of each


def overview(db: sqlite3.Connection, result: Result) -> Overview:
    """How the results are made up, and how much room they take. Layers of one file share its
    size, so it counts once for each group they are in."""
    s = result.snapshot
    (at,) = np.nonzero(result.matches)
    assets, sizes = s.assets[at], s.sizes[at]
    _, first = np.unique(assets, return_index=True)

    def grouped(codes: Ints, labels: list[str]) -> list[Group]:
        counts = np.bincount(codes, minlength=len(labels))
        pairs, once = np.unique(np.column_stack([codes, assets]), axis=0, return_index=True)
        sums = np.bincount(pairs[:, 0], weights=sizes[once], minlength=len(labels))
        found = [
            Group(label, int(n), int(size))
            for label, n, size in zip(labels, counts, sums, strict=True)
            if n
        ]
        return sorted(found, key=lambda g: (g.value == NOTHING, -g.count, g.value))

    numbers, codes = np.unique(s.sources[at], return_inverse=True)
    matching = result.matches[s.hints.datasets]
    position = np.zeros(len(s), dtype=np.int64)
    position[at] = np.arange(len(at))
    hints = []
    for i, name in enumerate(s.hints.names):
        which = position[s.hints.datasets[matching & (s.hints.tags == i)]]
        if len(which):
            _, once = np.unique(assets[which], return_index=True)
            hints.append(Group(name, len(which), int(sizes[which][once].sum())))
    return Overview(
        files=len(first),
        size=int(sizes[first].sum()),
        groups={f: grouped(s.text[f].codes[at], s.text[f].labels) for f in OVERVIEW},
        sources=grouped(codes.astype(np.int64), [str(n) for n in numbers]),
        hints=hints,
        spare=spare_bytes(db, np.unique(assets)),
    )


def spare_bytes(db: sqlite3.Connection, assets: Ints) -> int:
    """What would be free if of every file only one copy was left."""
    row = db.execute(
        """SELECT sum(spare) FROM (
             SELECT (count(*) - 1) * max(a.size) AS spare FROM json_each(?) j
             JOIN asset a ON a.id = j.value
             WHERE a.fingerprint IS NOT NULL AND a.state <> 'missing'
             GROUP BY a.fingerprint HAVING count(*) > 1)""",
        (json.dumps(assets.tolist()),),
    ).fetchone()
    return int(row[0] or 0)


# ---------- order ----------


def in_order(result: Result, sort: Sort, descending: bool) -> NDArray[np.int64]:
    """Positions of the matching datasets, first one first."""
    s = result.snapshot
    (matching,) = np.nonzero(result.matches)
    by_name = s.rank("name")[matching]
    if sort == "best":
        points = np.zeros(len(matching))
        if result.found.words is not None:
            points += result.found.words[matching]
        if result.found.fit is not None:
            # The root separates small overlaps, which are the usual case, from each other.
            points += np.sqrt(result.found.fit[matching])
        return matching[np.lexsort((by_name, -np.round(points, 4)))]
    if sort == "name":
        return matching[np.argsort(-by_name if descending else by_name)]
    main = s.rank(sort)[matching]
    # Datasets without a year or a coordinate system come last in both directions.
    unknown = np.zeros(len(matching), dtype=bool)
    if sort == "year":
        unknown = s.years[matching] == 0
    elif sort == "acquired":
        unknown = ~s.of_data.known[matching]
    elif sort == "cloud":
        unknown = is_value(s.text["cloud"], NOTHING)[matching]
    elif sort == "crs":
        unknown = is_value(s.text["crs"], NOTHING)[matching]
    return matching[np.lexsort((by_name, -main if descending else main, unknown))]


# ---------- map ----------


def bounds_of(result: Result) -> list[float] | None:
    box = result.snapshot.bounds[result.matches]
    box = box[box[:, 0] <= box[:, 2]]
    if len(box) == 0:
        return None
    if box[:, 2].max() - box[:, 0].min() > 180:  # perhaps on both sides of the antimeridian
        s = result.snapshot
        chosen = result.matches[s.owners]
        return list(around(np.column_stack([s.west, s.south, s.east, s.north])[chosen]))
    return [
        *(float(v) for v in box[:, :2].min(axis=0)),
        *(float(v) for v in box[:, 2:].max(axis=0)),
    ]


def draw_map(
    db: sqlite3.Connection,
    result: Result,
    view: tuple[float, float, float, float],
    width: int,
    limit: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Footprints worth drawing at this scale, counts per cell for the others, and the total."""
    s = result.snapshot
    west, south, east, north = view
    pixel = max((east - west) / max(width, 1), 1e-9)
    box = s.bounds
    visible = result.matches & (box[:, 0] <= east) & (box[:, 2] >= west)
    visible &= (box[:, 1] <= north) & (box[:, 3] >= south)
    (at,) = np.nonzero(visible)
    if len(at) == 0:
        return [], [], 0
    extent = np.maximum(box[at, 2] - box[at, 0], box[at, 3] - box[at, 1]) / pixel
    largest = np.argsort(-extent, kind="stable")
    drawn = largest[:limit][extent[largest[:limit]] >= SMALL]
    counted = np.setdiff1d(np.arange(len(at)), drawn, assume_unique=True)
    shapes = features(db, s, at[drawn], pixel)
    return shapes, cells(s, at[counted], west, north, pixel), len(at)


def features(
    db: sqlite3.Connection, s: Snapshot, datasets: NDArray[np.int64], pixel: float
) -> list[dict[str, Any]]:
    if len(datasets) == 0:
        return []
    wanted = np.zeros(len(s), dtype=bool)
    wanted[datasets] = True
    (parts,) = np.nonzero(wanted[s.owners])
    shapes = load_shapes(db, s.parts[parts])
    # What differs by less than half a pixel is not worth sending.
    shapes = shapely.set_precision(
        shapely.simplify(shapes, pixel / 2), grid_size=min(pixel / 8, 0.001), mode="pointwise"
    )
    grouped: dict[int, list[Any]] = {}
    for owner, shape in zip(s.owners[parts].tolist(), shapes, strict=True):
        grouped.setdefault(owner, []).append(shape)
    whole = [shapely.multipolygons(grouped[at]) for at in datasets.tolist()]
    kind = s.text["kind"]
    return [
        {
            "type": "Feature",
            "geometry": json.loads(text),
            "properties": {"uid": s.uids[at], "kind": kind.labels[kind.codes[at]]},
        }
        for at, shape, text in zip(datasets.tolist(), whole, shapely.to_geojson(whole), strict=True)
        if not shape.is_empty
    ]


def cells(
    s: Snapshot, datasets: NDArray[np.int64], west: float, north: float, pixel: float
) -> list[dict[str, Any]]:
    """Groups small footprints that would be dots on top of each other."""
    if len(datasets) == 0:
        return []
    box = s.bounds[datasets]
    x, y = (box[:, 0] + box[:, 2]) / 2, (box[:, 1] + box[:, 3]) / 2
    size = CELL * pixel
    # Cells lie on a fixed grid, so that they do not jump when the map moves a little.
    key = np.column_stack([np.floor(x / size), np.floor(y / size)]).astype(np.int64)
    _, first, group = np.unique(key, axis=0, return_index=True, return_inverse=True)
    group = group.reshape(-1)
    number = np.bincount(group)
    lon, lat = np.bincount(group, weights=x) / number, np.bincount(group, weights=y) / number
    edges = np.empty((len(number), 4))
    edges[:, :2], edges[:, 2:] = np.inf, -np.inf
    np.minimum.at(edges[:, 0], group, box[:, 0])
    np.minimum.at(edges[:, 1], group, box[:, 1])
    np.maximum.at(edges[:, 2], group, box[:, 2])
    np.maximum.at(edges[:, 3], group, box[:, 3])
    return [
        {
            "lon": round(float(lon[i]), 6),
            "lat": round(float(lat[i]), 6),
            "count": int(number[i]),
            "bounds": [float(v) for v in edges[i]],
            "uid": s.uids[datasets[first[i]]] if number[i] == 1 else None,
        }
        for i in range(len(number))
    ]
