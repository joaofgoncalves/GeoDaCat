"""Builds the text that searches look into, and the conclusions drawn from it."""

import json
import re
import sqlite3
from dataclasses import replace
from typing import Any

from geodacat.catalog import dates, hints
from geodacat.catalog.themes import plain, recognise, split_words
from geodacat.formats import BY_NAME
from geodacat.scenes import Scene, date_in, from_name

# Raise this number when the rules for themes, years or texts change. Every dataset is then
# indexed again at the next start, without opening a single file.
VERSION = 4
KEY = "index_version"
MAX_ABOUT = 8000
AT_ONCE = 50
COLUMNS = "(rowid, name, place, fields, about)"


def prepare(db: sqlite3.Connection) -> None:
    row = db.execute("SELECT value FROM setting WHERE key = ?", (KEY,)).fetchone()
    if row is None or json.loads(row[0]) != VERSION:
        db.execute("UPDATE dataset SET indexed = 0")
        db.execute("INSERT OR REPLACE INTO setting VALUES (?, ?)", (KEY, json.dumps(VERSION)))


def forget(db: sqlite3.Connection, source_id: int) -> None:
    """The name of a source is part of the text, so a new name needs a new text."""
    db.execute(
        """UPDATE dataset SET indexed = 0
           WHERE asset_id IN (SELECT id FROM asset WHERE source_id = ?)""",
        (source_id,),
    )


def renew(db: sqlite3.Connection, dataset_ids: list[int]) -> None:
    """After a change by the user. A few are done at once, so that the next search is right;
    many are left to the crawler."""
    if len(dataset_ids) <= AT_ONCE:
        for dataset_id in dataset_ids:
            index(db, dataset_id)
    else:
        db.execute(
            "UPDATE dataset SET indexed = 0 WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(dataset_ids),),
        )


def renew_word(db: sqlite3.Connection, word: str) -> None:
    """After a user said what a word means. The crawler looks at the datasets with it again."""
    parts = split_words(word)
    if parts != [word]:  # several words written together: nobody knows how they were apart
        db.execute("UPDATE dataset SET indexed = 0")
        return
    db.execute(
        """UPDATE dataset SET indexed = 0 WHERE id IN
           (SELECT rowid FROM search_words WHERE search_words MATCH ?)""",
        (f'{{name place about}} : "{word}"',),
    )


def index_waiting(db: sqlite3.Connection, limit: int = 200) -> int:
    """Indexes some datasets and returns how many. 0 means that all are done."""
    rows = db.execute("SELECT id FROM dataset WHERE indexed = 0 LIMIT ?", (limit,)).fetchall()
    own = own_words(db) if rows else {}
    for (dataset_id,) in rows:
        index(db, dataset_id, own)
    return len(rows)


def own_words(db: sqlite3.Connection) -> dict[str, str]:
    """What users said about words. An empty theme: this word says nothing."""
    return dict(db.execute("SELECT word, theme FROM theme_word").fetchall())


