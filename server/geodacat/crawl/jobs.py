"""The queue of work for the readers. It is part of the catalogue, so it survives a restart.

Reading facts always goes before drawing previews, so that everything is findable early.
"""

import json
import logging
import sqlite3
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from functools import lru_cache, partial
from pathlib import Path
from threading import Event, Semaphore
from typing import ClassVar

from geodacat.catalog import indexing
from geodacat.catalog.database import Catalogue
from geodacat.catalog.datasets import save_answer, save_drawing
from geodacat.crawl import moves, pace
from geodacat.crawl.listing import is_cloud_only
from geodacat.crawl.readers import (
    FOR_NETWORK,
    PREVIEW,
    READER,
    TIME_LIMIT,
    Answer,
    Drawing,
    ReaderProcess,
)
from geodacat.crawl.troubles import DISMISSED
from geodacat.databases import has_files, is_database, joined
from geodacat.ids import now
from geodacat.online import client, layers
from geodacat.online.address import is_service
from geodacat.paths import extended, has_content, on_network
from geodacat.preview.image import Output
from geodacat.scenes import FORMAT as SCENE

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
# Point clouds and large models need up to a gigabyte each, and point clouds all cores.
LARGE_WORK = Semaphore(2)
LARGE_MODEL = 50_000_000  # bytes
MODELS = ("Wavefront OBJ", "PLY", "STL", "glTF", "3D Tiles", "CityJSON", "IFC")
READERS = 6  # raise it when files can be read that failed before
CLOUDS = 1  # raise it when point clouds are read or drawn better than before


IN_CLOUD = "This file is only in the cloud at the moment, and opening it would download it."


@dataclass(frozen=True)
class Job:
    """Read the facts of one asset."""

    asset_id: int
    root: Path | str  # a folder, or the address of a database or web service
    path: Path | str
    format: str
    members: tuple[str, ...]
    signature: str
    is_large: bool = False


@dataclass(frozen=True)
class DrawJob:
    """Draw the preview of one dataset."""

    dataset_id: int
    uid: str
    root: Path | str  # a folder, or the address of a database or web service
    path: Path | str
    format: str
    layer: str
    kind: str
    crs: str | None
    signature: str
    is_large: bool = False


OnDone = Callable[[Job, Answer], None]


def add(db: sqlite3.Connection, asset_id: int, priority: int = 0) -> None:
    db.execute(
        """INSERT INTO job (asset_id, priority) VALUES (?, ?)
           ON CONFLICT (asset_id) DO UPDATE SET priority = excluded.priority, attempts = 0""",
        (asset_id, priority),
    )


def retry_after_update(db: sqlite3.Connection) -> bool:
    """Files that an older version could not read may work now. Says whether there was one."""
    row = db.execute("SELECT value FROM setting WHERE key = 'readers'").fetchone()
    if row is None or json.loads(row[0]) != READERS:
        retry_unreadable(db, dismissed=True)
        if row and json.loads(row[0]) < 5:
            read_equals_again(db)
        db.execute("INSERT OR REPLACE INTO setting VALUES ('readers', ?)", (json.dumps(READERS),))
        return True
    return False


def read_equals_again(db: sqlite3.Connection) -> None:
    """Until version 1.0, files of one series could pass for copies of each other."""
    rows = db.execute(
        """SELECT id FROM asset WHERE state = 'current' AND fingerprint NOT LIKE '%:%:%'
             AND fingerprint NOT LIKE 'folder:%' AND fingerprint NOT LIKE 'product:%'
             AND fingerprint IN (SELECT fingerprint FROM asset WHERE fingerprint IS NOT NULL
                                 GROUP BY fingerprint HAVING count(*) > 1)"""
    ).fetchall()
    for (asset_id,) in rows:
        add(db, asset_id)


def renew_clouds(db: sqlite3.Connection) -> int:
    """Reads and draws point clouds again after an update that does it better."""
    row = db.execute("SELECT value FROM setting WHERE key = 'clouds'").fetchone()
    if row is not None and json.loads(row[0]) == CLOUDS:
        return 0
    rows = db.execute(
        """SELECT DISTINCT a.id FROM asset a JOIN dataset d ON d.asset_id = a.id
           WHERE d.kind = 'pointcloud' AND a.state = 'current'"""
    ).fetchall()
    for (asset_id,) in rows:
        add(db, asset_id)
    db.execute("INSERT OR REPLACE INTO setting VALUES ('clouds', ?)", (json.dumps(CLOUDS),))
    return len(rows)


