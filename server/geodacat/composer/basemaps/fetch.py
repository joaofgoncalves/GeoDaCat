"""All backgrounds, with their addresses, terms and credits, for finished maps and for the map of
the catalogue (ADR 16). No addresses from documents, and no redirects."""

import http.client
import math
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore, Lock, Thread, local
from urllib.parse import urlsplit

from pyproj import Transformer

from geodacat import __version__
from geodacat.composer.frames import Frame


@dataclass(frozen=True)
class Source:
    url: str
    credit: str
    zoom: int = 14  # the last one that is there
    size: int = 256  # pixels of a tile
    link: str = ""  # where the terms stand


STREETS = Source(
    "https://tiles.openfreemap.org/planet/latest/{z}/{x}/{y}.pbf",
    "OpenFreeMap © OpenMapTiles, data © OpenStreetMap contributors (openstreetmap.org/copyright)",
    link="https://openfreemap.org/tos/",
)
STYLES = {  # for the screen, by theme: light, dark
    "quiet": ("https://tiles.openfreemap.org/styles/positron",
              "https://tiles.openfreemap.org/styles/dark"),
    "streets": ("https://tiles.openfreemap.org/styles/liberty",
                "https://tiles.openfreemap.org/styles/liberty"),
}  # fmt: skip
SATELLITE = Source(
    "https://tiles.mapterhorn.com/imagery/{z}/{x}/{y}.webp",
    "© Mapterhorn (mapterhorn.com/attribution), contains modified Copernicus Sentinel data · "
    "NASA Earth Observatory",
    zoom=13,
    size=512,
    link="https://mapterhorn.com/faq/",
)
SATELLITE_2016 = Source(
    "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg",
    "EOxCloudless https://cloudless.eox.at by EOX IT Services GmbH (Contains modified "
    "Copernicus Sentinel data 2016 & 2017) · CC BY 4.0",
    link="https://cloudless.eox.at/license-non-commercial",
)
GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
MARBLE = Source(
    GIBS + "BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpg",
    "Blue Marble · NASA Earth Observatory, NASA GIBS",
    zoom=8,
    link="https://science.data.nasa.gov/about/license",
)
NIGHT = Source(
    GIBS + "VIIRS_Black_Marble/default/2016-01-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png",
    "Earth at night, 2016 · NASA Earth Observatory, NASA GIBS",
    zoom=8,
    link="https://science.data.nasa.gov/about/license",
)
RELIEF = Source(
    "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
    "Terrain Tiles · Mapzen, USGS, NOAA, EU Copernicus and contributors",
    zoom=15,
    link="https://github.com/tilezen/joerd/blob/master/docs/attribution.md",
)
OUTLINE = Source("", "Natural Earth")
SOURCES = {
    "streets": STREETS,
    "grey": STREETS,
    "dark": STREETS,
    "satellite": SATELLITE,
    "satellite-2016": SATELLITE_2016,
    "marble": MARBLE,
    "night": NIGHT,
    "relief": RELIEF,
    "outline": OUTLINE,
}
PICTURES = ("satellite", "satellite-2016", "marble", "night")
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
# Without the address of the project, which holds the name of a person's account (ADR 16).
AGENT = f"GeoDaCat/{__version__}"
PARALLEL = BoundedSemaphore(4)
MAX_TILES = 3000
MAX_BYTES = 50_000_000
LARGEST = 4_000_000  # bytes of one tile
TIMEOUT = 6.0  # seconds for one answer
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
    target = source.size * 25.4 / (min(dpi, 160) if source == STREETS else dpi)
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


_open = local()  # the connection of each thread, kept for the next tile of the same host


def request(url: str, limit: int) -> tuple[bytes, int]:
    address = urlsplit(url)
    known = getattr(_open, "connection", None)
    if known is not None and known.host == address.netloc:
        try:
            return answer(known, address.path, limit)
        except (ConnectionError, http.client.HTTPException):
            pass  # the service closed it in the meantime; a new one decides
    hang_up()
    _open.connection = http.client.HTTPSConnection(address.netloc, timeout=TIMEOUT)
    return answer(_open.connection, address.path, limit)


