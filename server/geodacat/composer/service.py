"""Hands out prepared layers. Reader processes prepare them, this keeps them for a while."""

import hashlib
import json
import os
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory, mkdtemp
from typing import Any, Literal
from uuid import uuid4

import numpy as np
import shapely
from pyproj import Transformer

from geodacat.catalog.database import Catalogue
from geodacat.composer import prepare
from geodacat.composer.basemaps import fetch
from geodacat.composer.model import Layer, RasterLayer, RasterStyle, VectorLayer
from geodacat.composer.prepare import Order
from geodacat.crawl import jobs
from geodacat.crawl.protection import remove_old_folders, temporary_folder
from geodacat.crawl.readers import READER

READERS = 3
LIMIT = 120.0  # seconds for one layer
PATIENCE = 60.0  # seconds to wait for a free reader
LET_GO = 20.0  # seconds after which the files are closed
BUDGET = 1_000_000_000  # bytes of prepared layers that are kept
FOLDER = "prepared-"  # one for each process and pool, because two GeoDaCats may run
VECTOR_KINDS = ("vector", "table", "cad")


@dataclass(frozen=True)
class Prepared:
    """A layer ready to draw, or why it is not."""

    kind: Literal["raster", "vector", "none"]
    file: Path | None = None  # None: nothing of it lies in the frame
    partial: bool = False  # a draft that leaves out some shapes
    problem: str | None = None
    part: tuple[float, float, float, float] | None = None  # of the map, when not all of it
    selected: frozenset[int] | None = None
    fade: bool = False


