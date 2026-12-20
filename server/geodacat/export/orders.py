"""Makes copies of data for the user to take along: cut, converted, packed into one file."""

import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import shapely
from pydantic import BaseModel, Field
from shapely.geometry.base import BaseGeometry

from geodacat.catalog.database import Catalogue
from geodacat.crawl import jobs
from geodacat.crawl.protection import temporary_folder
from geodacat.crawl.readers import READER
from geodacat.databases import is_database
from geodacat.errors import NotThere, Refused
from geodacat.ids import new_uid
from geodacat.paths import extended

log = logging.getLogger(__name__)
LIMIT = 3600.0  # seconds for one dataset
KEEP = 3600.0  # seconds that a finished file waits to be fetched
MOST = 200  # datasets in one order
SPARE = 1_000_000_000  # bytes that stay free on the drive
FOLDER = "orders-"  # and the number of the process, because two GeoDaCats may run
OLD = 86_400.0  # seconds after which the folder of another process is taken for left behind
VectorFormat = Literal["gpkg", "geojson", "shp", "fgb", "csv"]
PACKED = (".tif", ".zip", ".jp2", ".laz", ".gpkg")  # gain nothing from being packed again


class Wishes(BaseModel):
    """How the data should come out."""

    # `original`: the files as they are on disk.
    raster: Literal["tif", "original"] = "tif"
    vector: VectorFormat | Literal["original"] = "gpkg"
    crs: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z]+:\d+$")
    pixel: float | None = Field(default=None, gt=0)


@dataclass
class Progress:
    uid: str
    total: int
    done: int = 0
    name: str = ""  # of the dataset that is being written
    state: Literal["running", "ready", "failed", "cancelled"] = "running"
    problem: str | None = None
    skipped: list[str] = field(default_factory=list)  # outside of the area
    failed: list[tuple[str, str]] = field(default_factory=list)  # name and reason
    file: Path | None = None
    finished: float = 0.0


