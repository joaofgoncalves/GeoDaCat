"""Questions the interface asks the catalogue. Reads only."""

import json
import sqlite3
from collections import Counter
from typing import Any

from geodacat.catalog import hints, uses
from geodacat.crawl import troubles
from geodacat.databases import has_files, is_database
from geodacat.geometry import around
from geodacat.network.shares import network_path
from geodacat.online.address import kind_of
from geodacat.organise import edits, projects

Row = dict[str, Any]

FROM = """
    FROM dataset d JOIN asset a ON a.id = d.asset_id JOIN source s ON s.id = a.source_id
    LEFT JOIN edit e ON e.dataset_id = d.id LEFT JOIN own_place o ON o.dataset_id = d.id
"""
ITEM = f"""
    d.uid, d.name, e.title, d.kind, d.format, d.layer, d.geometry_type, d.feature_count,
    d.width, d.height,
    d.band_count, d.pixel_size, coalesce(o.crs, d.crs_code) AS crs_code,
    coalesce(o.crs_name, d.crs_name) AS crs_name,
    CASE WHEN o.dataset_id IS NULL THEN d.placement ELSE 'placed' END AS placement,
    a.uid AS asset_uid, a.state,
    a.size, a.modified_at, a.path, s.id AS source_id, s.name AS source_name, s.online,
    coalesce(o.position, d.position) AS position, o.dataset_id IS NOT NULL AS own_place,
    nullif(coalesce(e.theme, d.theme), '') AS theme,
    CASE WHEN e.theme IS NOT NULL THEN 'yours'
         ELSE d.theme_why ->> '$.certainty' END AS theme_certainty,
    nullif(coalesce(e.year, d.year), 0) AS year, {edits.DATED} AS dated,
    CASE WHEN e.year IS NULL THEN d.acquired END AS acquired, d.mission, d.level, d.tile, d.cloud,
    p.made_at AS preview_version, p.state = 'waiting' AS to_draw,
    -- The old picture stays until the new one is drawn.
    CASE WHEN p.state = 'waiting' AND p.made_at IS NOT NULL THEN 'ready'
         ELSE coalesce(p.state, 'none') END AS preview
"""


def items(db: sqlite3.Connection, ids: list[int]) -> list[Row]:
    """The rows of these datasets, in the same order. Those that are gone are left out."""
    marks = ", ".join("?" * len(ids))
    rows = db.execute(
        f"""SELECT d.id, {ITEM} {FROM} LEFT JOIN preview p ON p.dataset_id = d.id
            WHERE d.id IN ({marks})""",
        ids,
    )
    found = {row["id"]: {**dict(row), "tags": []} for row in rows}
    for dataset_id, name in db.execute(
        f"""SELECT x.dataset_id, t.name FROM dataset_tag x JOIN tag t ON t.id = x.tag_id
            WHERE x.dataset_id IN ({marks}) ORDER BY t.key""",
        ids,
    ):
        if dataset_id in found:
            found[dataset_id]["tags"].append(name)
    return [found[i] for i in ids if i in found]


