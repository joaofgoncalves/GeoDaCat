"""The crawler inside the server: lists sources on request and reads in the background."""

import json
import logging
import time
from contextlib import suppress
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Condition, Event, Lock, Thread, Timer
from typing import Any

from PIL import Image

from geodacat.catalog import indexing
from geodacat.catalog.database import Catalogue
from geodacat.crawl import jobs, pace, scan
from geodacat.crawl.looking import Lookers
from geodacat.crawl.protection import temporary_folder
from geodacat.crawl.readers import READER, TIME_LIMIT, Drawing
from geodacat.crawl.schedule import Schedule, next_due
from geodacat.databases import has_files
from geodacat.geometry import from_globe
from geodacat.online import client, layers
from geodacat.online.address import is_service
from geodacat.paths import extended, has_content, on_network
from geodacat.preview.image import Output, encode

log = logging.getLogger(__name__)
REST = 5.0  # seconds between looks at the queue when nobody calls
LARGE = Output(size=1600)
WATCH = 30.0  # seconds between looks at schedules and drives
SELDOM = 10  # a share without connection is only tried at every tenth look
TABLE_LIMIT = 45.0  # seconds for one question about a table
LET_GO = 20.0  # seconds after which the file of a table is closed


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
        self.accepted: set[int] = set()  # sources whose missing files the user has confirmed
        self.started = datetime.now().astimezone()
        self.looks = 0
        self.command, self.limit = command, limit
        if workers is None:
            with catalogue.read() as db:
                workers = pace.load(db).count
        self.wanted = workers
        self.workers: list[jobs.Worker] = []
        self.staffing = Lock()
        self.viewer = jobs.Worker(catalogue, thumbs, command, limit, in_front=True)
        self.drawing = Lock()
        self.last_drawing = time.monotonic()
        self.browser = jobs.Worker(catalogue, None, command, TABLE_LIMIT, in_front=True)
        self.lookers = Lookers(catalogue, command)
        self.online = client.of(catalogue)
        self.looking = Lock()
        self.letting_go: Timer | None = None
        self.working = 0  # readers that found something to do; only a hint, so without a lock
        self.threads = [Thread(target=self._list, name="listing", daemon=True)]
        self.threads.append(Thread(target=self._watch, name="schedule", daemon=True))

    def start(self) -> None:
        jobs.recover(self.catalogue)
        with self.catalogue.write() as db:
            scan.close_interrupted_runs(db)
            if jobs.retry_after_update(db):
                self.to_list += scan.sources_with_scenes(db)
            self.to_list += [s for s in scan.never_listed(db) if s not in self.to_list]
            jobs.renew_clouds(db)
            indexing.prepare(db)
        for thread in self.threads:
            thread.start()
        self.employ(self.wanted)

    def employ(self, count: int) -> None:
        """Reads so many files at the same time from now on."""
        with self.staffing:
            if self.stopping.is_set():
                return
            active = [worker for worker in self.workers if not worker.leaving]
            for worker in active[count:]:
                worker.leaving = True
            for _ in range(count - len(active)):
                worker = jobs.Worker(self.catalogue, self.thumbs, self.command, self.limit)
                self.workers.append(worker)
                thread = Thread(target=self._work, args=(worker,), name="reader", daemon=True)
                self.threads = [one for one in self.threads if one.is_alive()] + [thread]
                thread.start()
        self.wake()

    def stop(self) -> None:
        """Returns within moments. Unfinished work continues at the next start."""
        with self.staffing:
            self.stopping.set()
        self.wake()
        self.lookers.abort()
        for worker in (*self.workers, self.viewer, self.browser):
            worker.abort()
        for thread in self.threads:
            thread.join(timeout=5)
        self.lookers.close()
        for worker in (*self.workers, self.viewer, self.browser):
            worker.close()
        self.online.close()

    def has_ended(self, within: float) -> bool:
        """After `stop`. A drive or server that does not answer can hold a thread for longer, and
        what it finds is written down then."""
        end = time.monotonic() + within
        for thread in self.threads:
            thread.join(timeout=max(0.0, end - time.monotonic()))
        return not any(thread.is_alive() for thread in self.threads)

    def request(self, source_id: int, accept_missing: bool = False) -> None:
        """Queues a source for a scan. Asking twice has no further effect."""
        with self.news:
            if accept_missing:
                self.accepted.add(source_id)
            if source_id not in self.to_list:
                self.to_list.append(source_id)
        self.wake()

    def is_busy(self) -> bool:
        return self.listing is not None or bool(self.to_list) or self.working > 0

    def other_picture(self, uid: str, look: str, large: bool) -> Path | None:
        """Another look of a dataset, or a large picture. Drawn now, unless there is one.
        One at a time, beside the scan."""
        file = (jobs.large_file if large else jobs.look_file)(self.thumbs, uid, look)
        with self.drawing:
            if file.is_file():
                return file
            job = jobs.find_drawing(self.catalogue, uid)
            if job is None or self.stopping.is_set():
                return None
            made = self._draw(job, replace(LARGE if large else Output(), look=look))
            if not made.image:
                return None
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(made.image)
        if look and not large:
            # Whoever looks at one of them will soon want another, and the points are ready now.
            Thread(target=self._draw_looks, args=(job,), name="looks", daemon=True).start()
        return file

    def _draw_looks(self, job: jobs.DrawJob) -> None:
        with self.drawing:
            if self.stopping.is_set():
                return
            for look, image in self._draw(job, Output(look="*")).looks.items():
                file = jobs.look_file(self.thumbs, job.uid, look)
                if not file.is_file():
                    file.write_bytes(image)

    def _draw(self, job: jobs.DrawJob, output: Output) -> Drawing:
        self.last_drawing = time.monotonic()
        return self.viewer.picture(job, output)

    def export_picture(self, uid: str, output: Output) -> Drawing | None:
        """Draws a picture for the user to keep. None when the file is not available now."""
        with self.drawing:
            job = jobs.find_drawing(self.catalogue, uid)
            if job is None or self.stopping.is_set():
                return None
            return self._draw(job, output)

    def draft_picture(self, uid: str, output: Output) -> Drawing | None:
        """Nearly the same, made at once from the small preview. Does not open the file."""
        job = jobs.find_drawing(self.catalogue, uid)
        file = jobs.look_file(self.thumbs, uid, output.look)
        if output.look and not file.is_file():
            self.other_picture(uid, output.look, large=False)
        if job is None or not file.is_file():
            return None
        with self.catalogue.read() as db:
            row = db.execute(
                "SELECT corners FROM preview WHERE dataset_id = ?", (job.dataset_id,)
            ).fetchone()
        corners = json.loads(row["corners"]) if row and row["corners"] else None
        if output.look in ("side", "above"):
            corners = None  # they belong to the ordinary view
        needs_place = output.layout and (output.layout.scale_bar or output.layout.north_arrow)
        if needs_place and job.crs and not corners:
            return self.export_picture(uid, output)  # too large for a flat map, so look again
        native = from_globe(corners, job.crs) if corners and job.crs else []
        with Image.open(file) as small:
            return Drawing(encode(small.convert("RGBA"), output, native, job.crs))

    def ask_table(self, uid: str, **question: Any) -> dict[str, Any] | None:
        """Asks about the attribute table of a dataset. None when it is not available now."""
        job = jobs.find_dataset(self.catalogue, uid)
        if job is None or self.stopping.is_set():
            return None
        if job.kind not in ("vector", "table", "cad"):
            return {"status": "unreadable", "problem": "This dataset has no attribute table."}
        task = {
            "path": str(job.path), "format": job.format, "layer": job.layer, "crs": job.crs,
            **question,
        }  # fmt: skip
        root = job.root
        if is_service(root):
            try:
                there = layers.table_task(self.online, task, self.lookers.ask_next)
            except client.Unanswered as error:
                return {"status": "unreadable", "problem": str(error)}
            if there is None:
                return {"status": "read", **layers.NOTHING}
            task, root = there, ""
        with self.looking:
            if self.letting_go:
                self.letting_go.cancel()
            try:
                answer = self.browser.reader(root).ask(task)
                if task.get("is_part"):  # the service has more than was fetched
                    answer["partial"] = True
                return answer
            finally:
                # An open file cannot be renamed or deleted in Explorer, so do not keep it long.
                self.letting_go = Timer(LET_GO, self._let_go)
                self.letting_go.daemon = True
                self.letting_go.start()

    def read_area(self, file: Path) -> dict[str, Any]:
        """The outline of what is in a small file that somebody handed over."""
        with self.looking:
            return self.browser.local.ask({"do": "area", "path": str(file)})

    def _let_go(self) -> None:
        with self.looking:
            self.browser.close()

    def is_listing(self, source_id: int) -> bool:
        return source_id in self.being_listed()

    def being_listed(self) -> frozenset[int | None]:
        """Sources that are listed now or wait for it."""
        with self.news:  # or one could be between the two
            return frozenset({self.listing, *self.to_list})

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
                accept = self.listing in self.accepted
                self.accepted.discard(self.listing)
                scan.list_and_queue(self.catalogue, self.listing, accept, self.stopping)
            except scan.Interrupted:
                log.info("Listing source %s was interrupted", self.listing)
            except Exception:  # one source must not end the crawler
                log.exception("Listing source %s failed", self.listing)
            self.listing = None
            self.wake()

    def _watch(self) -> None:
        """Starts scans that are due, and notices drives that come and go."""
        try:
            self._sweep()
        except Exception:  # the next start tries again
            log.exception("Clearing away old pictures failed")
        while not self.stopping.wait(WATCH):
            try:
                self.look_around(datetime.now().astimezone())
            except Exception:
                log.exception("Looking for due scans failed")

    def look_around(self, moment: datetime) -> None:
        with self.catalogue.read() as db:
            rows = db.execute(
                """SELECT s.id, s.path, s.online, s.paused, s.schedule, s.drives,
                          max(r.started_at) AS last
                   FROM source s LEFT JOIN scan_run r
                     ON r.source_id = s.id AND r.outcome IS NOT 'interrupted'
                   GROUP BY s.id"""
            ).fetchall()
        self.looks += 1
        if time.monotonic() - self.last_drawing > LET_GO and self.drawing.acquire(blocking=False):
            try:
                self.viewer.close()  # a model or point cloud that it holds may fill a gigabyte
            finally:
                self.drawing.release()
        for row in rows:
            if row["paused"] or self.is_listing(row["id"]):
                continue
            root = Path(row["path"])
            if not has_files(row["path"]):
                if not row["online"]:
                    # A stranger's service is not asked every few minutes for days.
                    pause = SELDOM * 6 if is_service(row["path"]) else SELDOM
                    if self.looks % pause == 1:
                        self.request(row["id"])
                    continue
            elif not row["online"]:
                if scan.lost_its_drive(row["path"], row["drives"]):
                    continue
                if on_network(root) and self.looks % SELDOM != 1:
                    continue  # asking a share that does not answer takes long
                if has_content(root):  # a drive was plugged in, or the network is back
                    self.request(row["id"])
                continue
            # Asking a sleeping network drive every minute would keep it awake.
            elif scan.lost_its_drive(row["path"], row["drives"]) or (
                not on_network(root) and not Path(extended(root)).is_dir()
            ):
                with self.catalogue.write() as db:
                    db.execute("UPDATE source SET online = 0 WHERE id = ?", (row["id"],))
                continue
            last = datetime.fromisoformat(row["last"]) if row["last"] else None
            due = next_due(Schedule.model_validate_json(row["schedule"]), last, self.started)
            if due is not None and due <= moment:
                self.request(row["id"])

    def _sweep(self) -> None:
        """Removes pictures of datasets that are no longer in the catalogue."""
        begin = self.started.timestamp()
        for file in temporary_folder().glob("*"):  # left behind by readers that were ended
            with suppress(OSError):
                if file.is_file() and file.stat().st_mtime < begin - 86_400:
                    file.unlink()
        with self.catalogue.read() as db:
            known = {row[0] for row in db.execute("SELECT uid FROM dataset")}
        for file in self.thumbs.glob("*/*.webp"):
            # A newer one may belong to a dataset that was added after we asked.
            with suppress(OSError):  # another program looks at it
                if file.name.split(".")[0] not in known and file.stat().st_mtime < begin:
                    file.unlink()

    def _work(self, worker: jobs.Worker) -> None:
        had_work = False
        idle_since: float | None = None
        while not self.stopping.is_set() and not worker.leaving:
            seen = self.calls
            try:
                has_work = worker.step()
                self.working += has_work - had_work
                had_work = has_work
                if has_work:
                    idle_since = None
                    continue
                idle_since = idle_since or time.monotonic()
                if time.monotonic() - idle_since > LET_GO:
                    worker.close()  # what it read last may still fill much memory
                with self.catalogue.write() as db:
                    scan.close_finished_runs(db)
            except Exception:
                log.exception("A reader stopped unexpectedly")
            self._rest(seen)
        self.working -= had_work
        if worker.leaving:
            worker.close()
            with self.staffing:
                self.workers.remove(worker)
