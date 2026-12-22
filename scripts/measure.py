"""Times searches on an invented catalogue of 100,000 datasets, against the targets in SPEC.md.

python scripts/measure.py [NUMBER]     the catalogue is kept in build/measure and used again
"""

import json
import random
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import shapely

from geodacat.catalog import footprints, indexing
from geodacat.catalog.database import Catalogue
from geodacat.ids import new_uid, now

ROOT = Path(__file__).resolve().parents[1]
PORT = 8799
WORDS = (
    "Lisboa", "DTM", "Orthophoto", "Landcover", "Roads", "Parcels", "Rivers", "Geology", "Soil",
    "Temperature", "NDVI", "Sentinel2", "Landsat", "Buildings", "Trees", "Bathymetry", "Coastline",
    "Census", "Slope", "Vegetation",
)  # fmt: skip
KINDS = (("raster", "GeoTIFF"), ("raster", "JPEG 2000"), ("vector", "Shapefile"),
         ("vector", "GeoPackage"), ("pointcloud", "LAS point cloud"))  # fmt: skip
ROUNDS = 12
TARGET = 300.0  # milliseconds for 95 of 100 searches
MEMORY = 300.0  # MB when idle


def some_date(chance: random.Random) -> str:
    """As it stands in names: mostly years, also days, months and periods."""
    year, month, day = chance.randint(1990, 2025), chance.randint(1, 12), chance.randint(1, 28)
    return chance.choice(
        (f"{year}", f"{year}", f"{year}-{month:02d}-{day:02d}", f"{year}-{month:02d}",
         f"{year}-{year + chance.randint(1, 9)}")
    )  # fmt: skip


def some_moment(chance: random.Random) -> str:
    then = datetime(2005, 1, 1, tzinfo=UTC) + timedelta(minutes=chance.randint(0, 11_000_000))
    return then.isoformat()


def build(folder: Path, number: int) -> None:
    chance = random.Random(1)
    folder.mkdir(parents=True)
    catalogue = Catalogue(folder)
    with catalogue.write() as db:
        db.execute(
            "INSERT INTO source (id, uid, path, name, created_at) VALUES (1, ?, 'X:\\Data', "
            "'Invented', ?)",
            (new_uid(), now()),
        )
        db.execute("INSERT INTO folder VALUES (1, 1, NULL, '', '')")
        for i in range(2, 1002):
            name = f"{chance.choice(WORDS)} {i}"
            db.execute("INSERT INTO folder VALUES (?, 1, 1, ?, ?)", (i, name, name))
        names = dict(db.execute("SELECT id, name FROM folder").fetchall())
        for i in range(1, number + 1):
            kind, form = chance.choice(KINDS)
            name = f"{chance.choice(WORDS)}_{chance.choice(WORDS)}_{some_date(chance)}_{i}"
            home = chance.randint(2, 1001)
            db.execute(
                """INSERT INTO asset (id, uid, source_id, folder_id, path, name, format, members,
                                      size, modified_at, signature, state)
                   VALUES (?, ?, 1, ?, ?, ?, ?, '[]', ?, ?, '', 'current')""",
                (i, new_uid(), home, f"{names[home]}/{name}.x", f"{name}.x", form,
                 chance.randint(1000, 10**9), some_moment(chance)),
            )  # fmt: skip
            size = chance.choice((0.01, 0.05, 0.3, 1.1))
            x, y = chance.gauss(-8, 12), max(-80.0, min(80.0, chance.gauss(40, 12)))
            db.execute(
                """INSERT INTO dataset (id, uid, asset_id, layer, name, kind, format, crs_code,
                                        placement, position, pixel_size, facts)
                   VALUES (?, ?, ?, '', ?, ?, ?, ?, 'placed', 'located', ?, '{}')""",
                (i, new_uid(), i, name, kind, form, chance.choice(("EPSG:3763", "EPSG:32629")),
                 chance.choice((0.25, 10, 30, None))),
            )  # fmt: skip
            # Corners cut, so that most footprints need the exact test.
            shape = shapely.Point(x, y).buffer(size, quad_segs=2)
            footprints.store(db, i, shape)
    while True:
        with catalogue.write() as db:
            if indexing.index_waiting(db, 2000) == 0:
                break
    catalogue.close()