def index(db: sqlite3.Connection, dataset_id: int, own: dict[str, str] | None = None) -> None:
    row = db.execute(
        """SELECT d.name, d.kind, d.format, d.crs_code, d.crs_name, d.geometry_type, d.facts,
                  d.placement, d.width, d.height, a.size,
                  d.asset_id, a.path, a.name AS file, s.name AS source,
                  e.title, e.description, e.theme AS own_theme, e.credit
           FROM dataset d JOIN asset a ON a.id = d.asset_id JOIN source s ON s.id = a.source_id
           LEFT JOIN edit e ON e.dataset_id = d.id WHERE d.id = ?""",
        (dataset_id,),
    ).fetchone()
    facts = json.loads(row["facts"])
    documents = [
        json.loads(content)
        for (content,) in db.execute(
            "SELECT content FROM document WHERE asset_id = ?", (row["asset_id"],)
        )
    ]

    def stated(*names: str) -> list[str]:
        return [value for d in documents for name in names for value in d.get(name, [])]

    folders = row["path"].split("/")[:-1]
    # A layer says more than its file, but "layer1" in "rivers.gpkg" is about rivers.
    full_name = (
        row["name"] if row["file"].startswith(row["name"]) else f"{row['file']} {row['name']}"
    )
    scene, when_from = scene_of(full_name, folders, facts.get("scene"))
    bands = [b.get("description") for b in facts.get("bands", []) if b.get("description")]
    recognised = recognise(
        full_name,
        folders,
        keywords=[*stated("title", "keywords"), *filter(None, [facts.get("title")])],
        topics=stated("topics"),
        columns=[str(part["name"]) for part in facts.get("fields", [])] + bands,
        mission=scene.mission,
        own=own_words(db) if own is None else own,
    )
    found_theme = recognised["theme"] if recognised else None
    told = facts.get("period") or dates.of_layer(facts.get("service") or {})
    if told and "/" in told and not scene.mission:
        scene = replace(scene, acquired=None)  # its first day, not the moment of a picture
    dated, dated_from = (
        (scene.acquired[:10], when_from or "name")
        if scene.acquired
        else dates.when(full_name, folders, stated("dates"), told) or (None, None)
    )
    db.execute(
        """UPDATE dataset SET theme = ?, theme_why = ?, year = ?, year_from = ?, dated = ?,
                  sort_name = ?, indexed = 1, acquired = ?, acquired_from = ?, mission = ?,
                  level = ?, tile = ?, cloud = ?, scene = ?, hints = ?
           WHERE id = ?""",
        (
            found_theme,
            json.dumps(recognised, ensure_ascii=False) if recognised else None,
            dates.last_year(dated) if dated else None, dated_from, dated,
            sort_name(row["title"] or row["name"]),
            scene.acquired, when_from if scene.acquired else None,
            scene.mission, scene.level, scene.tile, scene.cloud,
            json.dumps(scene.to_json()) if scene.mission or scene.acquired else None,
            hints.of(row["kind"], row["format"], row["placement"], row["width"], row["height"],
                     row["size"], facts),
            dataset_id,
        ),
    )  # fmt: skip

    tags = db.execute(
        """SELECT t.name FROM dataset_tag x JOIN tag t ON t.id = x.tag_id WHERE x.dataset_id = ?""",
        (dataset_id,),
    )
    own_theme = row["own_theme"]
    about = [
        *(name for (name,) in tags), row["description"], row["credit"], facts.get("title"),
        found_theme if own_theme is None else own_theme, row["kind"], row["format"],
        *BY_NAME_SUFFIXES.get(row["format"], ()),
        row["crs_code"], row["crs_name"], row["geometry_type"], *bands[:50],
        scene.mission, scene.satellite, scene.sensor, scene.level, scene.mode, scene.direction,
        scene.tile, f"T{scene.tile}" if scene.mission == "Sentinel-2" else None, scene.acquired,
        *stated("title", "keywords", "topics", "organisations", "abstract", "purpose", "people"),
    ]  # fmt: skip
    texts = (
        with_words(f"{row['title']} {full_name}" if row["title"] else full_name),
        with_words(" / ".join([row["source"], *folders])),
        # What is in it: the fields of a table, the layers of a project or drawing.
        " ".join(
            str(part["name"])
            for part in (
                *facts.get("fields", []),
                *facts.get("layers", []),
                *facts.get("kinds", []),
            )
        )[:MAX_ABOUT],
        "\n".join(part for part in about if part)[:MAX_ABOUT],
    )
    for table in ("search_words", "search_parts"):
        db.execute(f"DELETE FROM {table} WHERE rowid = ?", (dataset_id,))
        db.execute(f"INSERT INTO {table} {COLUMNS} VALUES (?, ?, ?, ?, ?)", (dataset_id, *texts))


def scene_of(
    name: str, folders: list[str], told: dict[str, Any] | None
) -> tuple[Scene, str | None]:
    """What the file says comes first, then official names of products, then any date."""
    known = [Scene(**told)] if told else []
    # Files that were taken out of a product often lie in a folder with its name.
    for text in (name, *reversed(folders[-3:])):
        if found := from_name(text):
            known.append(found)
            break
    scene = Scene()
    for one in known:
        scene = scene.over(one)
    if scene.acquired:
        return scene, "metadata" if told and told.get("acquired") else "name"
    day = date_in(name)
    return (Scene(acquired=day).over(scene), "name") if day else (scene, None)


BY_NAME_SUFFIXES = {name: fmt.suffixes[:2] for name, fmt in BY_NAME.items()}


def sort_name(name: str) -> str:
    """`Tile 2` before `tile 10`, and `Évora` between `Elvas` and `Faro`."""
    return re.sub(r"\d+", lambda number: number[0].zfill(12), plain(name).casefold())


def with_words(text: str) -> str:
    """`LandCoverMap` is found as such, and by "cover map"."""
    words = " ".join(split_words(text))
    return text if words == text.lower() else f"{text} {words}"
