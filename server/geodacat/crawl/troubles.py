"""Files and folders that need attention, and those of them that the user has dismissed."""

import json
import sqlite3
from typing import Any, Literal

Group = Literal["unreadable", "missing", "cloud-only", "folders"]
STATES = ("unreadable", "missing", "cloud-only")
# For a query in which `a` is the asset.
DISMISSED = "coalesce(a.dismissed = a.state || ':' || a.signature, 0)"


def folders(db: sqlite3.Connection, source: int | None) -> list[dict[str, Any]]:
    """Those that the last scan could not list."""
    known = {
        (row["source_id"], row["path"], row["problem"])
        for row in db.execute("SELECT source_id, path, problem FROM dismissed_folder")
    }
    return [
        {
            "source_id": row["id"],
            "source_name": row["name"],
            "path": path,
            "problem": problem,
            "dismissed": (row["id"], path, problem) in known,
        }
        for row in db.execute(
            """SELECT s.id, s.name, r.problems FROM source s JOIN scan_run r
               ON r.id = (SELECT max(id) FROM scan_run WHERE source_id = s.id)
               WHERE r.problems <> '[]' AND (?1 IS NULL OR s.id = ?1)""",
            (source,),
        )
        for path, problem in json.loads(row["problems"])
    ]


def listed(
    db: sqlite3.Connection, source: int | None, limit: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """What still needs attention comes first, so that a long list never cuts it off."""
    files = db.execute(
        f"""SELECT a.uid AS asset_uid, a.path, a.format, a.state, a.problem,
                   s.name AS source_name, {DISMISSED} AS dismissed
            FROM asset a JOIN source s ON s.id = a.source_id
            WHERE a.state IN ('unreadable', 'missing', 'cloud-only') AND (?1 IS NULL OR s.id = ?1)
            ORDER BY dismissed, a.state DESC, s.name, a.path LIMIT ?2""",
        (source, limit),
    )
    found = sorted(folders(db, source), key=lambda folder: folder["dismissed"])
    return [dict(row) for row in files], found[:limit]


def dismiss(
    db: sqlite3.Connection, source: int, group: Group, one: str | None, dismissed: bool
) -> None:
    """All of a group, or `one` of it: the id of a file, or the path of a folder."""
    if group != "folders":
        db.execute(
            """UPDATE asset SET dismissed = CASE WHEN ?4 THEN state || ':' || signature END
               WHERE source_id = ?1 AND state = ?2 AND (?3 IS NULL OR uid = ?3)""",
            (source, group, one, dismissed),
        )
        return
    db.execute(
        "DELETE FROM dismissed_folder WHERE source_id = ?1 AND (?2 IS NULL OR path = ?2)",
        (source, one),
    )
    if dismissed:
        db.executemany(
            "INSERT OR REPLACE INTO dismissed_folder VALUES (?, ?, ?)",
            [
                (source, folder["path"], folder["problem"])
                for folder in folders(db, source)
                if one is None or folder["path"] == one
            ],
        )
