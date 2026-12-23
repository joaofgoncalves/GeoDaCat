"""Hands out prepared layers. Reader processes prepare them, this keeps them for a while."""

import hashlib
import json
import os
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from functools import partial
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
from geodacat.crawl.protection import make_temporary_folder, remove_old_folders
from geodacat.crawl.readers import READER
from geodacat.databases import is_database
from geodacat.online import client, plans
from geodacat.online import layers as web
from geodacat.online.address import is_service

READERS = 3
LIMIT = 120.0  # seconds for one layer
PATIENCE = 60.0  # seconds to wait for a free reader
LET_GO = 20.0  # seconds after which the files are closed
BUDGET = 1_000_000_000  # bytes of prepared layers that are kept
SCREEN = 150.0  # dots per inch asked from a WMS, or its writing and lines get too fine to see
FOLDER = "prepared-"  # one for each process and pool, because two GeoDaCats may run
VECTOR_KINDS = ("vector", "table", "cad")


@dataclass(frozen=True)
class Prepared:
    """A layer ready to draw, or why it is not."""

    kind: Literal["raster", "vector", "none"]
    file: Path | None = None  # None: nothing of it lies in the frame
    partial: bool = False  # a draft that leaves out some shapes
    problem: str | None = None
    passing: bool = False  # the problem may be gone in a moment
    part: tuple[float, float, float, float] | None = None  # of the map, when not all of it
    selected: frozenset[int] | None = None
    fade: bool = False


def never() -> bool:
    return False


def with_file(job: jobs.DrawJob, there: client.Local) -> jobs.DrawJob:
    """The same layer, but the shapes that a web service has handed over."""
    assert there.path
    return replace(
        job, root=there.path.parent, path=there.path, format=there.format, layer=web.LAYER,
        crs=there.crs,
    )  # fmt: skip


