"""What the API functions work with: one catalogue and one crawler per server."""

import logging
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from starlette.types import ASGIApp

from geodacat.backup import erasing
from geodacat.backup.service import Backups
from geodacat.catalog.database import Catalogue, CatalogueError, Damaged
from geodacat.composer.export import Exports
from geodacat.composer.service import Layers
from geodacat.config import Settings
from geodacat.crawl import jobs
from geodacat.crawl.service import Crawler
from geodacat.export.orders import Orders
from geodacat.network.service import Network
from geodacat.repair.service import Repairs
from geodacat.search.engine import Engine
from geodacat.updates import Updates

log = logging.getLogger(__name__)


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

    def start(self, app: ASGIApp, restored: bool = False) -> None:
        """A catalogue that cannot be opened is shown in the interface, not a crash."""
        try:
            self.catalogue = Catalogue(self.settings.data_dir)
            self.problem, self.is_damaged = None, False
        except CatalogueError as error:
            self.problem, self.is_damaged = str(error), isinstance(error, Damaged)
            log.error("The catalogue cannot be opened: %s", error)
            return
        try:
            erasing.finish(self.catalogue)  # when the program ended in the middle of it
        except Exception:
            log.exception("What is left of an erased catalogue could not be removed")
        self.resume(restored)
        self.network = Network(app, self.settings.port)
        self.network.start(self.catalogue)
        self.backups = Backups(self.catalogue, self.settings.data_dir)
        self.backups.start()
        self.updates = Updates(self.catalogue)
        self.updates.start()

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
        if restored:
            jobs.draw_lost_pictures(self.catalogue, self.settings.thumbs)
        self.crawler = Crawler(self.catalogue, self.settings.thumbs)
        self.crawler.start()
        self.engine = Engine(self.catalogue, self.crawler.is_busy)
        self.repairs = Repairs(self.catalogue)
        self.orders = Orders(self.catalogue)
        self.layers = Layers(self.catalogue)
        self.exports = Exports(self.catalogue)

    def stop(self) -> None:
        if self.updates:
            self.updates.stop()
        if self.network:
            self.network.stop()
        if self.backups:
            self.backups.stop()
        self.pause()
        if self.catalogue:
            self.catalogue.close()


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
