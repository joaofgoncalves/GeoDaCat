"""Exports maps as files: PNG in strips, PDF with sharp lines and texts. One after the other,
in the background, with progress and a way to stop."""

import logging
import math
import os
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Annotated, Literal
from zipfile import ZipFile

from pydantic import BaseModel, Field, StringConstraints

from geodacat.catalog.database import Catalogue
from geodacat.composer import draw, elements, files, pages, series, store
from geodacat.composer.basemaps import fetch
from geodacat.composer.frames import Frame
from geodacat.composer.model import (
    FootprintLayer,
    Layer,
    MapDocument,
    MapFrame,
    RasterLayer,
    ReliefLayer,
)
from geodacat.composer.prepare import Order
from geodacat.composer.series import Series
from geodacat.composer.service import Layers, Prepared
from geodacat.crawl.protection import remove_old_folders, temporary_folder
from geodacat.crawl.readers import READER
from geodacat.errors import NotThere, Refused
from geodacat.export.orders import safe
from geodacat.ids import new_uid

log = logging.getLogger(__name__)
LIMIT = 3600.0  # seconds for one layer
KEEP = 3600.0  # seconds that a finished file waits to be fetched
FOLDER = "exports-"  # and the number of the process, because two GeoDaCats may run
PDF_PIXELS = 64_000_000  # of all pictures in a PDF; more makes files that readers choke on
STRIP_ROWS = 384  # bound simultaneous page, mask, and encoded buffers on A0
PART = 6_000_000  # pixels of one picture in a PDF
WAITING = 20  # exports at once; each waits for the one before
SPARE = 1_000_000_000  # bytes that stay free on the drive

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class Wishes(BaseModel):
    series: Series | None = None
    online: bool = False
    format: Literal["png", "pdf", "svg", "jpeg", "tiff"] = "pdf"
    # PNG: the resolution of the file. PDF: of its pictures; lines and texts are always sharp.
    dpi: Annotated[int, Field(ge=50, le=1200)] = 300
    transparent: bool = False  # PNG only, and only where the page has no colour of its own
    title: Text = ""  # into the properties of the file, when given
    author: Text = ""


@dataclass
class Progress:
    uid: str
    name: str  # of the map
    total: int = 1
    done: int = 0
    state: Literal["running", "ready", "failed", "cancelled"] = "running"
    problem: str | None = None
    problems: list[tuple[str, str]] = field(default_factory=list)  # layer and why
    file: Path | None = None
    dpi: float = 0  # of the pictures, which may be less than wished on very large pages
    finished: float = 0.0


class Cancelled(Exception):
    pass