def answer(connection: http.client.HTTPConnection, path: str, limit: int) -> tuple[bytes, int]:
    try:
        connection.request("GET", path, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"})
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
    except BaseException:
        connection.close()  # what is left of the answer would be taken for the next one
        raise


def hang_up() -> None:
    connection = getattr(_open, "connection", None)
    if connection is not None:
        connection.close()
        _open.connection = None


_cache_lock = Lock()
TILES = "map-tiles.sqlite"


def forget_tiles(home: Path) -> None:
    """They tell which places somebody has made maps of."""
    with suppress(OSError):  # a map is being drawn. They are only pictures from the internet.
        (home / TILES).unlink(missing_ok=True)


class Download:
    """One budget per drawing, shared by every map in an export."""

    def __init__(self, home: Path, online: bool = False, needed: Callable[[], bool] = lambda: True):
        self.cache = home / TILES
        self.remaining = MAX_TILES
        self.bytes = MAX_BYTES
        self.online = online
        self.needed = needed
        self.until = time.monotonic() + 90
        self.failed = False

    def tiles(self, source: Source, frame: Frame, dpi: float) -> dict[Tile, bytes]:
        """All tiles of a frame, or none: a basemap with holes would be taken for data."""
        if not source.url:
            return {}
        most = 100 if source == STREETS else 256 * 256**2 // source.size**2
        keys = coverage(frame, source, min(self.remaining, most), dpi)
        if not keys or not self.needed():
            return {}
        self.remaining -= len(keys)
        urls = {key: source.url.format(z=key[0], x=key[1], y=key[2]) for key in keys}
        try:
            with closing(sqlite3.connect(self.cache, timeout=20)) as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS tile(url TEXT PRIMARY KEY, expires "
                    "INTEGER, data BLOB)"
                )
                now = int(time.time())
                known: dict[Tile, bytes] = {}
                old: dict[Tile, bytes] = {}
                for key, url in urls.items():
                    row = db.execute("SELECT expires,data FROM tile WHERE url=?", (url,)).fetchone()
                    if row:
                        (known if row[0] > now else old)[key] = bytes(row[1])
                missing = {key: url for key, url in urls.items() if key not in known}
                fresh = self.fetch(missing) if missing and self.online else {}
                keep(db, self.cache, [(urls[key], *found) for key, found in fresh.items()])
        except (sqlite3.Error, OSError):
            self.failed = True
            return {}
        # An outdated tile is better than none while the service does not answer.
        found = {**old, **known, **{key: data for key, (data, _) in fresh.items()}}
        return {key: found[key] for key in keys} if all(key in found for key in keys) else {}

    def fetch(self, missing: dict[Tile, str]) -> dict[Tile, tuple[bytes, int]]:
        """Four at a time, as the terms of the services allow. Ends at the first failure."""
        waiting = iter(missing.items())
        found: dict[Tile, tuple[bytes, int]] = {}
        lock = Lock()

        def work() -> None:
            try:
                while not self.failed and self.needed() and time.monotonic() < self.until:
                    with lock:
                        key, url = next(waiting, (None, ""))
                        limit = min(self.bytes, LARGEST)
                    if key is None:
                        return
                    if limit <= 0:
                        self.failed = True
                        return
                    with PARALLEL:
                        data, age = request(url, limit)
                    with lock:
                        self.bytes -= len(data)
                        found[key] = data, age
            except (OSError, http.client.HTTPException):
                self.failed = True
            finally:
                hang_up()

        workers = [Thread(target=work, daemon=True) for _ in range(min(4, len(missing)))]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        return found


def keep(db: sqlite3.Connection, file: Path, tiles: list[tuple[str, bytes, int]]) -> None:
    """Stores tiles for at least a week. A full cache lets go of what expired, then of the
    oldest fifth."""
    if not tiles:
        return
    size = sum(len(data) for _, data, _ in tiles)
    now = int(time.time())
    with _cache_lock, db:
        if room(db, file) < size + 16384:
            db.execute("DELETE FROM tile WHERE expires<=?", (now,))
        while room(db, file) < size + 16384:
            gone = db.execute(
                "DELETE FROM tile WHERE rowid IN (SELECT rowid FROM tile ORDER BY rowid "
                "LIMIT (SELECT count(*) / 5 + 1 FROM tile))"
            )
            if gone.rowcount == 0:
                break
        if room(db, file) >= size + 16384:
            db.executemany(
                "INSERT OR REPLACE INTO tile VALUES(?,?,?)",
                [(url, now + max(WEEK, age), data) for url, data, age in tiles],
            )


def room(db: sqlite3.Connection, file: Path) -> int:
    """Bytes that still fit: up to the limit, and inside the file what was deleted."""
    free: int = db.execute("PRAGMA freelist_count").fetchone()[0]
    page: int = db.execute("PRAGMA page_size").fetchone()[0]
    return CACHE - file.stat().st_size + free * page