def retry_unreadable(
    db: sqlite3.Connection, source_id: int | None = None, dismissed: bool = False
) -> int:
    """Those that the user has dismissed are left alone, unless they are asked for too."""
    rows = db.execute(
        f"""UPDATE asset AS a SET state = 'waiting', problem = NULL
           WHERE state = 'unreadable' AND (?1 IS NULL OR source_id = ?1)
             AND ({dismissed:d} OR NOT {DISMISSED}) RETURNING id""",
        (source_id,),
    ).fetchall()
    for (asset_id,) in rows:
        add(db, asset_id)
    db.execute(
        """UPDATE preview SET state = 'waiting', attempts = 0, problem = NULL
           WHERE state = 'failed' AND dataset_id IN (
             SELECT d.id FROM dataset d JOIN asset a ON a.id = d.asset_id
             WHERE ?1 IS NULL OR a.source_id = ?1)""",
        (source_id,),
    )
    return len(rows)


def recover(catalogue: Catalogue) -> None:
    """Takes up work that was running when the program ended, possibly because of it."""
    with catalogue.write() as db:
        stuck = db.execute(
            """SELECT a.id, a.signature FROM job j JOIN asset a ON a.id = j.asset_id
               WHERE j.running = 1 AND j.attempts >= ?""",
            (MAX_ATTEMPTS,),
        ).fetchall()
        for asset_id, signature in stuck:
            problem = f"GeoDaCat ended {MAX_ATTEMPTS} times while reading this file."
            finish(db, asset_id, signature, Answer("unreadable", problem=problem))
        db.execute("UPDATE job SET running = 0 WHERE running = 1")
        db.execute(
            """UPDATE preview SET running = 0,
                 state = CASE WHEN attempts >= ? THEN 'failed' ELSE state END
               WHERE running = 1""",
            (MAX_ATTEMPTS,),
        )


def waiting(catalogue: Catalogue) -> int:
    with catalogue.read() as db:
        count: int = db.execute(
            """SELECT count(*) FROM job j JOIN asset a ON a.id = j.asset_id
               JOIN source s ON s.id = a.source_id WHERE s.online = 1 AND s.paused = 0"""
        ).fetchone()[0]
    return count


def claim(catalogue: Catalogue) -> Job | None:
    with catalogue.write() as db:
        row = db.execute(
            """SELECT a.id, s.path AS root, a.path, a.format, a.members, a.signature, a.size
               FROM job j JOIN asset a ON a.id = j.asset_id JOIN source s ON s.id = a.source_id
               WHERE j.running = 0 AND s.online = 1 AND s.paused = 0 AND s.list_only = 0
               ORDER BY j.priority DESC, j.asset_id LIMIT 1"""
        ).fetchone()
        if row is None:
            return None
        db.execute(
            "UPDATE job SET running = 1, attempts = attempts + 1 WHERE asset_id = ?", (row["id"],)
        )
    root, path = place_of(row)
    members = tuple(json.loads(row["members"]))
    is_large = row["format"] in MODELS and row["size"] > LARGE_MODEL
    return Job(row["id"], root, path, row["format"], members, row["signature"], is_large)


def place_of(row: sqlite3.Row) -> tuple[Path | str, Path | str]:
    if not has_files(row["root"]):
        return row["root"], joined(row["root"], row["path"])
    return Path(row["root"]), Path(row["root"]) / row["path"]


# A place drawn on the map says nothing about the coordinates in the file.
DRAWABLE = """SELECT d.id, d.uid, s.path AS root, a.path, a.format, d.layer, d.kind,
                     a.signature, a.size, CASE WHEN o.ring IS NOT NULL THEN 'drawn'
                                       ELSE coalesce(o.position, d.position) END AS position,
                     coalesce(o.crs, d.crs_code, d.crs_wkt) AS crs
              FROM dataset d JOIN asset a ON a.id = d.asset_id JOIN source s ON s.id = a.source_id
              LEFT JOIN own_place o ON o.dataset_id = d.id
              JOIN preview p ON p.dataset_id = d.id
              WHERE a.state = 'current' AND d.present = 1 AND s.online = 1"""