class Layers:
    def __init__(
        self, catalogue: Catalogue, command: tuple[str, ...] = READER, limit: float = LIMIT,
        budget: int = BUDGET, readers: int = READERS,
    ) -> None:  # fmt: skip
        self.catalogue, self.budget = catalogue, budget
        self.workers = [jobs.Worker(catalogue, None, command, limit) for _ in range(readers)]
        self.free: Queue[jobs.Worker] = Queue()
        for worker in self.workers:
            self.free.put(worker)
        # Inside the folder of the readers, which gives it the label that lets them write.
        self.home = Path(mkdtemp(prefix=f"{FOLDER}{os.getpid()}-", dir=temporary_folder()))
        remove_old_folders(self.home, FOLDER)
        self.known: dict[str, Prepared] = {}
        self.lock = threading.Lock()
        self.preparing = [threading.Lock() for _ in range(64)]
        self.timer: threading.Timer | None = None
        self.stopped = False

    def basemap(self, which: str, order: Order, download: fetch.Download) -> Prepared:
        if which in ("none", "outline"):
            return Prepared("none")
        source = fetch.SOURCES[which]
        tiles = download.tiles(source, order.frame, order.dpi)
        missing = Prepared("none", problem="Basemap unavailable here. Showing the offline outline.")
        if not tiles:
            return missing
        digest = hashlib.blake2b(digest_size=16)
        image = source != fetch.STREETS
        digest.update(repr((source, order.frame, order.dpi if image else None)).encode())
        for tile, data in tiles.items():
            digest.update(repr(tile).encode())
            digest.update(data)
        key = digest.hexdigest()
        with self.preparing[int(key[:2], 16) % len(self.preparing)]:
            if known := self.known.get(key):
                return known
            out = self.home / (key + (".npy" if image else ".npz"))
            with TemporaryDirectory(dir=self.home) as directory:
                for (z, x, y), data in tiles.items():
                    (Path(directory) / f"{z}_{x}_{y}.tile").write_bytes(data)
                try:
                    worker = self.free.get(timeout=PATIENCE)
                except Empty:
                    return missing
                try:
                    answer = worker.reader(self.home).ask(
                        {
                            "do": "tiles",
                            "path": directory,
                            "out": str(out),
                            "which": which,
                            "frame": asdict(order.frame),
                            "dpi": order.dpi,
                            "draft": order.draft,
                        }
                    )
                finally:
                    self.free.put(worker)
                    self.close_later()
            if answer["status"] != "read":
                out.unlink(missing_ok=True)
                return missing
            found = Prepared("raster" if image else "vector", out)
            self.keep(key, found)
            return found

    def describe(self, uid: str, kind: str, **question: Any) -> dict[str, Any]:
        job = jobs.find_drawing(self.catalogue, uid)
        if job is None or (
            job.kind != kind and not (kind == "vector" and job.kind in VECTOR_KINDS)
        ):
            return {}
        try:
            worker = self.free.get(timeout=PATIENCE)
        except Empty:
            return {}
        try:
            return worker.reader(job.root).ask(
                {
                    "path": str(job.path),
                    "format": job.format,
                    "layer": job.layer,
                    "crs": job.crs,
                    **question,
                }
            )
        finally:
            self.free.put(worker)
            self.close_later()

    def first(self, uid: str, name: str) -> RasterStyle | None:
        answer = self.describe(uid, "raster", do="first_look", name=name)
        return RasterStyle.model_validate(answer["style"]) if answer.get("style") else None

    def prepare(
        self,
        uid: str,
        order: Order,
        still_wanted: Callable[[], bool] = lambda: True,
        *,
        layer: Layer | None = None,
    ) -> Prepared:
        """`still_wanted` is asked before reading starts, so that outdated questions are left."""
        job = jobs.find_drawing(self.catalogue, uid)
        if job is None:
            return Prepared("none", problem="The data cannot be reached at the moment.")
        if job.kind in (*VECTOR_KINDS, "raster") and not job.crs:
            return Prepared(
                "none",
                problem="No known coordinate system. Set the correct system in the catalogue "
                "before this layer can be reprojected.",
            )
        if job.kind == "raster":
            kind: Literal["raster", "vector"] = "raster"
        elif job.kind in VECTOR_KINDS:
            kind = "vector"
        else:
            return Prepared("none", problem="This kind of data can only be shown as footprints.")
        task: dict[str, Any] = {
            "do": "prepare", "path": str(job.path), "format": job.format, "layer": job.layer,
            "kind": kind, "crs": job.crs, "frame": asdict(order.frame), "dpi": order.dpi,
            "part": order.part, "draft": order.draft,
        }  # fmt: skip
        if isinstance(layer, VectorLayer) and layer.style.labels:
            task["label"] = layer.style.labels.field
        if isinstance(layer, VectorLayer) and layer.style.by:
            task["field"] = layer.style.by.field
        style = layer.style if isinstance(layer, RasterLayer) else None
        if style and kind == "raster":
            task["bands"] = style.bands
            task["classes"] = style.mode == "classes"
        # Final export strips contain colours and belong to this export alone.
        final_pixels = kind == "raster" and not order.draft
        key = hashlib.blake2b(
            json.dumps([task, job.signature], sort_keys=True).encode(), digest_size=16
        ).hexdigest()
        if final_pixels:
            key = uuid4().hex
        # Linked maps can request the very same file concurrently.
        with self.preparing[int(key[:2], 16) % len(self.preparing)]:
            with self.lock:
                known = self.known.get(key)
                if known and (known.file is None or known.file.is_file()):
                    return known
            if style and kind == "raster":
                task["style"] = style.model_dump()
            if self.stopped or not still_wanted():
                return Prepared(kind, problem="No longer needed.")
            try:
                worker = self.free.get(timeout=PATIENCE)
            except Empty:
                return Prepared(kind, problem="Reading takes too long at the moment.")
            out = self.home / f"{key}.{'npy' if kind == 'raster' else 'npz'}"
            try:
                answer = worker.reader(job.root).ask({**task, "out": str(out)})
            finally:
                self.free.put(worker)
                self.close_later()
            if answer["status"] != "read":
                out.unlink(missing_ok=True)
                return Prepared(kind, problem=answer.get("problem") or "The data cannot be read.")
            found = Prepared(
                kind,
                None if answer.get("empty") else out,
                answer.get("partial", False),
                part=order.part,
            )
            if not final_pixels:
                self.keep(key, found)
            return found

    def footprints(self, uids: list[str], order: Order) -> Prepared:
        """Where datasets lie, from the catalogue itself. No file of the user is opened."""
        with self.catalogue.read() as db:
            rows = db.execute(
                f"""SELECT f.shape FROM footprint_part f JOIN dataset d ON d.id = f.dataset_id
                    WHERE d.uid IN ({",".join("?" * len(uids))}) ORDER BY d.id, f.id""",
                uids,
            ).fetchall()
        frame = order.frame
        digest = hashlib.blake2b(repr(frame).encode(), digest_size=16)
        for row in rows:
            digest.update(row[0])
        key = f"footprints-{digest.hexdigest()}"
        with self.lock:
            known = self.known.get(key)
            if known and known.file and known.file.is_file():
                return known
        to_map = Transformer.from_crs("EPSG:4326", frame.crs, always_xy=True)
        across, down = frame.unit
        west, _, _, north = frame.bounds
        shapes = shapely.from_wkb([row[0] for row in rows])
        shapes = shapely.segmentize(shapes, 0.1)  # degrees: straight edges bend on most maps
        shapes = shapely.transform(
            shapes, lambda xy: np.column_stack(to_map.transform(xy[:, 0], xy[:, 1]))
        )
        shapes = shapely.transform(shapes, lambda xy: (xy - (west, north)) / (across, -down))
        shapes = shapes[np.isfinite(shapely.bounds(shapes)).all(axis=1)]
        out = self.home / f"{key}-{time.monotonic_ns()}.npz"
        prepare.save(out, shapes, np.arange(len(shapes), dtype=np.int64))
        found = Prepared("vector", out)
        self.keep(key, found)
        return found

    def keep(self, key: str, found: Prepared) -> None:
        """The oldest go when there are too many."""
        with self.lock:
            self.known[key] = found
            files = [(k, p.file) for k, p in self.known.items() if p.file and p.file.is_file()]
            sizes = {k: file.stat().st_size for k, file in files}
            total = sum(sizes.values())
            for old, file in files:
                if total <= self.budget:
                    break
                if old != key:
                    file.unlink(missing_ok=True)
                    del self.known[old]
                    total -= sizes[old]

    def close_later(self) -> None:
        """An open file cannot be renamed or deleted in Explorer, so do not keep it long."""
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if not self.stopped:
                self.timer = threading.Timer(LET_GO, self.close_idle)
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

    def stop(self) -> None:
        self.stopped = True
        if self.timer:
            self.timer.cancel()
        for worker in self.workers:
            worker.abort()
        for worker in self.workers:
            worker.close()
        shutil.rmtree(self.home, ignore_errors=True)