class Layers:
    def __init__(
        self, catalogue: Catalogue, command: tuple[str, ...] = READER, limit: float = LIMIT,
        budget: int = BUDGET, readers: int = READERS, in_front: bool = False,
    ) -> None:  # fmt: skip
        self.catalogue, self.budget = catalogue, budget
        self.online = client.of(catalogue)
        self.workers = [
            jobs.Worker(catalogue, None, command, limit, in_front=in_front) for _ in range(readers)
        ]
        self.free: Queue[jobs.Worker] = Queue()
        for worker in self.workers:
            self.free.put(worker)
        # Inside the folder of the readers, which gives it the label that lets them write.
        self.home = Path(mkdtemp(prefix=f"{FOLDER}{os.getpid()}-", dir=make_temporary_folder()))
        remove_old_folders(self.home, FOLDER)
        self.known: dict[str, Prepared] = {}
        self.lock = threading.Lock()
        self.preparing = [threading.Lock() for _ in range(64)]
        self.timer: threading.Timer | None = None
        self.stopped = False

    def place(self, name: str) -> Path:
        """For a new file. Programs that clean up may have taken the folder away."""
        if not self.home.is_dir():
            make_temporary_folder()
            self.home.mkdir(exist_ok=True)
        return self.home / name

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
            known = self.known.get(key)
            if known and known.file and known.file.is_file():
                return known
            out = self.place(key + (".npy" if image else ".npz"))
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
                            "size": source.size if image else 0,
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
        if is_service(job.root):
            if job.kind == "raster":
                return {}  # it comes with its colours
            try:
                there = self.online.shapes(str(job.path), None, web.FOR_TABLE, self.ask_next)
            except client.Unanswered:
                return {}
            if there.path is None:
                return {}
            job = with_file(job, there)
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
        online: bool = True,
    ) -> Prepared:
        """`still_wanted` is asked before reading starts, so that outdated questions are left.
        Without `online`, web services are shown as far as their answers are still known."""
        job = jobs.find_drawing(self.catalogue, uid)
        if job is None:
            return self.why_not(uid)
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
        is_part = False
        if is_service(job.root):
            wanted = still_wanted if online else never
            try:
                if kind == "raster":
                    return self.web_picture(job, order, layer, wanted)
                there = self.web_shapes(job, order, wanted)
            except client.Unanswered as error:
                return Prepared(kind, problem=str(error), passing=True)
            except client.NotPossible as error:
                return Prepared(kind, problem=str(error))
            if there.path is None:
                return Prepared(kind)
            job, is_part = with_file(job, there), there.partial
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
                return Prepared(kind, problem="Reading takes too long at the moment.", passing=True)
            out = self.place(f"{key}.{'npy' if kind == 'raster' else 'npz'}")
            try:
                answer = worker.reader(job.root).ask({**task, "out": str(out)})
            finally:
                self.free.put(worker)
                self.close_later()
            if answer["status"] != "read":
                out.unlink(missing_ok=True)
                if jobs.is_lost(job.path, job.format):
                    return self.why_not(uid)
                problem = answer.get("problem") or "The data cannot be read."
                return Prepared(kind, problem=problem, passing=is_database(job.root))
            found = Prepared(
                kind,
                None if answer.get("empty") else out,
                answer.get("partial", False) or is_part,
                part=order.part,
            )
            if not final_pixels:
                self.keep(key, found)
            return found

    def ask_next(self, task: dict[str, Any]) -> dict[str, Any]:
        """The reader that is free first."""
        try:
            worker = self.free.get(timeout=PATIENCE)
        except Empty:
            return {"status": "unreadable", "problem": "Reading takes too long at the moment."}
        try:
            return worker.local.ask(task)
        finally:
            self.free.put(worker)
            self.close_later()

    def web_picture(
        self, job: jobs.DrawJob, order: Order, layer: Layer | None, wanted: Callable[[], bool]
    ) -> Prepared:
        """Comes in the system of the map, so that its writing stays sharp and upright."""
        look = layer.web if isinstance(layer, RasterLayer) and layer.web else None
        chosen = plans.Look(look.style, look.time) if look else plans.Look()
        frame = order.frame
        dpi = min(order.dpi, SCREEN) if job.format == "WMS" else order.dpi
        # All of the map at once, also when only a strip of it is wanted: a service writes names
        # into each picture anew, and they would not fit together.
        whole = self.online.picture(
            str(job.path), frame.crs, frame.bounds, replace(order, part=None, dpi=dpi).size(),
            chosen, self.ask_next, wanted,
        )  # fmt: skip
        if whole.path is None:
            return Prepared("raster", part=order.part)
        said = [whole.path.name, order.part, order.size()]
        key = f"web-{hashlib.blake2b(json.dumps(said).encode(), digest_size=16).hexdigest()}"
        with self.lock:
            known = self.known.get(key)
            if known and (known.file is None or known.file.is_file()):
                return known
        out = self.place(f"{key}-{uuid4().hex[:6]}.npy")
        part = frame.bounds_of(*order.box)
        there = self.online.cut(whole, frame.bounds, part, order.size(), out, self.ask_next)
        found = Prepared("raster", out if there else None, part=order.part)
        if order.draft:  # an export takes its strips away by itself
            self.keep(key, found)
        return found

    def web_shapes(
        self, job: jobs.DrawJob, order: Order, wanted: Callable[[], bool]
    ) -> client.Local:
        frame = order.frame
        seen = plans.seen_from(frame.crs, frame.bounds, "EPSG:4326")
        if seen is not None and seen[2] - seen[0] < 180:
            seen = web.around_view(seen)
        return self.online.shapes(str(job.path), seen, web.FOR_MAP, self.ask_next, wanted)

    def why_not(self, uid: str) -> Prepared:
        with self.catalogue.read() as db:
            row = db.execute("SELECT placement FROM dataset WHERE uid = ?", (uid,)).fetchone()
        if row and row["placement"] == "empty":
            return Prepared("none", problem="This layer holds no shapes.")
        return Prepared("none", problem="The data cannot be reached at the moment.", passing=True)

    def footprints(self, uids: list[str], order: Order) -> Prepared:
        """Where datasets lie, from the catalogue itself. No file of the user is opened."""
        with self.catalogue.read() as db:
            rows = db.execute(
                f"""SELECT f.shape FROM footprint_part f JOIN dataset d ON d.id = f.dataset_id
                    WHERE d.uid IN ({",".join("?" * len(uids))}) ORDER BY d.id, f.id""",
                uids,
            ).fetchall()
        if not rows:
            return Prepared("none", problem="GeoDaCat does not know where this data lies.")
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
        known_shapes = shapely.from_wkb([row[0] for row in rows])
        found_shapes = []
        for box, turn in prepare.windows(to_map, frame.bounds):
            shapes = known_shapes if box is None else prepare.cut(known_shapes, box)
            shapes = shapely.segmentize(shapes, 0.1)  # degrees: straight edges bend on most maps
            shapes = shapely.transform(
                shapes, partial(prepare.moved, to_map=to_map, turn=turn, frame=frame, box=box)
            )
            found_shapes.append(shapes[~shapely.is_empty(shapes)])
        shapes = np.concatenate(found_shapes)
        shapes = shapely.transform(shapes, lambda xy: (xy - (west, north)) / (across, -down))
        shapes = shapes[np.isfinite(shapely.bounds(shapes)).all(axis=1)]
        out = self.place(f"{key}-{time.monotonic_ns()}.npz")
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