def draw_job(row: sqlite3.Row) -> DrawJob:
    root, path = place_of(row)
    return DrawJob(
        row["id"], row["uid"], root, path, row["format"], row["layer"],
        row["kind"], row["crs"] if row["position"] == "located" else None, row["signature"],
        row["kind"] == "pointcloud" or (row["kind"] == "mesh" and row["size"] > LARGE_MODEL),
    )  # fmt: skip


def draw_lost_pictures(catalogue: Catalogue, thumbs: Path) -> None:
    """Draws again what the catalogue says is drawn but is not there, as after a restore."""
    there = {file.name.split(".")[0] for file in thumbs.glob("*/*.webp")}
    with catalogue.write() as db:
        ready = db.execute(
            """SELECT d.id, d.uid FROM preview p JOIN dataset d ON d.id = p.dataset_id
               WHERE p.state = 'ready'"""
        )
        lost = [(row["id"],) for row in ready if row["uid"] not in there]
        db.executemany(
            """UPDATE preview SET state = 'waiting', attempts = 0, made_at = NULL
               WHERE dataset_id = ?""",
            lost,
        )


def claim_drawing(catalogue: Catalogue, large: bool = True) -> DrawJob | None:
    """Web services are only asked for what somebody has looked at. Without `large`, what needs
    much memory is left to others."""
    small = f"AND d.kind <> 'pointcloud' AND (d.kind <> 'mesh' OR a.size <= {LARGE_MODEL})"
    with catalogue.write() as db:
        row = db.execute(
            f"""{DRAWABLE} AND p.state = 'waiting' AND p.running = 0
                  AND s.paused = 0 AND s.list_only = 0
                  AND (s.service IS NULL OR p.priority > 0) {"" if large else small}
                ORDER BY p.priority DESC, p.dataset_id LIMIT 1"""
        ).fetchone()
        if row is None:
            return None
        db.execute(
            "UPDATE preview SET running = 1, attempts = attempts + 1 WHERE dataset_id = ?",
            (row["id"],),
        )
    return draw_job(row)


def find_dataset(catalogue: Catalogue, uid: str) -> DrawJob | None:
    """Where to find a dataset, whether or not it can be drawn."""
    with catalogue.read() as db:
        row = db.execute(
            f"{DRAWABLE.replace('JOIN preview', 'LEFT JOIN preview')} AND d.uid = ?", (uid,)
        ).fetchone()
    return at_hand(row)


def at_hand(row: sqlite3.Row | None) -> DrawJob | None:
    job = draw_job(row) if row else None
    return None if job and is_cloud_only(job.path) else job


def find_drawing(catalogue: Catalogue, uid: str) -> DrawJob | None:
    """The same work for one dataset, outside the queue."""
    with catalogue.read() as db:
        row = db.execute(f"{DRAWABLE} AND d.uid = ?", (uid,)).fetchone()
    return at_hand(row)


def finish(
    db: sqlite3.Connection,
    asset_id: int,
    signature: str,
    answer: Answer,
    old: moves.Gone | None = None,
) -> None:
    """Saves what was read. `old` is the entry that the file had before it was renamed."""
    row = db.execute("SELECT signature FROM asset WHERE id = ?", (asset_id,)).fetchone()
    if row is None:
        return  # the source was removed in the meantime
    if row["signature"] != signature:
        # The file changed while it was read. The answer is out of date, so read it again.
        db.execute("UPDATE job SET running = 0 WHERE asset_id = ?", (asset_id,))
        return
    if old is not None and moves.take_place(db, old, asset_id):  # also removes the job
        asset_id = old.id
    save_answer(db, asset_id, answer)
    db.execute("DELETE FROM job WHERE asset_id = ?", (asset_id,))
    if answer.fingerprint and (ends := moves.ends_of(answer.fingerprint)) != answer.fingerprint:
        for (equal,) in db.execute(
            "SELECT id FROM asset WHERE fingerprint = ? AND state = 'current'", (ends,)
        ).fetchall():
            add(db, equal)  # read by an older version, which did not look between the ends