def dataset(db: sqlite3.Connection, uid: str) -> Row | None:
    row = db.execute(
        f"""SELECT d.id, {ITEM}, d.asset_id, d.crs_wkt, d.facts, a.members, a.problem, a.read_at,
                   s.path AS source_path, s.network_path AS source_network_path,
                   p.partial AS preview_partial, coalesce(o.ring, p.corners) AS corners,
                   o.ring IS NOT NULL AS drawn_place, d.position AS scanned_position,
                   {edits.ASIDE} AS aside, d.scene, d.acquired_from, d.hints,
                   p.problem AS preview_problem, d.outlined, a.fingerprint,
                   d.theme AS scanned_theme, d.theme_why, {edits.SCANNED_DATED} AS scanned_dated,
                   CASE WHEN e.year IS NULL THEN d.year_from END AS year_from
            {FROM} LEFT JOIN preview p ON p.dataset_id = d.id WHERE d.uid = ?""",
        (uid,),
    ).fetchone()
    if row is None:
        return None
    found = dict(row)
    found["facts"] = json.loads(found["facts"])
    found["scene"] = json.loads(found["scene"]) if found["scene"] else None
    found["theme_why"] = json.loads(found["theme_why"]) if found["theme_why"] else None
    found["hints"] = [name for bit, name in hints.NAMES.items() if found["hints"] & bit]
    if found["kind"] == "project":
        found["facts"]["layers"] = uses.layers(db, found["facts"])
    found["used_in"] = uses.projects_with(db, found["id"])
    found["own"] = edits.of(db, found["id"])
    found["projects"] = projects.of_dataset(db, found["id"])
    found["tags"] = [
        r[0]
        for r in db.execute(
            """SELECT t.name FROM dataset_tag x JOIN tag t ON t.id = x.tag_id
               WHERE x.dataset_id = ? ORDER BY t.key""",
            (found["id"],),
        )
    ]
    found["members"] = json.loads(found["members"])
    parts = db.execute(
        "SELECT west, south, east, north FROM footprint_part WHERE dataset_id = ?", (found["id"],)
    ).fetchall()
    found["bounds"] = list(around([tuple(part) for part in parts])) if parts else None
    corners = json.loads(found["corners"]) if found["corners"] else None
    # A picture can only be laid into an area with four corners.
    found["corners"] = corners if corners and len(corners) == 4 else None
    found["copies"] = [
        dict(r)
        for r in db.execute(
            """SELECT d.uid, a.path, s.name AS source_name
               FROM asset a JOIN dataset d ON d.asset_id = a.id JOIN source s ON s.id = a.source_id
               WHERE a.fingerprint = ? AND a.id <> ? AND d.layer = ? AND d.present = 1
                 AND a.state <> 'missing' ORDER BY s.name, a.path LIMIT 50""",
            (found["fingerprint"], found["asset_id"], found["layer"]),
        )
    ]
    found["siblings"] = [
        dict(r)
        for r in db.execute(
            """SELECT uid, name, kind FROM dataset
               WHERE asset_id = ? AND present = 1 AND id <> ? ORDER BY name LIMIT 200""",
            (found["asset_id"], found["id"]),
        )
    ]
    found["documents"] = [
        {**dict(r), "content": json.loads(r["content"])}
        for r in db.execute(
            "SELECT id, file, standard, content FROM document WHERE asset_id = ? ORDER BY file",
            (found["asset_id"],),
        )
    ]
    return found