class Exports:
    def __init__(
        self, catalogue: Catalogue, command: tuple[str, ...] = READER, limit: float = LIMIT
    ) -> None:
        self.catalogue, self.command, self.limit = catalogue, command, limit
        self.known: dict[str, Progress] = {}
        self.lock = threading.Lock()
        self.working = threading.Lock()  # one after the other
        self.layers: Layers | None = None  # of the export that runs
        self.home = temporary_folder() / f"{FOLDER}{os.getpid()}"
        remove_old_folders(self.home, FOLDER)

    def begin(self, uid: str, wishes: Wishes) -> Progress:
        with self.catalogue.read() as db:
            row = store.find(db, uid)
        self.forget_old()
        if sum(one.state == "running" for one in list(self.known.values())) >= WAITING:
            raise Refused("Many maps are being exported already. Try again in a while.")
        progress = Progress(new_uid(), row["name"])
        self.known[progress.uid] = progress
        threading.Thread(
            target=self._run, args=(progress, uid, wishes), name="exports", daemon=True
        ).start()
        return progress

    def get(self, uid: str) -> Progress:
        if uid not in self.known:
            raise NotThere("This export is no longer there. Please make it again.")
        return self.known[uid]

    def cancel(self, uid: str) -> None:
        progress = self.get(uid)
        with self.lock:
            if progress.state == "running":
                progress.state = "cancelled"
                if self.layers:
                    self.layers.stop()
            else:
                self.drop(progress)

    def stop(self) -> None:
        for progress in self.known.values():
            if progress.state == "running":
                progress.state = "cancelled"
        if self.layers:
            self.layers.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def forget_old(self) -> None:
        now = time.monotonic()
        for progress in list(self.known.values()):
            if progress.finished and now - progress.finished > KEEP:
                self.drop(progress)

    def drop(self, progress: Progress) -> None:
        self.known.pop(progress.uid, None)
        shutil.rmtree(self.home / progress.uid, ignore_errors=True)

    # ---------- the work ----------

    def _run(self, progress: Progress, uid: str, wishes: Wishes) -> None:
        folder = self.home / progress.uid
        try:
            with self.working:
                if progress.state != "running":
                    return
                folder.mkdir(parents=True, exist_ok=True)
                if shutil.disk_usage(folder).free < SPARE:
                    raise Refused("The drive with the temporary files is nearly full.")
                with self.catalogue.read() as db:
                    opened = store.opened(db, uid)
                    systems = store.systems(db, opened.document)
                    info = store.details(db, opened.document, opened.name)
                layers = Layers(self.catalogue, self.command, self.limit, readers=1)
                with self.lock:
                    self.layers = layers
                try:
                    out = folder / f"{safe(opened.name)}.{wishes.format}"
                    if wishes.series:
                        out = book(
                            progress,
                            opened.document,
                            systems,
                            wishes,
                            layers,
                            out,
                            info,
                            wishes.series,
                        )
                    else:
                        write(progress, opened.document, systems, wishes, layers, out, info)
                finally:
                    with self.lock:
                        self.layers = None
                    layers.stop()
            if progress.state == "running":
                progress.file = out
                progress.state = "ready"
        except Cancelled:
            pass
        except Exception as error:
            if progress.state == "running":
                if not isinstance(error, Refused):
                    log.exception("Exporting a map failed")
                progress.state = "failed"
                progress.problem = str(error) if isinstance(error, Refused) else (
                    "The map could not be exported. The log says why.")  # fmt: skip
        finally:
            if progress.state != "ready":
                shutil.rmtree(folder, ignore_errors=True)
            progress.finished = time.monotonic()  # only now, when nothing is left lying about
            timer = threading.Timer(KEEP + 1, self.forget_old)
            timer.daemon = True
            timer.start()


def book(
    progress: Progress,
    document: MapDocument,
    systems: list[str],
    wishes: Wishes,
    layers: Layers,
    out: Path,
    info: store.Details,
    options: series.Series,
) -> Path:
    areas = series.plan(document, layers, options)
    download = fetch.Download(
        layers.catalogue.path.parent, wishes.online, lambda: progress.state == "running"
    )

    def render(area: series.Area, path: Path, sheet: draw.Sheet | None = None) -> None:
        if progress.state != "running":
            raise Cancelled
        if shutil.disk_usage(out.parent).free < SPARE:
            raise Refused("The drive with the temporary files is nearly full.")
        page = series.page(document, systems, options, area)
        write(
            progress, page, systems, wishes, layers, path, info, area, len(areas), sheet, download
        )

    if wishes.format == "pdf":

        def all_pages(sheet: draw.Sheet) -> None:
            for i, area in enumerate(areas):
                if i:
                    sheet.next_page()
                render(area, out, sheet)

        with out.open("wb") as file:
            draw.pdf_into(
                file,
                all_pages,
                document.page.width,
                document.page.height,
                wishes.title,
                wishes.author,
                elements.credits(document, full=True, others=info.web),
            )
        return out
    archive = out.with_suffix(".zip")
    with ZipFile(archive, "w") as bundle:
        for i, area in enumerate(areas, 1):
            render(area, out)
            bundle.write(out, f"{i:03d}-{safe(area.title)[:80]}.{wishes.format}")
            out.unlink()
    return archive