def is_lost(path: Path | str, format_name: str) -> bool:
    """Whether the file has gone since it was listed. A scene is not always a file or folder."""
    if isinstance(path, str) or format_name == SCENE:
        return False
    return not Path(extended(path)).exists()


def forget_signature(db: sqlite3.Connection, asset_id: int) -> None:
    """The next scan then reads the file again if it is back, however it looks."""
    db.execute("UPDATE asset SET signature = '' WHERE id = ?", (asset_id,))


def want_previews(catalogue: Catalogue, dataset_ids: list[int], priority: int) -> None:
    """Draws these first, because the user is looking at them."""
    marks = ", ".join("?" * len(dataset_ids))
    with catalogue.write() as db:
        db.execute(
            f"""UPDATE preview SET priority = ?
                WHERE state = 'waiting' AND dataset_id IN ({marks})""",
            (priority, *dataset_ids),
        )


def needs_network_rights(root: Path | str) -> bool:
    """A share asks who we are, which a protected reader cannot answer. A database does not."""
    return isinstance(root, Path) and on_network(root)


def patiently(change: Callable[[], object]) -> None:
    """Replaces or deletes a picture. Windows refuses while a browser is reading it."""
    for pause in (0.02, 0.1, 0.5, 2):
        try:
            change()
            return
        except PermissionError:
            time.sleep(pause)
    change()


class SecondLooks:
    """A virus scanner or another program may hold a file just when we want to read it. So nothing
    counts as broken before it has failed twice, the second time after everything else."""

    PAUSE = 0.5  # seconds between the two, at least
    failed: ClassVar[dict[str, float]] = {}  # when; any worker may take the second look

    def __init__(self, catalogue: Catalogue) -> None:
        self.catalogue = catalogue

    def wait(self, path: Path | str) -> None:
        if (since := self.failed.pop(str(path), None)) is not None:
            time.sleep(max(0.0, since + self.PAUSE - time.monotonic()))

    def grant(self, table: str, key: str, value: int, path: Path | str) -> bool:
        with self.catalogue.write() as db:
            granted = db.execute(
                f"""UPDATE {table} SET running = 0, priority = -1
                    WHERE {key} = ? AND attempts = 1 RETURNING 1""",
                (value,),
            ).fetchone()
        if granted:
            self.failed[str(path)] = time.monotonic()
        return bool(granted)


