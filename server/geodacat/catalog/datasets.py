"""Saves what a reader found, keeping the permanent ids of datasets that are still there."""

import json
import sqlite3

from geodacat.catalog import footprints, indexing, uses
from geodacat.crawl.readers import Answer, Drawing
from geodacat.extract.model import Dataset
from geodacat.ids import new_uid, now
from geodacat.organise import placing

COLUMNS = (
    "name", "kind", "format", "crs_code", "crs_name", "crs_wkt", "placement", "geometry_type",
    "feature_count", "width", "height", "band_count", "pixel_size", "position",
)  # fmt: skip
UPSERT = f"""
    INSERT INTO dataset (uid, asset_id, layer, facts, {", ".join(COLUMNS)})
    VALUES (?, ?, ?, ?, {", ".join("?" * len(COLUMNS))})
    ON CONFLICT (asset_id, layer) DO UPDATE SET present = 1, facts = excluded.facts, outlined = 0,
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
    ids = [save_dataset(db, asset_id, dataset) for dataset in answer.datasets]
    db.execute("DELETE FROM document WHERE asset_id = ?", (asset_id,))
    db.executemany(
        """INSERT INTO document (asset_id, file, standard, content, original)
           VALUES (?, ?, ?, ?, ?)""",
        [
            (asset_id, d.file, d.standard, json.dumps(d.content, ensure_ascii=False), d.original)
            for d in answer.documents
        ],
    )
    for dataset_id in ids:  # last, because the text includes the documents
        indexing.index(db, dataset_id)


def save_dataset(db: sqlite3.Connection, asset_id: int, dataset: Dataset) -> int:
    facts = json.dumps(dataset.facts, ensure_ascii=False)
    values = [getattr(dataset, column) for column in COLUMNS]
    row = db.execute(UPSERT, (new_uid(), asset_id, dataset.layer, facts, *values)).fetchone()
    footprints.store(db, row[0], dataset.shape())
    placing.after_scan(db, row[0])
    if dataset.kind == "project":
        uses.store(db, row[0], dataset.facts)
    if dataset.kind in ("table", "project") or dataset.placement == "empty":
        db.execute("DELETE FROM preview WHERE dataset_id = ?", (row[0],))
    else:
        db.execute(
            # What is hardly map data is drawn last.
            """INSERT INTO preview (dataset_id, priority)
               SELECT id, -aside FROM dataset WHERE id = ? ON CONFLICT (dataset_id) DO UPDATE
               SET state = 'waiting', attempts = 0, problem = NULL""",
            (row[0],),
        )
    return int(row[0])


def save_drawing(db: sqlite3.Connection, dataset_id: int, signature: str, drawing: Drawing) -> None:
    changed = db.execute(
        # Somebody who asks for a new picture meanwhile sets the attempts to 0.
        """SELECT a.signature <> ? OR p.attempts = 0 FROM dataset d
           JOIN asset a ON a.id = d.asset_id JOIN preview p ON p.dataset_id = d.id
           WHERE d.id = ?""",
        (signature, dataset_id),
    ).fetchone()
    if changed is None:
        return  # the source was removed in the meantime
    if changed[0]:
        db.execute("UPDATE preview SET running = 0 WHERE dataset_id = ?", (dataset_id,))
        return
    db.execute(
        """UPDATE preview SET state = ?, running = 0, made_at = ?, partial = ?, corners = ?,
                  problem = ? WHERE dataset_id = ?""",
        (
            "ready" if drawing.image else "failed",
            now(),
            drawing.partial,
            json.dumps(drawing.corners) if drawing.corners else None,
            drawing.problem,
            dataset_id,
        ),
    )
    if drawing.facts:
        # Drawing reads all of a point cloud, the first look only a little of it.
        db.execute(
            "UPDATE dataset SET facts = json_patch(facts, ?) WHERE id = ?",
            (json.dumps(drawing.facts, ensure_ascii=False), dataset_id),
        )
    if drawing.outline is not None and not drawing.outline.is_empty:
        footprints.store(db, dataset_id, drawing.outline)
        db.execute("UPDATE dataset SET outlined = 1 WHERE id = ?", (dataset_id,))
