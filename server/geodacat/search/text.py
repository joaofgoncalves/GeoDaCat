"""Finds datasets by words, with the full-text tables of the catalogue."""

import sqlite3
from typing import Any

import numpy as np
from numpy.typing import NDArray

from geodacat.search.query import Term

Ids = NDArray[np.int64]
SHORTEST_PART = 3  # letters; the table of word parts knows nothing shorter

# How much a hit counts, by where the term is found.
BEGINS_NAME, BEGINS_WORD, IN_NAME, ELSEWHERE, ABOUT = 1.0, 0.9, 0.75, 0.4, 0.2


def quoted(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def find(
    db: sqlite3.Connection, table: str, columns: str, term: str, prefix: bool, first: bool = False
) -> Ids:
    match = f"{{{columns}}} : {'^ ' if first else ''}{quoted(term)}{' *' if prefix else ''}"
    rows = db.execute(f"SELECT rowid FROM {table} WHERE {table} MATCH ?", (match,)).fetchall()
    return np.fromiter((row[0] for row in rows), dtype=np.int64, count=len(rows))


def score(db: sqlite3.Connection, term: Term) -> list[tuple[Ids, float]]:
    """Groups of hits with their points, best first."""
    long = len(term.text) >= SHORTEST_PART
    table = "search_parts" if long else "search_words"

    def hits(columns: str) -> Ids:
        return find(db, table, columns, term.text, prefix=not long)

    if term.column or term.negative:
        return [(hits(term.column or "name place fields about"), IN_NAME)]
    found = [
        (find(db, "search_words", "name", term.text, prefix=True, first=True), BEGINS_NAME),
        (find(db, "search_words", "name", term.text, prefix=True), BEGINS_WORD),
    ]
    if long:
        found.append((hits("name"), IN_NAME))
    return [*found, (hits("place fields"), ELSEWHERE), (hits("about"), ABOUT)]


def match(
    db: sqlite3.Connection, terms: list[Term], ids: Ids
) -> tuple[NDArray[np.bool_], NDArray[Any]]:
    """For each of `ids`, in rising order: do all terms occur, and how well (0 to 1)."""
    matches = np.ones(len(ids), dtype=bool)
    points = np.zeros(len(ids))
    wanted = [t for t in terms if not t.negative]
    for term in terms:
        best = np.zeros(len(ids))
        for hits, weight in score(db, term):
            at = np.searchsorted(ids, hits)
            at = (
                at[(at < len(ids)) & (ids[np.minimum(at, len(ids) - 1)] == hits)]
                if len(ids)
                else at[:0]
            )
            best[at] = np.maximum(best[at], weight)
        if term.negative:
            matches &= best == 0
        else:
            matches &= best > 0
            points += best / len(wanted)
    return matches, points