class Worker:
    """Does one piece of work after the other, with reader processes of its own."""

    def __init__(
        self,
        catalogue: Catalogue,
        thumbs: Path | None,
        command: tuple[str, ...] = READER,
        limit: float = TIME_LIMIT,
        on_done: OnDone = lambda job, answer: None,
        in_front: bool = False,
    ) -> None:
        self.catalogue = catalogue
        self.thumbs = thumbs
        self.on_done = on_done
        self.local = ReaderProcess(command, limit, in_front)
        self.remote = ReaderProcess((*command, *FOR_NETWORK), limit, in_front)
        self.is_remote = lru_cache(needs_network_rights)
        self.online = client.of(catalogue)
        self.second = SecondLooks(catalogue)
        self.aborted = False
        self.leaving = False  # it finishes what it does and then goes

    def step(self) -> bool:
        """False when there was nothing to do."""
        if job := claim(self.catalogue):
            try:
                return self.read(job)
            except Exception:
                self.try_again(job)
                raise
        with self.catalogue.write() as db:
            if indexing.index_waiting(db):
                return True
        return self.thumbs is not None and self.draw_next(self.thumbs)

    def draw_next(self, thumbs: Path) -> bool:
        # Who cannot do large work now does something else instead of waiting for its turn.
        may_be_large = LARGE_WORK.acquire(blocking=False)
        try:
            drawing = claim_drawing(self.catalogue, may_be_large)
            if may_be_large and not (drawing and drawing.is_large):
                LARGE_WORK.release()
                may_be_large = False
            if drawing is None:
                return False
            try:
                return self.draw(drawing, thumbs)
            except Exception:
                self.try_again(drawing)
                raise
        finally:
            if may_be_large:
                LARGE_WORK.release()

    def read(self, job: Job) -> bool:
        files = [job.path, *(Path(job.path).parent / name for name in job.members)]
        if has_files(job.root) and any(map(is_cloud_only, files)):
            with self.catalogue.write() as db:
                db.execute("DELETE FROM job WHERE asset_id = ?", (job.asset_id,))
                db.execute(
                    "UPDATE asset SET state = 'cloud-only' WHERE id = ? AND state = 'waiting'",
                    (job.asset_id,),
                )
            return True
        self.second.wait(job.path)
        with LARGE_WORK if job.is_large else nullcontext():
            answer = self.facts(job)
        if self.aborted:
            self.give_back("job", "asset_id", job.asset_id)
            return False
        if answer.status == "unreadable" and (answer.away or self.is_away(job.root)):
            self.give_back("job", "asset_id", job.asset_id, job.root)
            return True
        if (
            answer.status == "unreadable" and has_files(job.root) and not answer.final
            and self.second.grant("job", "asset_id", job.asset_id, job.path)
        ):  # fmt: skip
            return True
        # Looks at the disk, which may take a while, so it is done before others must wait.
        old = moves.find_by_content(self.catalogue, job.asset_id, answer.fingerprint)
        with self.catalogue.write() as db:
            finish(db, job.asset_id, job.signature, answer, old)
            if answer.status == "unreadable" and is_lost(job.path, job.format):
                forget_signature(db, job.asset_id)
        self.on_done(job, answer)
        return True

    def draw(self, job: DrawJob, thumbs: Path) -> bool:
        if has_files(job.root) and is_cloud_only(job.path):
            with self.catalogue.write() as db:
                save_drawing(db, job.dataset_id, job.signature, Drawing(None, problem=IN_CLOUD))
            return True
        self.second.wait(job.path)
        made = self.picture(job)
        if self.aborted:
            self.give_back("preview", "dataset_id", job.dataset_id)
            return False
        if not made.image and (made.away or self.is_away(job.root)):
            self.give_back("preview", "dataset_id", job.dataset_id, job.root)
            return True
        if (
            not made.image and has_files(job.root) and not made.final
            and self.second.grant("preview", "dataset_id", job.dataset_id, job.path)
        ):  # fmt: skip
            return True
        self.keep(job, made, thumbs)
        if not made.image and is_lost(job.path, job.format):
            with self.catalogue.write() as db:
                row = db.execute(
                    "SELECT asset_id FROM dataset WHERE id = ?", (job.dataset_id,)
                ).fetchone()
                if row:
                    forget_signature(db, row[0])
        return True

    def facts(self, job: Job) -> Answer:
        if not is_service(job.root):
            return self.reader(job.root).read(job.path, job.format, job.members)
        with self.catalogue.read() as db:
            options = layers.options_of(db, str(job.root))
        try:
            return layers.describe(self.online, str(job.path), options, self.local.ask)
        except client.Unanswered as error:
            return Answer("unreadable", problem=str(error), away=error.is_away)

    def picture(self, job: DrawJob, output: Output = PREVIEW) -> Drawing:
        if not is_service(job.root):
            return self.reader(job.root).draw(
                job.path, job.format, job.layer, job.kind, job.crs, output
            )
        try:
            return layers.draw(self.online, str(job.path), output, self.local)
        except client.Unanswered as error:
            return Drawing(None, problem=str(error), away=error.is_away)

    def reader(self, root: Path | str) -> ReaderProcess:
        return self.remote if self.is_remote(root) else self.local

    def keep(self, job: DrawJob, made: Drawing, thumbs: Path) -> None:
        if made.image:
            target = thumb_file(thumbs, job.uid)
            target.parent.mkdir(parents=True, exist_ok=True)
            unfinished = target.with_suffix(".part")
            unfinished.write_bytes(made.image)
            patiently(lambda: unfinished.replace(target))
            for old in other_files(thumbs, job.uid):  # they show the old content
                patiently(partial(old.unlink, missing_ok=True))
        with self.catalogue.write() as db:
            save_drawing(db, job.dataset_id, job.signature, made)

    def try_again(self, job: Job | DrawJob) -> None:
        """After a fault of ours. Work that stayed marked as running would never be done."""
        problem = "GeoDaCat could not save the result. Its log says why."
        with self.catalogue.write() as db:
            if isinstance(job, Job):
                given_up = db.execute(
                    "UPDATE job SET running = 0 WHERE asset_id = ? RETURNING attempts >= ?",
                    (job.asset_id, MAX_ATTEMPTS),
                ).fetchone()
                if given_up and given_up[0]:
                    answer = Answer("unreadable", problem=problem)
                    finish(db, job.asset_id, job.signature, answer)
                return
            db.execute(
                """UPDATE preview SET running = 0,
                     state = CASE WHEN attempts >= ?1 THEN 'failed' ELSE state END,
                     problem = CASE WHEN attempts >= ?1 THEN ?2 ELSE problem END
                   WHERE dataset_id = ?3""",
                (MAX_ATTEMPTS, problem, job.dataset_id),
            )

    def is_away(self, root: Path | str) -> bool:
        """After a failure: is it the file, or has its drive or server gone?"""
        if is_service(root):
            return False  # the failure has said so itself
        if is_database(root):
            return bool(self.local.ask({"do": "tables", "path": str(root)})["status"] != "read")
        return not has_content(root)

    def give_back(self, table: str, key: str, value: int, away: Path | str | None = None) -> None:
        """Quitting in the middle is not the file's fault, so it does not count as an attempt.
        Neither is a drive that went `away`: its files wait until it is back."""
        with self.catalogue.write() as db:
            db.execute(
                f"UPDATE {table} SET running = 0, attempts = attempts - 1 WHERE {key} = ?",
                (value,),
            )
            if away is not None:
                source = db.execute(
                    "UPDATE source SET online = 0 WHERE path = ? RETURNING id", (str(away),)
                ).fetchone()
                if source:
                    db.execute(
                        """UPDATE scan_run SET outcome = 'offline', finished_at = ?
                           WHERE source_id = ? AND finished_at IS NULL AND outcome IS NOT NULL""",
                        (now(), source[0]),
                    )

    def abort(self) -> None:
        """Called from another thread to quit at once."""
        self.aborted = True
        self.local.abort()
        self.remote.abort()

    def close(self) -> None:
        self.local.close()
        self.remote.close()


