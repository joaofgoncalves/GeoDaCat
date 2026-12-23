"""What the API functions work with: one catalogue and one crawler per server."""

import logging
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock, RLock, Thread
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from starlette.types import ASGIApp

from geodacat import place
from geodacat.backup import erasing, moving
from geodacat.backup.fitness import FILE, UNFINISHED
from geodacat.backup.service import BUSY, Backups
from geodacat.catalog.database import Away, Catalogue, CatalogueError, Damaged
from geodacat.composer.export import Exports
from geodacat.composer.service import Layers
from geodacat.config import Settings
from geodacat.crawl import jobs
from geodacat.crawl.service import Crawler
from geodacat.errors import Refused
from geodacat.export.orders import Orders
from geodacat.network.service import Network
from geodacat.repair.service import Repairs
from geodacat.search.engine import Engine
from geodacat.updates import Updates

log = logging.getLogger(__name__)
WATCH = 5.0  # seconds between looks at a drive that can be unplugged
PATIENCE = 60  # seconds for a scan to end that waits for a drive
WAITING = "GeoDaCat goes on by itself as soon as it is back."
STILL_WORKING = (
    "A scan is still waiting for a drive or a server that does not answer. Nothing was moved. "
    "Please try again in a few minutes."
)


@dataclass
class Services:
    settings: Settings
    catalogue: Catalogue | None = None
    crawler: Crawler | None = None
    engine: Engine | None = None
    network: Network | None = None
    backups: Backups | None = None
    repairs: Repairs | None = None
    updates: Updates | None = None
    orders: Orders | None = None
    layers: Layers | None = None
    exports: Exports | None = None
    problem: str | None = None
    is_damaged: bool = False  # so that only a backup helps
    is_away: bool = False  # it was moved, and its drive may be unplugged
    folder: Path | None = None  # of the catalogue, as far as anybody knows
    left: list[str] = field(default_factory=list)  # of the old one, after a move
    progress: moving.Progress | None = None  # of the last move
    beginning: Lock = field(default_factory=Lock)
    changing: RLock = field(default_factory=RLock)  # held while a catalogue is opened or left
    stopping: Event = field(default_factory=Event)
    watcher: Thread | None = None

    def start(self, app: ASGIApp, restored: bool = False, may_begin: bool = False) -> None:
        """A catalogue that cannot be opened is shown in the interface, not a crash. One that was
        moved is never made anew without `may_begin`: its drive may be unplugged."""
        with self.changing:
            self._start(app, restored, may_begin)

    def _start(self, app: ASGIApp, restored: bool, may_begin: bool) -> None:
        home = self.settings.data_dir
        self.catalogue = None
        try:
            self.folder = place.folder_of(home)
            is_at_home = self.folder == home
            if not is_at_home:
                self._watch_place(app)
            self.catalogue = Catalogue(self.folder, may_begin=may_begin or is_at_home)
        except (CatalogueError, place.Unreadable) as error:
            self.problem, self.is_damaged = str(error), isinstance(error, Damaged)
            self.is_away = isinstance(error, Away | place.Unreadable)
            if isinstance(error, place.Unreadable):
                self.folder = None
            if isinstance(error, Away):
                self.problem += f" {WAITING}"
            log.error("The catalogue cannot be opened: %s", error)
            return
        try:
            (self.folder / UNFINISHED).unlink(missing_ok=True)
            self.left, has_moved = moving.finish(home, self.folder)
            restored = restored or has_moved  # the newest previews are not kept as carefully
        except Exception:
            log.exception("The old catalogue could not be removed")
        try:
            erasing.finish(self.catalogue)  # when the program ended in the middle of it
        except Exception:
            log.exception("What is left of an erased catalogue could not be removed")
        self.resume(restored)
        self.network = Network(app, self.settings.port)
        self.network.start(self.catalogue)
        self.backups = Backups(self.catalogue, self.folder)
        self.backups.start()
        self.updates = Updates(self.catalogue)
        self.updates.start()
        self.problem, self.is_damaged, self.is_away = None, False, False

    # ---------- a catalogue that lies elsewhere (ADR 24) ----------

    def _watch_place(self, app: ASGIApp) -> None:
        if self.watcher is None:
            self.watcher = Thread(
                target=self._look_at_place, args=(app,), name="place", daemon=True
            )
            self.watcher.start()

    def _look_at_place(self, app: ASGIApp) -> None:
        """Notices when the drive goes and when it is back. Ends when the catalogue lies in the
        usual folder again."""
        while not self.stopping.wait(WATCH):
            folder = self.folder
            # Asked without holding anybody up, because a dying drive may take its time.
            is_there = folder is not None and (folder / FILE).is_file()
            with self.changing:
                if self.folder is None or self.folder == self.settings.data_dir:
                    self.watcher = None
                    return
                if folder is None or self.folder != folder or self.stopping.is_set():
                    continue
                try:
                    if self.is_away and is_there:
                        log.info("The catalogue in %s is back", folder)
                        self._start(app, restored=False, may_begin=False)
                    elif self.catalogue and not is_there and not (folder / FILE).is_file():
                        self._lose(folder)
                except Exception:  # it goes on looking
                    log.exception("Opening or leaving the catalogue failed")

    def _lose(self, folder: Path) -> None:
        """Nothing can be saved any more. SQLite puts right what was cut off when it is back."""
        log.error("The catalogue in %s has gone", folder)
        self.problem = (
            f"The catalogue lies in {folder}, which cannot be reached any more. {WAITING}"
        )
        self.is_away = True
        self.leave(as_it_is=True)

    def leave(self, as_it_is: bool = False) -> None:
        """Ends everything, also when some of it fails."""
        catalogue = self.catalogue
        parts = (self.updates, self.network, self.backups)
        self.catalogue = self.network = self.backups = self.updates = None
        steps: list[Callable[[], object]] = [part.stop for part in parts if part]
        steps.append(self.pause)
        if catalogue:
            steps.append(lambda: catalogue.close(as_it_is))
        for step in steps:
            try:
                step()
            except (sqlite3.Error, OSError, Refused):
                log.exception("The catalogue could not be left in good order")

    @contextmanager
    def _only_one(self) -> Iterator[None]:
        """Restoring, erasing and moving keep each other out, and nobody has to wait."""
        backups = self.backups
        if backups is None:
            yield
        elif backups.restoring.acquire(blocking=False):
            try:
                yield
            finally:
                backups.restoring.release()
        else:
            raise Refused(BUSY)

    def begin(self, how: moving.How, work: Callable[[moving.Progress], None]) -> None:
        """Moves in the background. It can take longer than a browser waits for an answer."""
        progress = moving.Progress(how)

        def run() -> None:
            try:
                work(progress)
            except Refused as error:
                progress.problem = str(error)
            except Exception as error:
                log.exception("Moving the catalogue failed")
                progress.problem = f"The catalogue could not be moved: {error}"
            finally:
                progress.is_over = True

        with self.beginning:
            if self.progress and not self.progress.is_over:
                raise Refused(BUSY)
            self.progress = progress
        Thread(target=run, name="move", daemon=True).start()

    def _go_on(self, catalogue: Catalogue | None) -> None:
        """After a fault. The drive may have gone meanwhile, which the watcher finds out."""
        if catalogue is None or catalogue.is_closed:
            return
        try:
            self.resume()
        except (sqlite3.Error, OSError):
            log.exception("The catalogue does not answer")

    def move(self, app: ASGIApp, new: Path, progress: moving.Progress) -> None:
        """Moves the catalogue to a folder that was found fit."""
        home = self.settings.data_dir
        with self.changing:
            catalogue, backups, old = self.catalogue, self.backups, self.folder
            if catalogue is None or backups is None or old is None:
                raise Refused(self.problem or BUSY)
            with self._only_one():
                try:
                    if not self.pause(PATIENCE):
                        raise Refused(STILL_WORKING)
                    progress.step()
                    with backups.working, catalogue.alone(is_long=True) as db:
                        moving.move(db, home, old, new, progress)
                        progress.stage = "opening"
                        catalogue.close(as_it_is=True)  # it must stay as it was copied
                except BaseException as error:
                    self._go_on(catalogue)
                    if isinstance(error, OSError | sqlite3.Error):
                        log.exception("Moving the catalogue to %s failed", new)
                        raise Refused(
                            f"The catalogue could not be moved: {error}. It is where it was."
                        ) from error
                    raise
            self.leave()
            self._start(app, restored=False, may_begin=False)
            if self.problem:
                problem = self.problem
                place.choose(home, old)
                moving.undo(new, old)  # nobody has written into it yet
                self._go_back(app, old, problem)
            log.info("The catalogue lies in %s now, no longer in %s", new, old)

    def use(self, app: ASGIApp, other: Path, progress: moving.Progress) -> None:
        """Works with another catalogue from now on. The present one stays where it is."""
        with self.changing:
            catalogue, backups, old = self.catalogue, self.backups, self.folder
            if catalogue is None and not self.is_away:
                raise Refused(self.problem or BUSY)
            with self._only_one():
                try:
                    if catalogue is None or backups is None:
                        moving.adopt(None, other)
                    else:
                        if not self.pause(PATIENCE):
                            raise Refused(STILL_WORKING)
                        with backups.working, catalogue.alone(is_long=True) as db:
                            progress.stage = "opening"
                            moving.adopt(db, other)
                    place.choose(self.settings.data_dir, other)
                except BaseException as error:
                    self._go_on(catalogue)
                    if isinstance(error, CatalogueError | OSError | sqlite3.Error):
                        raise Refused(f"This catalogue cannot be used: {error}") from error
                    raise
            self.leave()
            self._start(app, restored=False, may_begin=False)
            if self.problem:
                self._go_back(app, old, self.problem)
            log.info("The catalogue in %s is used now, no longer the one in %s", other, old)

    def _go_back(self, app: ASGIApp, old: Path | None, problem: str) -> None:
        if old is not None:
            place.choose(self.settings.data_dir, old)
        self._start(app, restored=False, may_begin=False)
        raise Refused(f"The catalogue could not be opened there: {problem}")

    def try_again(self, app: ASGIApp) -> None:
        with self.changing:
            if self.is_away:
                self._start(app, restored=False, may_begin=False)

    def begin_at_home(self, app: ASGIApp) -> None:
        """When the drive with the catalogue is lost. That catalogue stays as it is, and can be
        used again when it turns up."""
        with self.changing:
            if not self.is_away:
                raise Refused("The catalogue can be reached.")
            try:
                place.choose(self.settings.data_dir, self.settings.data_dir)
            except OSError as error:
                raise Refused(f"This is not possible: {error}") from error
            self._start(app, restored=False, may_begin=False)

    def keeps_changes_to_host(self) -> bool:
        return self.network is not None and self.network.settings.changes_from_host_only

    def pause(self, patience: float = 0) -> bool:
        """Ends everything that works on the catalogue by itself. It stays open. False when part
        of a scan has not ended after so many seconds."""
        has_ended = True
        if self.repairs:
            self.repairs.stop()
        if self.crawler:
            self.crawler.stop()
            has_ended = self.crawler.has_ended(patience)
        if self.orders:
            self.orders.stop()
        if self.layers:
            self.layers.stop()
        if self.exports:
            self.exports.stop()
        self.crawler = self.engine = self.repairs = self.orders = None
        self.layers = self.exports = None
        return has_ended

    def resume(self, restored: bool = False) -> None:
        """Begins anew, with nothing remembered from before."""
        assert self.catalogue
        thumbs = self.catalogue.path.parent / "thumbs"
        if restored:
            jobs.draw_lost_pictures(self.catalogue, thumbs)
        self.crawler = Crawler(self.catalogue, thumbs)
        self.crawler.start()
        self.engine = Engine(self.catalogue, self.crawler.is_busy)
        self.repairs = Repairs(self.catalogue)
        self.orders = Orders(self.catalogue)
        self.layers = Layers(self.catalogue, in_front=True)
        self.exports = Exports(self.catalogue)

    def stop(self) -> None:
        self.stopping.set()
        if self.progress:
            self.progress.cancelled.set()  # the catalogue stays where it is
        with self.changing:
            self.leave()


