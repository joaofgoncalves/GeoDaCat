"""What the API functions work with: one catalogue and one crawler per server."""

import logging
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from starlette.types import ASGIApp

from geodacat.catalog.database import Catalogue, CatalogueError
from geodacat.config import Settings
from geodacat.crawl.service import Crawler
from geodacat.network.service import Network
from geodacat.search.engine import Engine

log = logging.getLogger(__name__)


@dataclass
class Services:
    settings: Settings
    catalogue: Catalogue | None = None
    crawler: Crawler | None = None
    engine: Engine | None = None
    network: Network | None = None
    problem: str | None = None

    def start(self, app: ASGIApp) -> None:
        """A catalogue that cannot be opened is shown in the interface, not a crash."""
        try:
            self.catalogue = Catalogue(self.settings.data_dir)
        except CatalogueError as error:
            self.problem = str(error)
            log.error("The catalogue cannot be opened: %s", error)
            return
        self.crawler = Crawler(self.catalogue, self.settings.thumbs)
        self.crawler.start()
        self.engine = Engine(self.catalogue, self.crawler.is_busy)
        self.network = Network(app, self.settings.port)
        self.network.start(self.catalogue)

    def keeps_changes_to_host(self) -> bool:
        return self.network is not None and self.network.settings.changes_from_host_only

    def stop(self) -> None:
        if self.network:
            self.network.stop()
        if self.crawler:
            self.crawler.stop()
        if self.catalogue:
            self.catalogue.close()


def open_catalogue(request: Request) -> Catalogue:
    services: Services = request.app.state.services
    if services.catalogue is None:
        raise HTTPException(503, services.problem or "The catalogue is not open yet.")
    return services.catalogue


def running_crawler(request: Request) -> Crawler:
    services: Services = request.app.state.services
    if services.crawler is None:
        raise HTTPException(503, services.problem or "The crawler is not running yet.")
    return services.crawler


def running_network(request: Request) -> Network:
    services: Services = request.app.state.services
    if services.network is None:
        raise HTTPException(503, services.problem or "The server has not finished starting.")
    return services.network


RunningNetwork = Annotated[Network, Depends(running_network)]
OpenCatalogue = Annotated[Catalogue, Depends(open_catalogue)]
RunningCrawler = Annotated[Crawler, Depends(running_crawler)]
