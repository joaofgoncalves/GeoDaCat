"""Times drawing and exporting a map against the targets in docs/plan/M15.md, in about a minute.

python scripts/measure_maps.py     the invented data is kept in build/measure/maps and used again

Five layers of the size of the demo data, then two large ones: an image of 16,000 x 16,000 pixels
without overviews, and 200,000 shapes.
"""

import contextlib
import itertools
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import measure
import numpy as np
import psutil
from osgeo import gdal, ogr, osr

gdal.UseExceptions()
ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "build" / "measure" / "maps"
WEST, NORTH = -98_000.0, -88_000.0  # EPSG:3763, as in demo_data.py
LAYERS = ("Trees", "Roads", "Parcels", "DTM_25m_2021", "Orthophoto_2023")
GROUPS = {"Five layers": LAYERS, "Two large layers": ("Large_shapes", "Large_image")}
# Milliseconds after another colour, after moving the map and for a file, then MB of all processes.
# The first are the targets. A draft of large layers stops reading after two seconds, so that they
# have limits too, but others.
TARGETS = {
    "Five layers": (300.0, 1000.0, 15_000.0, 1500.0),
    "Two large layers": (1000.0, 5000.0, 20_000.0, 2000.0),
}


def large_image(file: Path, side: int = 16_000) -> None:
    system = osr.SpatialReference()
    system.ImportFromEPSG(3763)
    options = ["TILED=YES", "COMPRESS=JPEG", "PHOTOMETRIC=YCBCR", "NUM_THREADS=4"]
    ds = gdal.GetDriverByName("GTiff").Create(str(file), side, side, 3, options=options)
    ds.SetGeoTransform((WEST, 1.25, 0, NORTH, 0, -1.25))
    ds.SetProjection(system.ExportToWkt())
    random = np.random.default_rng(3)
    coarse = random.integers(40, 220, (3, 251, 251)).astype(np.float32)
    piece = np.repeat(np.repeat(coarse, 8, 1), 8, 2)[:, :2000, :2000].astype(np.uint8)
    for x, y in itertools.product(range(0, side, 2000), repeat=2):
        ds.WriteArray(np.roll(piece, (x + y) // 40, 2), x, y)
    ds = None


def large_shapes(file: Path, number: int = 200_000) -> None:
    system = osr.SpatialReference()
    system.ImportFromEPSG(3763)
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(file))
    layer = ds.CreateLayer("Large_shapes", system, ogr.wkbPolygon)
    layer.CreateField(ogr.FieldDefn("class", ogr.OFTInteger))
    across = int(number**0.5)
    step = 20_000 / across
    ds.StartTransaction()
    for i in range(across * across):
        x, y = WEST + (i % across) * step, NORTH - (i // across) * step
        ring = [(0, 0), (0.8, 0.1), (0.9, 0.5), (0.7, 0.9), (0.1, 0.8), (0, 0)]
        text = ", ".join(f"{x + a * step} {y - b * step}" for a, b in ring)
        shape = ogr.Feature(layer.GetLayerDefn())
        shape.SetField("class", i % 7)
        shape.SetGeometryDirectly(ogr.CreateGeometryFromWkt(f"POLYGON(({text}))"))
        layer.CreateFeature(shape)
    ds.CommitTransaction()
    ds = None


def held_by(process: psutil.Process) -> int:
    """What it holds for itself. Linux tells how much of it is shared with others."""
    told: Any = process.memory_info()
    return int(told.private if sys.platform == "win32" else told.rss - told.shared)


class Watch:
    """The most memory that a program and everything it started held at one time, in MB."""

    def __init__(self, process_id: int) -> None:
        self.top = psutil.Process(process_id)
        self.most = 0.0
        self.running = True
        threading.Thread(target=self.look, daemon=True).start()

    def look(self) -> None:
        while self.running:
            total = 0
            for one in [self.top, *self.top.children(recursive=True)]:
                with contextlib.suppress(psutil.Error):  # it ended just now
                    total += held_by(one)
            self.most = max(self.most, total / 1e6)
            time.sleep(0.1)


class Trial:
    def __init__(self) -> None:
        self.number = 0
        self.failed = 0

    def say(self, what: str, found: float, target: float, unit: str = "ms") -> None:
        good = found <= target
        self.failed += not good
        verdict = "met" if good else "MISSED"
        print(f"  {what:32} {found:6.0f} {unit}   target {target:6.0f}   {verdict}")

    def draw(self, document: dict[str, Any]) -> float:
        self.number += 1
        body = {"document": document, "frame": document["frames"][0]["id"], "pixels": 1100,
                "channel": "measure", "number": self.number}  # fmt: skip
        answer, took = measure.ask("maps/draw/frame", body)
        assert not answer.get("problems"), answer["problems"]
        return took

    def screen(self, name: str, uid: str) -> None:
        recolour, move = TARGETS[name][:2]
        document, _ = measure.ask(f"maps/{uid}")
        document = document["document"]
        print(f"{name}\n  {'first picture':32} {self.draw(document):6.0f} ms")
        shapes = next(one for one in document["layers"] if one["kind"] == "vector")
        recoloured = []
        for colour in ("#aa3300", "#0033aa", "#00aa33", "#aa00aa", "#333333", "#aaaa00"):
            shapes["style"]["line"]["colour"] = colour
            recoloured.append(self.draw(document))
        self.say("after another colour", statistics.median(recoloured), recolour)
        moved = []
        for step in range(1, 7):
            document["frames"][0]["centre"][0] += 0.002 * step
            moved.append(self.draw(document))
        self.say("after moving the map", statistics.median(moved), move)

    def export(self, name: str, uid: str, **wishes: Any) -> None:
        started = time.perf_counter()
        state, _ = measure.ask("maps/export", {"map": uid, "wishes": wishes})
        while state["state"] == "running":
            time.sleep(0.05)
            state, _ = measure.ask(f"maps/exports/{state['uid']}")
        assert state["state"] == "ready", state
        took = (time.perf_counter() - started) * 1000
        self.say(f"A4 as {wishes['format'].upper()}, {wishes['dpi']} dpi", took, TARGETS[name][2])


def main() -> int:
    data = HOME / "data"
    if not (HOME / "complete").exists():
        shutil.rmtree(HOME, ignore_errors=True)
        data.mkdir(parents=True)
        started = time.monotonic()
        subprocess.run((sys.executable, ROOT / "scripts" / "demo_data.py", data), check=True)
        large_image(data / "Large_image.tif")
        large_shapes(data / "Large_shapes.gpkg")
        (HOME / "complete").touch()
        print(f"Made the data in {time.monotonic() - started:.0f} s")
    catalogue = HOME / "catalogue"
    shutil.rmtree(catalogue, ignore_errors=True)  # so that nothing is ready beforehand
    measure.PORT = 8798
    server = subprocess.Popen(
        (sys.executable, "-m", "geodacat", "serve", "--port", "8798", "--data-dir", str(catalogue)),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        for _ in range(200):
            try:
                health, _ = measure.ask("health")
                break
            except OSError:
                time.sleep(0.1)
        measure.ask("sources", {"path": str(data)})
        found: dict[str, str] = {}
        for _ in range(300):
            items = measure.ask("search", {})[0]["items"]
            found = {one["name"]: one["uid"] for one in items}
            if len(items) >= 10 and all(one["preview"] != "waiting" for one in items):
                break
            time.sleep(0.2)
        trial = Trial()
        watch = Watch(health["process_id"])
        for name, names in GROUPS.items():
            watch.most = 0.0
            wanted = [uid for one, uid in found.items() if one.startswith(tuple(names))]
            assert len(wanted) == len(names), sorted(found)
            made, _ = measure.ask("maps/from-datasets", {"what": {"uids": wanted}})
            trial.screen(name, made["uid"])
            for form in ("pdf", "png"):
                trial.export(name, made["uid"], format=form, dpi=300)
            trial.say("most memory, all processes", watch.most, TARGETS[name][3], "MB")
        watch.running = False
        return min(trial.failed, 1)
    finally:
        for one in [*psutil.Process(server.pid).children(recursive=True), server]:
            one.terminate()


if __name__ == "__main__":
    sys.exit(main())