def safe(name: str) -> str:
    """A name that every program and every drive accepts."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" ._")
    return cleaned[:100] or "data"


class Orders:
    def __init__(self, catalogue: Catalogue, command: tuple[str, ...] = READER) -> None:
        self.catalogue, self.command = catalogue, command
        self.known: dict[str, Progress] = {}
        self.lock = threading.Lock()
        self.working = threading.Lock()  # one after the other
        self.worker: jobs.Worker | None = None
        self.active: str | None = None  # the order that the worker belongs to
        self.stopped = False
        self.home = temporary_folder() / f"{FOLDER}{os.getpid()}"
        for left in temporary_folder().glob(f"{FOLDER}*"):
            if left != self.home and time.time() - left.stat().st_mtime > OLD:
                shutil.rmtree(left, ignore_errors=True)

    def begin(
        self, datasets: list[int], wishes: Wishes, clip: BaseGeometry | None
    ) -> Progress:  # fmt: skip
        if not datasets:
            raise NotThere("These datasets are no longer in the catalogue.")
        if len(datasets) > MOST:
            raise Refused(f"Please choose at most {MOST} datasets at a time.")
        self.forget_old()
        progress = Progress(new_uid(), len(datasets))
        self.known[progress.uid] = progress
        threading.Thread(
            target=self._run, args=(progress, datasets, wishes, clip), name="orders", daemon=True
        ).start()
        return progress

    def get(self, uid: str) -> Progress:
        if uid not in self.known:
            raise NotThere("This copy is no longer there. Please make it again.")
        return self.known[uid]

    def cancel(self, uid: str) -> None:
        progress = self.get(uid)
        with self.lock:
            if progress.state == "running":
                progress.state = "cancelled"
                if self.worker and self.active == uid:
                    self.worker.abort()
            else:
                self.drop(progress)

    def stop(self) -> None:
        self.stopped = True
        for progress in self.known.values():
            if progress.state == "running":
                progress.state = "cancelled"
        if self.worker:
            self.worker.abort()
        shutil.rmtree(self.home, ignore_errors=True)

    def forget_old(self) -> None:
        now = time.monotonic()
        for progress in list(self.known.values()):
            if progress.state != "running" and now - progress.finished > KEEP:
                self.drop(progress)

    def drop(self, progress: Progress) -> None:
        self.known.pop(progress.uid, None)
        shutil.rmtree(self.folder(progress), ignore_errors=True)

    def folder(self, progress: Progress) -> Path:
        return self.home / progress.uid

    # ---------- the work ----------

    def _run(
        self, progress: Progress, datasets: list[int], wishes: Wishes, clip: BaseGeometry | None
    ) -> None:
        folder = self.folder(progress)
        try:
            with self.working:
                worker = jobs.Worker(self.catalogue, None, self.command, LIMIT)
                with self.lock:
                    self.worker, self.active = worker, progress.uid
                try:
                    self._write_all(progress, datasets, wishes, clip, folder)
                finally:
                    with self.lock:
                        self.worker = self.active = None
                    worker.close()
            if progress.state == "running":
                progress.file = self._pack(progress, folder)
                progress.state = "ready"
        except Exception as error:
            if progress.state == "running":
                if not isinstance(error, Refused):
                    log.exception("Making a copy failed")
                progress.state = "failed"
                progress.problem = str(error) if isinstance(error, Refused) else (
                    "The copy could not be made. The log says why.")  # fmt: skip
        finally:
            progress.finished = time.monotonic()
            timer = threading.Timer(KEEP + 1, self.forget_old)
            timer.daemon = True
            timer.start()
            if progress.state != "ready":
                shutil.rmtree(folder, ignore_errors=True)

    def _write_all(
        self, progress: Progress, datasets: list[int], wishes: Wishes, clip: BaseGeometry | None,
        folder: Path,
    ) -> None:  # fmt: skip
        content = folder / "content"
        content.mkdir(parents=True, exist_ok=True)
        taken: set[str] = set()
        copied: set[str] = set()
        for number in datasets:
            if progress.state != "running":
                return
            if shutil.disk_usage(folder).free < SPARE:
                raise Refused("The drive with the temporary files is nearly full.")
            with self.catalogue.read() as db:
                row = db.execute(ONE, (number,)).fetchone()
            if row is None:
                progress.done += 1
                continue
            progress.name = row["name"]
            outcome = self._write(row, wishes, clip, content, taken, copied)
            if outcome == "outside":
                progress.skipped.append(row["name"])
            elif outcome is not None and progress.state == "running":
                progress.failed.append((row["name"], outcome))
            progress.done += 1

    def _write(
        self, row: Any, wishes: Wishes, clip: BaseGeometry | None, content: Path, taken: set[str],
        copied: set[str],
    ) -> str | None:  # fmt: skip
        """None when all is well, `outside`, or what went wrong."""
        job = jobs.draw_job(row)
        is_vector = job.kind in ("vector", "table", "cad")
        wanted = wishes.vector if is_vector else wishes.raster
        if not is_vector and job.kind != "raster":
            wanted = "original"  # point clouds, models and projects stay as they are
        if wanted == "original":
            if is_database(str(job.root)):
                return "A table of a database has no files. Choose another format."
            return copy_files(row, Path(str(job.path)), content, taken, copied)
        together = is_vector and wanted == "gpkg"
        name = unique(safe(row["name"]), taken)
        out = content / ("layers.gpkg" if together else f"{name}.{wanted}")
        assert self.worker
        answer = self.worker.reader(job.root).ask(
            {
                "do": "convert", "path": str(job.path), "format": job.format, "layer": job.layer,
                "kind": job.kind, "crs": job.crs, "name": name, "out": str(out), "to": wanted,
                "to_crs": wishes.crs, "pixel": wishes.pixel,
                "clip": shapely.to_wkb(clip, hex=True) if clip is not None else None,
            }
        )  # fmt: skip
        if answer["status"] == "outside":
            return "outside"
        return None if answer["status"] == "read" else str(answer.get("problem") or "Unreadable.")

    def _pack(self, progress: Progress, folder: Path) -> Path:
        """One file as it is, several in a ZIP."""
        content = folder / "content"
        files = [f for f in sorted(content.rglob("*")) if f.is_file()]
        if not files:
            if progress.failed:
                raise Refused(f"Nothing could be copied. {progress.failed[0][1]}")
            raise Refused("None of the chosen data lies in the area.")
        if len(files) == 1:
            only = files[0]
            if only.name == "layers.gpkg" and progress.total == 1:
                only = only.rename(only.with_name(f"{safe(progress.name)}.gpkg"))
            return only
        stems = {f.relative_to(content).parts[0].partition(".")[0] for f in files}
        name = stems.pop() if len(stems) == 1 else "GeoDaCat data"
        target = folder / f"{name}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as pack:
            for file in files:
                if progress.state != "running":
                    break
                packed = file.suffix.lower() in PACKED
                kind = zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED
                pack.write(file, file.relative_to(content).as_posix(), compress_type=kind)
        shutil.rmtree(content, ignore_errors=True)
        return target


# Also data without a preview, such as tables, and data that could not be drawn.
ONE = """
    SELECT d.id, d.uid, s.path AS root, a.path, a.format, d.layer, d.kind, a.signature,
           CASE WHEN o.ring IS NOT NULL THEN 'drawn' ELSE coalesce(o.position, d.position) END
             AS position,
           coalesce(o.crs, d.crs_code, d.crs_wkt) AS crs, d.name, a.members, a.name AS file
    FROM dataset d JOIN asset a ON a.id = d.asset_id JOIN source s ON s.id = a.source_id
    LEFT JOIN own_place o ON o.dataset_id = d.id
    WHERE d.id = ? AND a.state <> 'missing' AND d.present = 1 AND s.online = 1
"""


def unique(name: str, taken: set[str]) -> str:
    found, number = name, 2
    while found.lower() in taken:
        found, number = f"{name} {number}", number + 1
    taken.add(found.lower())
    return found


def copy_files(
    row: Any, path: Path, content: Path, taken: set[str], copied: set[str]
) -> str | None:  # fmt: skip
    """The files of a dataset, unchanged. Layers of one file bring it along once."""
    if str(path).lower() in copied:
        return None
    copied.add(str(path).lower())
    try:
        if Path(extended(path)).is_dir():
            target = content / unique(path.name, taken)
            shutil.copytree(extended(path), extended(target))
            return None
        members = json.loads(row["members"]) or [row["file"]]
        home = content
        if any((content / member).exists() for member in members):
            home = content / unique(safe(path.stem), taken)
            home.mkdir()
        for member in members:
            shutil.copyfile(extended(path.parent / member), extended(home / member))
    except OSError as error:
        return error.strerror or "The files could not be copied."
    return None