def services_of(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


Running = Annotated[Services, Depends(services_of)]


def needed[T](part: T | None, services: Services, otherwise: str) -> T:
    if part is None:
        raise HTTPException(503, services.problem or otherwise)
    return part


def open_catalogue(services: Running) -> Catalogue:
    return needed(services.catalogue, services, "The catalogue is not open yet.")


def running_crawler(services: Running) -> Crawler:
    return needed(services.crawler, services, "GeoDaCat is busy with the catalogue.")


def running_network(services: Running) -> Network:
    return needed(services.network, services, "The server has not finished starting.")


def running_backups(services: Running) -> Backups:
    return needed(services.backups, services, "The server has not finished starting.")


def running_repairs(services: Running) -> Repairs:
    return needed(services.repairs, services, "GeoDaCat is busy with the catalogue.")


def running_orders(services: Running) -> Orders:
    return needed(services.orders, services, "GeoDaCat is busy with the catalogue.")


def running_layers(services: Running) -> Layers:
    return needed(services.layers, services, "GeoDaCat is busy with the catalogue.")


def running_exports(services: Running) -> Exports:
    return needed(services.exports, services, "GeoDaCat is busy with the catalogue.")


def running_updates(services: Running) -> Updates:
    return needed(services.updates, services, "The server has not finished starting.")


def running_engine(services: Running) -> Engine:
    return needed(services.engine, services, "GeoDaCat is busy with the catalogue.")


RunningNetwork = Annotated[Network, Depends(running_network)]
RunningBackups = Annotated[Backups, Depends(running_backups)]
RunningOrders = Annotated[Orders, Depends(running_orders)]
RunningLayers = Annotated[Layers, Depends(running_layers)]
RunningExports = Annotated[Exports, Depends(running_exports)]
RunningUpdates = Annotated[Updates, Depends(running_updates)]
RunningRepairs = Annotated[Repairs, Depends(running_repairs)]
SearchEngine = Annotated[Engine, Depends(running_engine)]
OpenCatalogue = Annotated[Catalogue, Depends(open_catalogue)]
RunningCrawler = Annotated[Crawler, Depends(running_crawler)]
