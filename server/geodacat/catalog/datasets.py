"""Saves what a reader found, keeping the permanent ids of datasets that are still there."""

import json
import sqlite3

from geodacat.catalog import footprints
from geodacat.crawl.readers import Answer, Drawing
from geodacat.extract.model import Dataset
from geodacat.ids import new_uid, now

COLUMNS = (
    "name", "kind", "format", "crs_code", "crs_name", "crs_wkt", "placement", "geometry_type",
    "feature_count", "width", "height", "band_count", "pixel_size",
)  # fmt: skip
UPSERT = f"""
    INSERT INTO dataset (uid, asset_id, layer, facts, {", ".join(COLUMNS)})
    VALUES (?, ?, ?, ?, {", ".join("?" * len(COLUMNS))})
    ON CONFLICT (asset_id, layer) DO UPDATE SET present = 1, facts = excluded.facts,
      {", ".join(f"{c} = excluded.{c}" for c in COLUMNS)}
    RETURNING id
"""


def save_answer(db: sqlite3.Connection, asset_id: int, answer: Answer) -> None:
    state = "current" if answer.status == "read" else answer.status
    db.execute(
        """UPDATE asset SET state = ?, problem = ?, fingerprint = coalesce(?, fingerprint),
                            read_at = ? WHERE id = ?""",
        (state, answer.problem, answer.fingerprint, now(), asset_id),
    )
    if answer.status == "unreadable":
        return  # what was known before may still help the user
    # A layer that is gone stays, marked as absent, because tags and projects may refer to it.
    db.execute("UPDATE dataset SET present = 0 WHERE asset_id = ?", (asset_id,))
    for dataset in answer.datasets:
        save_dataset(db, asset_id, dataset)
    db.execute("DELETE FROM document WHERE asset_id = ?", (asset_id,))
    db.executemany(
        """INSERT INTO document (asset_id, file, standard, content, original)
           VALUES (?, ?, ?, ?, ?)""",
        [
            (asset_id, d.file, d.standard, json.dumps(d.content, ensure_ascii=False), d.original)
            for d in answer.documents
        ],
    )


def save_dataset(db: sqlite3.Connection, asset_id: int, dataset: Dataset) -> None:
    facts = json.dumps(dataset.facts, ensure_ascii=False)
    values = [getattr(dataset, column) for column in COLUMNS]
    row = db.execute(UPSERT, (new_uid(), asset_id, dataset.layer, facts, *values)).fetchone()
    footprints.store(db, row[0], dataset.shape())
    if dataset.kind == "table" or dataset.placement == "empty":
        db.execute("DELETE FROM preview WHERE dataset_id = ?", (row[0],))
    else:
        db.execute(
            """INSERT INTO preview (dataset_id) VALUES (?) ON CONFLICT (dataset_id) DO UPDATE
               SET state = 'waiting', attempts = 0, problem = NULL""",
            (row[0],),
        )


def save_drawing(db: sqlite3.Connection, dataset_id: int, signature: str, drawing: Drawing) -> None:
    changed = db.execute(
        """SELECT a.signature <> ? FROM dataset d JOIN asset a ON a.id = d.asset_id
           WHERE d.id = ?""",
        (signature, dataset_id),
    ).fetchone()
    if changed is None:
        return  # the source was removed in the meantime
    if changed[0]:
        db.execute("UPDATE preview SET running = 0 WHERE dataset_id = ?", (dataset_id,))
        return
    db.execute(
        """UPDATE preview SET state = ?, running = 0, made_at = ?, partial = ?, problem = ?
           WHERE dataset_id = ?""",
        (
            "ready" if drawing.image else "failed",
            now(),
            drawing.partial,
            drawing.problem,
            dataset_id,
        ),
    )