def ask(address: str, body: Any = None) -> tuple[Any, float]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/api/{address}",
        None if body is None else json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=60) as answer:
        content = answer.read()
    return json.loads(content), (time.perf_counter() - started) * 1000


def questions(chance: random.Random) -> dict[str, tuple[str, dict[str, Any]]]:
    """Different every time, because the server remembers what it was asked before."""
    x, y = chance.uniform(-20, 5), chance.uniform(30, 50)
    box = {"type": "box", "west": x, "south": y, "east": x + 3, "north": y + 2}
    corners = [[x, y], [x + 4, y + 1], [x + 2, y + 4]]
    word, other = chance.sample(WORDS, 2)
    first = {"facets": True, "limit": 100}
    day = f"{chance.randint(1990, 2020)}-{chance.randint(1, 12):02d}-15"
    days = {"day_from": day, "day_to": f"{int(day[:4]) + 2}{day[4:]}"}
    which = {"date_of": chance.choice(("data", "file"))}
    return {
        "words": ("search", {**first, "sort": "best", "query": {"text": f"{word} {other[:4]}"}}),
        "rectangle": ("search", {**first, "sort": "best", "query": {"area": box}}),
        "polygon and word": (
            "search",
            {**first, "sort": "best",
             "query": {"text": word, "area": {"type": "polygon", "points": corners}}},
        ),
        "filters": (
            "search",
            {**first, "sort": "size",
             "query": {"choices": {"kind": ["raster"], "year_from": chance.randint(1990, 2020)}}},
        ),
        "days": ("search", {**first, "sort": "acquired", "query": {"choices": {**days, **which}}}),
        "calendar": ("search/days", {"query": {"text": word}, "month": day[:7]}),
        "overview": ("search/overview", {"query": {"text": word}}),
        "map": (
            "search/map",
            {"query": {"text": word}, "view": [x - 10, y - 8, x + 10, y + 8], "width": 1200},
        ),
    }  # fmt: skip


def memory(process_id: int) -> float:
    line = subprocess.run(
        ("tasklist", "/FI", f"PID eq {process_id}", "/FO", "CSV", "/NH"),
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    return int("".join(c for c in line.split('","')[-1] if c.isdigit())) / 1024


def main() -> int:
    number = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
    folder = ROOT / "build" / "measure" / f"{number}-dated"
    if not (folder / "complete").exists():
        shutil.rmtree(folder, ignore_errors=True)
        started = time.monotonic()
        build(folder, number)
        (folder / "complete").touch()
        print(f"Made {number:,} datasets in {time.monotonic() - started:.0f} s")
    server = subprocess.Popen(
        (sys.executable, "-m", "geodacat", "serve", "--port", str(PORT), "--data-dir", str(folder)),
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(200):
            try:
                health, _ = ask("health")
                break
            except OSError:
                time.sleep(0.1)
        _, first = ask("search", {"query": {}, "facets": True})
        print(f"First search after the start: {first:.0f} ms")
        chance = random.Random(2)
        times: dict[str, list[float]] = {}
        for _ in range(ROUNDS):
            for name, (address, body) in questions(chance).items():
                times.setdefault(name, []).append(ask(address, body)[1])
        for name, found in times.items():
            print(f"{name:18} median {statistics.median(found):5.0f} ms, slowest {max(found):5.0f}")
        everything = sorted(value for found in times.values() for value in found)
        most = everything[int(len(everything) * 0.95) - 1]
        used = memory(health["process_id"])
        print(f"95 of 100 searches within {most:.0f} ms (target {TARGET:.0f})")
        print(f"Memory of the server: {used:.0f} MB (target {MEMORY:.0f})")
        return 0 if most <= TARGET and used <= MEMORY else 1
    finally:
        server.terminate()


if __name__ == "__main__":
    sys.exit(main())