def thumb_file(thumbs: Path, uid: str) -> Path:
    """The end of a uid is random, so the files spread evenly over 256 folders."""
    return thumbs / uid[-2:] / f"{uid}.webp"


def large_file(thumbs: Path, uid: str, look: str = "") -> Path:
    return look_file(thumbs, uid, look).with_suffix(".large.webp")


def look_file(thumbs: Path, uid: str, look: str) -> Path:
    """`uid.heights.webp`, or the ordinary preview when no look is named."""
    file = thumb_file(thumbs, uid)
    return file.with_suffix(f".{look}.webp") if look else file


def other_files(thumbs: Path, uid: str) -> list[Path]:
    """Every picture of a dataset but its ordinary preview."""
    return list(thumb_file(thumbs, uid).parent.glob(f"{uid}.*.webp"))


def run(
    catalogue: Catalogue,
    workers: int | None = None,
    stop: Event | None = None,
    on_done: OnDone = lambda job, answer: None,
    command: tuple[str, ...] = READER,
    limit: float = TIME_LIMIT,
    thumbs: Path | None = None,
) -> None:
    """Works until the queue is empty or `stop` is set. Used by the command line."""
    stop = stop or Event()

    def work() -> None:
        worker = Worker(catalogue, thumbs, command, limit, on_done)
        try:
            while not stop.is_set():
                try:
                    if not worker.step():
                        break
                except Exception:  # what failed does not come back more than a few times
                    log.exception("A reader could not finish its work")
        finally:
            worker.close()

    recover(catalogue)
    count = workers or pace.automatic()
    if waiting(catalogue) == 0 and thumbs is None:
        return
    with ThreadPoolExecutor(count, thread_name_prefix="reader") as pool:
        for future in [pool.submit(work) for _ in range(count)]:
            future.result()
