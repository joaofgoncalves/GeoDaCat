"""The only remote endpoints used for print. No addresses from documents or redirects."""

import http.client
import math
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore, Lock
from urllib.parse import urlsplit

from pyproj import Transformer

from geodacat import __version__, updates
from geodacat.composer.frames import Frame


@dataclass(frozen=True)
class Source:
    url: str
    credit: str
    zoom: int = 14


STREETS = Source(
    "https://tiles.openfreemap.org/planet/latest/{z}/{x}/{y}.pbf",
    "OpenFreeMap © OpenMapTiles, data © OpenStreetMap contributors (openstreetmap.org/copyright)",
)
SATELLITE = Source(
    "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2017_3857/default/g/{z}/{y}/{x}.jpg",
    "EOxCloudless https://cloudless.eox.at by EOX IT Services GmbH (Contains modified "
    "Copernicus Sentinel data 2017) · CC BY 4.0",
)
RELIEF = Source(
    "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
    "Terrain Tiles · Mapzen, USGS, NOAA, EU Copernicus and contributors",
    15,
)
OUTLINE = Source("", "Natural Earth")
SOURCES = {
    "streets": STREETS,
    "grey": STREETS,
    "dark": STREETS,
    "satellite": SATELLITE,
    "relief": RELIEF,
    "outline": OUTLINE,
}
TERRAIN_NOTES = (
    "Terrain Tiles · ArcticDEM from DigitalGlobe imagery, NSF awards 1043681, 1559691, 1542736. "
    "© Commonwealth of Australia (Geoscience Australia) 2017. © offene Daten "
    "Österreichs, DGM Österreich. "
    "Contains information licensed under the Open Government Licence - Canada. EU-DEM "
    "produced using "
    "Copernicus data and information funded by the European Union. NOAA ETOPO1. INEGI "
    "Continental relief 2016. "
    "© Crown copyright 2011 Land Information New Zealand and the New Zealand "
    "Government, all rights reserved. "
    "© Kartverket. © Environment Agency copyright and/or database right 2015, all rights reserved. "
    "3DEP, GMTED2010 and SRTM courtesy of USGS. "
    "https://github.com/tilezen/joerd/blob/master/docs/attribution.md"
)
AGENT = f"GeoDaCat/{__version__}" + (
    f" (+https://github.com/{updates.REPOSITORY})" if updates.REPOSITORY else ""
)
PARALLEL = BoundedSemaphore(4)
MAX_TILES = 3000
MAX_BYTES = 50_000_000
CACHE = 500_000_000
WEEK = 7 * 86400
EDGE = 20037508.342789244
Tile = tuple[int, int, int]


def coverage(frame: Frame, source: Source, count: int, dpi: float) -> list[Tile]:
    """A complete rectangle at one zoom, coarsened before requesting anything."""
    west, south, east, north = Transformer.from_crs(
        frame.crs, 3857, always_xy=True
    ).transform_bounds(*frame.bounds, densify_pts=41)
    if (
        not all(map(math.isfinite, (west, south, east, north)))
        or count < 1
        or south >= EDGE
        or north <= -EDGE
    ):
        return []
    if east < west:
        west, east = -EDGE, EDGE
    target = 256 * 25.4 / (min(dpi, 160) if source == STREETS else dpi)
    zoom = math.ceil(math.log2(max(1, 2 * EDGE * frame.width / (target * max(1e-8, east - west)))))
    for z in range(min(zoom, source.zoom), -1, -1):
        n = 1 << z

        def index(value: float, n: int = n) -> int:
            return min(n - 1, max(0, math.floor((value + EDGE) / (2 * EDGE) * n)))

        xs = range(index(west), index(east) + 1)
        ys = range(index(-north), index(-south) + 1)
        if len(xs) * len(ys) <= count:
            return [(z, x, y) for y in ys for x in xs]
    return []


def request(url: str, limit: int) -> tuple[bytes, int]:
    address = urlsplit(url)
    connection = http.client.HTTPSConnection(address.netloc, timeout=4)
    try:
        connection.request(
            "GET", address.path, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"}
        )
        response = connection.getresponse()
        if response.status not in (200, 204):
            raise OSError("Tile unavailable")
        if response.length is not None and response.length > limit:
            raise OSError("Tile too large")
        age = re.search(r"max-age=(\d+)", response.getheader("Cache-Control") or "")
        data = response.read(limit)
        if len(data) == limit and response.length != 0:
            raise OSError("Tile limit reached")
        return data, int(age[1][:10]) if age else WEEK
    finally:
        connection.close()


_cache_lock = Lock()


class Download:
    """One budget per drawing, shared by every map in an export."""

    def __init__(self, home: Path, online: bool = False, needed: Callable[[], bool] = lambda: True):
        self.cache = home / "map-tiles.sqlite"
        self.remaining = MAX_TILES
        self.bytes = MAX_BYTES
        self.online = online
        self.needed = needed
        self.until = time.monotonic() + 90
        self.failed = False

    def tiles(self, source: Source, frame: Frame, dpi: float) -> dict[Tile, bytes]:
        if not source.url:
            return {}
        keys = coverage(frame, source, min(self.remaining, 100 if source == STREETS else 256), dpi)
        if not keys:
            return {}
        self.remaining -= len(keys)
        try:
            with closing(sqlite3.connect(self.cache)) as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS tile(url TEXT PRIMARY KEY, expires "
                    "INTEGER, data BLOB)"
                )
                result = {}
                for z, x, y in keys:
                    if not self.needed():
                        return {}
                    url = source.url.format(z=z, x=x, y=y)
                    value = self.get(db, url)
                    if value is None:
                        return {}
                    result[z, x, y] = value
                return result
        except (sqlite3.Error, OSError, http.client.HTTPException):
            self.failed = True
            return {}

    def get(self, db: sqlite3.Connection, url: str) -> bytes | None:
        now = int(time.time())
        row = db.execute("SELECT expires,data FROM tile WHERE url=?", (url,)).fetchone()
        if row and row[0] > now:
            return bytes(row[1])
        if not self.online or self.failed or self.bytes <= 0 or time.monotonic() > self.until:
            return bytes(row[1]) if row else None
        try:
            with PARALLEL:
                data, age = request(url, min(self.bytes, 4_000_000))
        except (OSError, http.client.HTTPException):
            self.failed = True
            return bytes(row[1]) if row else None
        self.bytes -= len(data)
        with _cache_lock, db:
            db.execute(f"PRAGMA max_page_count={CACHE // 4096}")
            if self.cache.stat().st_size > CACHE - 8_000_000:
                db.execute("DELETE FROM tile WHERE expires<=?", (now,))
            if (
                self.cache.stat().st_size + len(data) + 16384 < CACHE
                or db.execute("PRAGMA freelist_count").fetchone()[0] * 4096 > len(data) + 16384
            ):
                db.execute(
                    "INSERT OR REPLACE INTO tile VALUES(?,?,?)", (url, now + max(WEEK, age), data)
                )
        return data