def write(
    progress: Progress, document: MapDocument, systems: list[str], wishes: Wishes,
    layers: Layers, out: Path,info:store.Details|None=None,
    area:series.Area|None=None,count:int=1,sheet_for_page:draw.Sheet|None=None,
    download:fetch.Download|None=None,
) -> None:  # fmt: skip
    found = pages.layout(document, systems, info)
    notes = elements.credits(document, full=True, others=info.web if info else ())
    width, height = document.page.width, document.page.height
    visible = {f.id: document.shown(f) for f in document.frames}
    vector = wishes.format in ("pdf", "svg")
    try:
        columns, rows = (0, 0) if vector else draw.size_in_pixels(width, height, wishes.dpi)
    except ValueError as exc:
        raise Refused(
            "Choose a lower resolution. A page can have up to 200 million pixels."
        ) from exc
    strips = 1 if vector else math.ceil(rows / STRIP_ROWS)
    progress.total = count * (
        sum(
            strips if isinstance(layer, RasterLayer) else 1
            for shown in visible.values()
            for layer in shown
        )
        + strips
    )

    def step() -> None:
        if progress.state != "running":
            raise Cancelled
        progress.done += 1

    def ready(layer: Layer, made: Prepared) -> Prepared:
        if area and wishes.series and layer.id == wishes.series.layer:
            if made.problem:
                raise Refused(made.problem)
            made = replace(made, selected=frozenset(area.ids), fade=wishes.series.fade)
        if made.problem and all(name != (layer.name or layer.id) for name, _ in progress.problems):
            progress.problems.append((layer.name or layer.id, made.problem))
        return made

    bases: dict[str, Prepared] = {}
    for part in document.frames:
        if part.role == "locator" or part.basemap == "none":
            continue
        if download is None:
            download = fetch.Download(
                layers.catalogue.path.parent, wishes.online, lambda: progress.state == "running"
            )
        base = layers.basemap(
            part.basemap, Order(found.frames[part.id], wishes.dpi, draft=False), download
        )
        bases[part.id] = base
        if base.problem:
            progress.problems.append((part.letter or "Basemap", base.problem))

    whole: dict[str, list[tuple[Layer, Prepared]]] = {}
    for map_frame in document.frames:
        frame = found.frames[map_frame.id]
        whole[map_frame.id] = []
        if map_frame.role == "locator":
            continue
        for layer in visible[map_frame.id]:
            if isinstance(layer, RasterLayer):
                continue
            if isinstance(layer, ReliefLayer) and download is None:
                download = fetch.Download(
                    layers.catalogue.path.parent, wishes.online, lambda: progress.state == "running"
                )
            whole[map_frame.id].append((layer, ready(layer, prepared(layers, layer, Order(
                frame, wishes.dpi, draft=False), download))))  # fmt: skip
            step()

    def with_rasters(parts: Callable[[MapFrame, Frame], list[tuple[float, float, float, float]]],
                     dpi: float) -> dict[str, list[tuple[Layer, Prepared]]]:  # fmt: skip
        """Every layer of every map, in their order, with rasters in the parts given."""
        found_now: dict[str, list[tuple[Layer, Prepared]]] = {}
        for map_frame in document.frames:
            frame = found.frames[map_frame.id]
            mine = {layer.id: made for layer, made in whole[map_frame.id]}
            listed: list[tuple[Layer, Prepared]] = []
            if map_frame.role == "locator":
                found_now[map_frame.id] = []
                continue
            boxes = parts(map_frame, frame)
            for layer in visible[map_frame.id]:
                if not isinstance(layer, RasterLayer):
                    listed.append((layer, mine[layer.id]))
                    continue
                for box in boxes:
                    order = Order(frame, dpi, part=box, draft=False)
                    listed.append(
                        (
                            layer,
                            ready(layer, layers.prepare(str(layer.dataset), order, layer=layer)),
                        )
                    )
                step()
            found_now[map_frame.id] = listed
        return found_now

    def background(sheet: draw.Sheet) -> None:
        if document.page.background:
            sheet.fill((0, 0, width, height), document.page.background)

    if vector:
        dpi = min(float(wishes.dpi), picture_dpi(document))
        progress.dpi = dpi
        ready_all = with_rasters(lambda map_frame, frame: pdf_parts(frame, dpi), dpi)

        def page(sheet: draw.Sheet) -> None:
            background(sheet)
            pages.draw_page(sheet, document, found, ready_all, bases)

        if sheet_for_page:
            page(sheet_for_page)
            step()
            return
        with out.open("wb") as file:
            writer = draw.pdf_into if wishes.format == "pdf" else draw.svg_into
            writer(file, page, width, height, wishes.title, wishes.author, notes)
        step()
        return

    progress.dpi = wishes.dpi
    placed = found.placed

    def make(top: float, bottom: float) -> draw.Page:
        def strip(map_frame: MapFrame, frame: Frame) -> list[tuple[float, float, float, float]]:
            where = placed[map_frame.id]
            first, last = max(top, where.y), min(bottom, where.y + where.height)
            if last <= first:
                return []
            return [(0.0, first - where.y, frame.width, last - first)]

        ready_now = with_rasters(strip, wishes.dpi)

        def page(sheet: draw.Sheet) -> None:
            pages.draw_page(sheet, document, found, ready_now, bases)
            for items in ready_now.values():
                for layer, made in items:
                    if isinstance(layer, RasterLayer) and made.file:
                        made.file.unlink(missing_ok=True)

        step()
        return page

    paper = (
        None
        if wishes.transparent and wishes.format != "jpeg"
        else (document.page.background or "#ffffff")
    )
    pieces = draw.strips_by(make, width, height, wishes.dpi, rows=STRIP_ROWS, background=paper)
    texts = {
        "Title": wishes.title,
        "Author": wishes.author,
        "Software": "GeoDaCat",
        "Description": notes,
    }
    if wishes.format == "tiff":
        files.tiff(out, pieces, columns, rows, wishes.dpi, document, found, texts, paper is None)
        return
    if wishes.format == "jpeg":
        files.jpeg(out, pieces, columns, rows, wishes.dpi, texts)
        return
    with out.open("wb") as file:
        draw.write_png(file, pieces, columns, rows, wishes.dpi, paper is None, texts)