def sources(db: sqlite3.Connection) -> list[Row]:
    states: dict[int, dict[str, int]] = {}
    dismissed: Counter[int] = Counter()
    troubled: Counter[tuple[int, str]] = Counter()
    for source, state, is_dismissed, number in db.execute(
        f"SELECT source_id, state, {troubles.DISMISSED}, count(*) FROM asset a GROUP BY 1, 2, 3"
    ):
        counts = states.setdefault(source, {})
        counts[state] = counts.get(state, 0) + number
        if state in troubles.STATES:
            if is_dismissed:
                dismissed[source] += number
            else:
                troubled[source, state] += number
    unlisted: Counter[int] = Counter()
    for folder in troubles.folders(db, None):
        (dismissed if folder["dismissed"] else unlisted)[folder["source_id"]] += 1
    found_datasets: dict[int, int] = {}
    aside: dict[int, int] = {}
    for source, is_aside, number in db.execute(
        f"""SELECT a.source_id, {edits.ASIDE}, count(*)
           FROM dataset d JOIN asset a ON a.id = d.asset_id
           WHERE d.present = 1 GROUP BY 1, 2"""
    ):
        (aside if is_aside else found_datasets)[source] = number
    to_draw = dict(
        db.execute(
            """SELECT a.source_id, count(*) FROM preview p JOIN dataset d ON d.id = p.dataset_id
               JOIN asset a ON a.id = d.asset_id
               JOIN source s ON s.id = a.source_id
               WHERE p.state = 'waiting' AND a.state = 'current' AND d.present = 1
                 AND (s.service IS NULL OR p.priority > 0)
               GROUP BY a.source_id"""
        ).fetchall()
    )
    result = []
    for row in db.execute("SELECT * FROM source ORDER BY name COLLATE NOCASE, id").fetchall():
        source = dict(row)
        count_of = states.get(source["id"], {})
        run = db.execute(
            """SELECT started_at, finished_at, outcome, json_array_length(problems) AS unlisted,
                      CASE WHEN outcome = 'offline' THEN problems ->> '$[0][1]' END AS problem
               FROM scan_run WHERE source_id = ? ORDER BY id DESC LIMIT 1""",
            (source["id"],),
        ).fetchone()
        result.append(
            source
            | {
                "network_path": source["path"]
                if not has_files(source["path"])
                else source["network_path"] or network_path(source["path"]),
                "is_database": is_database(source["path"]),
                "service": kind_of(source["path"]) or None,
                "own_network_path": source["network_path"],
                "include": json.loads(source["include"]),
                "exclude": json.loads(source["exclude"]),
                "schedule": json.loads(source["schedule"]),
                "assets": sum(count_of.values()) - count_of.get("not-spatial", 0),
                "datasets": found_datasets.get(source["id"], 0),
                "aside": aside.get(source["id"], 0),
                "unreadable": count_of.get("unreadable", 0),
                "missing": count_of.get("missing", 0),
                "cloud_only": count_of.get("cloud-only", 0),
                # Where files are only listed on purpose, that is nothing to worry about.
                "troubled": sum(
                    troubled[source["id"], state]
                    for state in troubles.STATES
                    if state != "cloud-only" or not source["list_only"]
                ),
                "unlisted": unlisted[source["id"]],
                "dismissed": dismissed[source["id"]],
                "to_read": count_of.get("waiting", 0),
                "to_draw": 0 if source["list_only"] else to_draw.get(source["id"], 0),
                "last_scan": dict(run) if run else None,
            }
        )
    return result


def folders(db: sqlite3.Connection, source: int, parent: int | None) -> list[Row]:
    """The folders directly below one folder, with the number of datasets in each."""
    if parent is None:
        row = db.execute(
            "SELECT id FROM folder WHERE source_id = ? AND path = ''", (source,)
        ).fetchone()
        if row is None:
            return []
        parent = row["id"]
    rows = db.execute(
        """SELECT f.id, f.name, f.path,
                  EXISTS (SELECT 1 FROM folder c WHERE c.parent_id = f.id) AS has_children
           FROM folder f WHERE f.parent_id = ? ORDER BY f.name COLLATE NOCASE""",
        (parent,),
    ).fetchall()
    result = []
    for row in rows:
        number = db.execute(
            f"""SELECT count(*) FROM asset a JOIN dataset d ON d.asset_id = a.id AND d.present = 1
               WHERE NOT {edits.ASIDE} AND a.source_id = ? AND a.path >= ? AND a.path < ?""",
            (source, row["path"] + "/", row["path"] + "0"),
        ).fetchone()[0]
        result.append({**dict(row), "datasets": number})
    return result


def location(db: sqlite3.Connection, uid: str) -> tuple[str, str, str | None] | None:
    """For an asset or a source: the folder of the source, the path below it, and the path of the
    source for other computers, if the user gave one."""
    row = db.execute(
        """SELECT s.path, a.path, s.network_path FROM asset a JOIN source s ON s.id = a.source_id
           WHERE a.uid = ?1
           UNION ALL SELECT path, '', network_path FROM source WHERE uid = ?1""",
        (uid,),
    ).fetchone()
    return (row[0], row[1], row[2]) if row else None
