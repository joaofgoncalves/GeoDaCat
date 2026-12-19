"""The crawler inside the server: lists sources on request and reads in the background."""

import logging
import time
from pathlib import Path
from threading import Condition, Event, Thread

from geodacat.catalog.database import Catalogue
from geodacat.crawl import jobs, scan
from geodacat.crawl.readers import READER, TIME_LIMIT

log = logging.getLogger(__name__)
REST = 5.0  # seconds between looks at the queue when nobody calls


class Crawler:
    def __init__(
        self,
        catalogue: Catalogue,
        thumbs: Path,
        workers: int | None = None,
        command: tuple[str, ...] = READER,
        limit: float = TIME_LIMIT,
    ) -> None:
        self.catalogue = catalogue
        self.thumbs = thumbs
        self.stopping = Event()
        self.news = Condition()
        self.calls = 0  # counts wake-ups, so that none is lost between looking and waiting
        self.to_list: list[int] = []
        self.listing: int | None = None
        self.workers = [
            jobs.Worker(catalogue, thumbs, command, limit)
            for _ in range(workers or jobs.default_workers())
        ]
        self.threads = [Thread(target=self._list, name="listing", daemon=True)]
        self.threads += [
            Thread(target=self._work, args=(worker,), name=f"reader-{i}", daemon=True)
            for i, worker in enumerate(self.workers)
        ]

    def start(self) -> None:
        jobs.recover(self.catalogue)
        with self.catalogue.write() as db:
            scan.close_interrupted_runs(db)
        for thread in self.threads:
            thread.start()

    def stop(self) -> None:
        """Returns within moments. Unfinished work continues at the next start."""
        self.stopping.set()
        self.wake()
        for worker in self.workers:
            worker.abort()
        for thread in self.threads:
            thread.join(timeout=5)
        for worker in self.workers:
            worker.close()

    def request(self, source_id: int) -> None:
        """Queues a source for a scan. Asking twice has no further effect."""
        with self.news:
            if source_id not in self.to_list:
                self.to_list.append(source_id)
        self.wake()

    def is_listing(self, source_id: int) -> bool:
        return self.listing == source_id or source_id in self.to_list

    def wake(self) -> None:
        with self.news:
            self.calls += 1
            self.news.notify_all()

    def look_first_at(self, dataset_ids: list[int]) -> None:
        if dataset_ids:
            jobs.want_previews(self.catalogue, dataset_ids, int(time.time()))

    def _rest(self, seen: int) -> None:
        with self.news:
            if self.calls == seen and not self.stopping.is_set():
                self.news.wait(REST)

    def _list(self) -> None:
        while not self.stopping.is_set():
            seen = self.calls
            with self.news:
                self.listing = self.to_list.pop(0) if self.to_list else None
            if self.listing is None:
                self._rest(seen)
                continue
            try:
                scan.list_and_queue(self.catalogue, self.listing)
            except Exception:  # one source must not end the crawler
                log.exception("Listing source %s failed", self.listing)
            self.listing = None
            self.wake()

    def _work(self, worker: jobs.Worker) -> None:
        while not self.stopping.is_set():
            seen = self.calls
            try:
                if worker.step():
                    continue
                with self.catalogue.write() as db:
                    scan.close_finished_runs(db)
            except Exception:
                log.exception("A reader stopped unexpectedly")
            self._rest(seen)
