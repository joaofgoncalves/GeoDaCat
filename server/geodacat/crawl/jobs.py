"""The queue of assets to read. It is part of the catalogue, so it survives a restart."""

import os
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Event

from geodacat.catalog.database import Catalogue
from geodacat.catalog.datasets import save_answer
from geodacat.crawl.readers import FOR_NETWORK, READER, TIME_LIMIT, Answer, ReaderProcess
from geodacat.paths import on_network

MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class Job:
    asset_id: int
    root: Path
    path: Path
    format: str


def default_workers() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def add(db: sqlite3.Connection, asset_id: int, priority: int = 0) -> None:
    db.execute(
        """INSERT INTO job (asset_id, priority) VALUES (?, ?)
           ON CONFLICT (asset_id) DO UPDATE SET priority = excluded.priority, attempts = 0""",
        (asset_id, priority),
    )


def recover(catalogue: Catalogue) -> None:
    """Takes up jobs that were running when the program ended, possibly because of them."""
    with catalogue.write() as db:
        stuck = db.execute(
            "SELECT asset_id FROM job WHERE running = 1 AND attempts >= ?", (MAX_ATTEMPTS,)
        ).fetchall()
        for (asset_id,) in stuck:
            problem = f"GeoDaCat ended {MAX_ATTEMPTS} times while reading this file."
            finish(db, asset_id, Answer("unreadable", problem=problem))
        db.execute("UPDATE job SET running = 0 WHERE running = 1")


def waiting(catalogue: Catalogue) -> int:
    with catalogue.read() as db:
        count: int = db.execute(
            """SELECT count(*) FROM job j JOIN asset a ON a.id = j.asset_id
               JOIN source s ON s.id = a.source_id WHERE s.online = 1"""
        ).fetchone()[0]
    return count


def claim(catalogue: Catalogue) -> Job | None:
    with catalogue.write() as db:
        row = db.execute(
            """SELECT a.id, s.path AS root, a.path, a.format
               FROM job j JOIN asset a ON a.id = j.asset_id JOIN source s ON s.id = a.source_id
               WHERE j.running = 0 AND s.online = 1
               ORDER BY j.priority DESC, j.asset_id LIMIT 1"""
        ).fetchone()
        if row is None:
            return None
        db.execute(
            "UPDATE job SET running = 1, attempts = attempts + 1 WHERE asset_id = ?", (row["id"],)
        )
    root = Path(row["root"])
    return Job(row["id"], root, root / row["path"], row["format"])


def finish(db: sqlite3.Connection, asset_id: int, answer: Answer) -> None:
    save_answer(db, asset_id, answer)
    db.execute("DELETE FROM job WHERE asset_id = ?", (asset_id,))


def run(
    catalogue: Catalogue,
    workers: int | None = None,
    stop: Event | None = None,
    on_done: Callable[[Job, Answer], None] = lambda job, answer: None,
    command: tuple[str, ...] = READER,
    limit: float = TIME_LIMIT,
) -> None:
    """Reads until the queue is empty or `stop` is set."""
    stop = stop or Event()
    is_remote = lru_cache(on_network)

    def work() -> None:
        local = ReaderProcess(command, limit)
        remote = ReaderProcess((*command, *FOR_NETWORK), limit)
        try:
            while not stop.is_set() and (job := claim(catalogue)):
                reader = remote if is_remote(job.root) else local
                answer = reader.read(job.path, job.format)
                with catalogue.write() as db:
                    finish(db, job.asset_id, answer)
                on_done(job, answer)
        finally:
            local.close()
            remote.close()

    recover(catalogue)
    count = min(workers or default_workers(), waiting(catalogue))
    if count == 0:
        return
    with ThreadPoolExecutor(count, thread_name_prefix="reader") as pool:
        for future in [pool.submit(work) for _ in range(count)]:
            future.result()