def prepared(
    layers: Layers, layer: Layer, order: Order, download: fetch.Download | None = None,
    online: bool = True,
) -> Prepared:  # fmt: skip
    if isinstance(layer, ReliefLayer):
        return layers.basemap(
            "relief", order, download or fetch.Download(layers.catalogue.path.parent)
        )
    if isinstance(layer, FootprintLayer):
        return layers.footprints([str(uid) for uid in layer.datasets], order)
    return layers.prepare(str(layer.dataset), order, layer=layer, online=online)


def snapshot(
    document: MapDocument, systems: list[str], info: store.Details, layers: Layers, side: int
) -> tuple[bytes, bool]:
    """The page as a small PNG for the list of maps, and whether it may look better in a moment.
    Never asks for tiles from the internet."""
    width, height = document.page.width, document.page.height
    dpi = side / max(width, height) * draw.INCH
    found = pages.layout(document, systems, info)
    ready: dict[str, list[tuple[Layer, Prepared]]] = {}
    for part in document.frames:
        order = Order(found.frames[part.id], dpi)
        ready[part.id] = (
            []
            if part.role == "locator"
            else [(one, prepared(layers, one, order, online=False)) for one in document.shown(part)]
        )
    picture = draw.png(
        lambda sheet: pages.draw_page(sheet, document, found, ready, {}),
        width,
        height,
        dpi,
        document.page.background or "#ffffff",
    )
    return picture, any(done.passing for shown in ready.values() for _, done in shown)


def picture_dpi(document: MapDocument) -> float:
    """At most `PDF_PIXELS` for all maps together; A0 at 300 dpi would be 139 million."""
    area = sum(one.box.width * one.box.height for one in document.frames) / draw.INCH**2
    return math.sqrt(PDF_PIXELS / area) if area else 300.0


def pdf_parts(frame: Frame, dpi: float) -> list[tuple[float, float, float, float]]:
    """Bands of the map, each a picture of at most `PART` pixels."""
    columns = frame.width / draw.INCH * dpi
    rows = frame.height / draw.INCH * dpi
    count = max(1, math.ceil(columns * rows / PART))
    band = frame.height / count
    return [(0.0, i * band, frame.width, band) for i in range(count)]
