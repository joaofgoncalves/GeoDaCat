"""Readers that keep rasters open while somebody looks at them on the map."""

from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Timer
from typing import Any

from geodacat.catalog.database import Catalogue
from geodacat.crawl import jobs

READERS = 3  # a map asks for a dozen tiles at once
LIMIT = 30.0  # seconds for one question
PATIENCE = 60.0  # seconds to wait for a free reader
LET_GO = 20.0  # seconds after which the files are closed


class Lookers:
    def __init__(self, catalogue: Catalogue, command: tuple[str, ...]) -> None:
        self.catalogue = catalogue
        self.workers = [
            jobs.Worker(catalogue, None, command, LIMIT, in_front=True) for _ in range(READERS)
        ]
        self.free: Queue[jobs.Worker] = Queue()
        for worker in self.workers:
            self.free.put(worker)
        self.lock = Lock()
        self.timer: Timer | None = None
        self.stopped = False

    def ask(self, uid: str, **question: Any) -> dict[str, Any] | None:
        """None when the file is not available now."""
        job = jobs.find_drawing(self.catalogue, uid)
        if job is None or self.stopped:
            return None
        if job.kind != "raster" or not job.crs:
            problem = "Only rasters with a known place can be shown in detail."
            return {"status": "unreadable", "problem": problem}
        task = {
            "path": str(job.path), "format": job.format, "layer": job.layer, "crs": job.crs,
            **question,
        }  # fmt: skip
        return self.ask_next(task, job.root)

    def ask_next(self, task: dict[str, Any], root: Path | str = "") -> dict[str, Any]:
        """Asks the reader that is free first."""
        try:
            worker = self.free.get(timeout=PATIENCE)
        except Empty:
            return {"status": "unreadable", "problem": "Reading takes too long at the moment."}
        try:
            return worker.reader(root).ask(task)
        finally:
            self.free.put(worker)
            self.close_later()

    def close_later(self) -> None:
        """An open file cannot be renamed or deleted in Explorer, so do not keep it long."""
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if not self.stopped:
                self.timer = Timer(LET_GO, self.close_idle)
                self.timer.daemon = True
                self.timer.start()

    def close_idle(self) -> None:
        idle = []
        while True:
            try:
                idle.append(self.free.get_nowait())
            except Empty:
                break
        for worker in idle:
            worker.close()
            self.free.put(worker)

    def abort(self) -> None:
        self.stopped = True
        if self.timer:
            self.timer.cancel()
        for worker in self.workers:
            worker.abort()

    def close(self) -> None:
        for worker in self.workers:
            worker.close()
