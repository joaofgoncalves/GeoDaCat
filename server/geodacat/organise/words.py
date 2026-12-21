"""Words that users connect with a theme. They win over all words that GeoDaCat knows."""

import json
import sqlite3
from collections import Counter
from typing import Any

from geodacat.catalog import indexing
from geodacat.catalog.themes import FILLERS, split_words
from geodacat.errors import Refused

LOOKED_AT = 500  # names
SUGGESTED = 8
SHORTEST = 2


def key_of(text: str) -> str:
    """As it is looked for: "Estações meteo" is `estacoesmeteo`."""
    return "".join(word for word in split_words(text) if word not in FILLERS)


def teach(db: sqlite3.Connection, words: list[str], theme: str) -> int:
    """From now on these words stand for this theme, or for nothing when it is empty."""
    done = 0
    for shown in dict.fromkeys(" ".join(word.split()) for word in words):
        word = key_of(shown)
        if len(word) < SHORTEST or word.isdigit():
            raise Refused(f"“{shown}” is too short to recognise anything by it.")
        db.execute(
            """INSERT INTO theme_word (word, shown, theme) VALUES (?, ?, ?)
               ON CONFLICT (word) DO UPDATE SET shown = excluded.shown, theme = excluded.theme
               WHERE theme <> excluded.theme""",
            (word, shown, theme),
        )
        changed: int = db.execute("SELECT changes()").fetchone()[0]
        if changed:
            done += 1
            indexing.renew_word(db, word)
    return done


def forget(db: sqlite3.Connection, word: str) -> int:
    gone = db.execute("DELETE FROM theme_word WHERE word = ? RETURNING word", (word,)).fetchall()
    if gone:
        indexing.renew_word(db, word)
    return len(gone)


def listed(db: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = db.execute("SELECT word, shown, theme FROM theme_word ORDER BY theme, word")
    return [dict(row) for row in rows]


def suggested(db: sqlite3.Connection, datasets: list[int]) -> list[dict[str, Any]]:
    """Words in the names of these datasets, and how many datasets of all have them."""
    names = db.execute(
        "SELECT name FROM dataset WHERE id IN (SELECT value FROM json_each(?))",
        (json.dumps(datasets[:LOOKED_AT]),),
    ).fetchall()
    counts: Counter[str] = Counter()
    for (name,) in names:
        words = [w for w in split_words(name) if w not in FILLERS and not w.isdigit()]
        counts.update({word: 1 for word in words if len(word) > SHORTEST})  # once for each name
    return [
        {
            "word": word,
            "among": count,
            "everywhere": db.execute(
                "SELECT count(*) FROM search_words WHERE search_words MATCH ?",
                (f'name : "{word}"',),
            ).fetchone()[0],
        }
        for word, count in counts.most_common(SUGGESTED)
    ]
