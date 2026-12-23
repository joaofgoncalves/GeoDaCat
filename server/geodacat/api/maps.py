"""Maps of the composer: the list, opening, saving, and drawing them for the screen."""

import base64
import io
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID

import numpy as np
import shapely
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from geodacat.api.organise import Change, outcome
from geodacat.api.services import OpenCatalogue, RunningExports, RunningLayers, SearchEngine
from geodacat.composer import (
    check,
    colours,
    draw,
    frames,
    grid,
    legend,
    model,
    notes,
    pages,
    pictures,
    qml,
    store,
    templates,
)
from geodacat.composer.basemaps import fetch
from geodacat.composer.export import Progress, Wishes, snapshot
from geodacat.composer.model import FootprintLayer, Id, Layer, MapDocument, MapFrame
from geodacat.composer.prepare import Order
from geodacat.composer.rasters import colour
from geodacat.composer.service import Layers, Prepared
from geodacat.composer.store import MapEntry, OpenedMap, Saved
from geodacat.errors import NotThere, Refused
from geodacat.geometry import around
from geodacat.organise import changes, projects
from geodacat.organise.selection import Selection

router = APIRouter(prefix="/api/maps", tags=["maps"])
Name = Field(min_length=1, max_length=store.LONGEST)
PREPARING = 3  # layers at the same time, as many as there are readers


@router.get("/colours")
def palettes() -> list[colours.Palette]:
    return list(colours.PALETTES.values())


@router.get("/colours/{name}", response_class=Response)
def palette_picture(name: str) -> Response:
    row = colours.PALETTES.get(name)
    if row is None:
        raise NotThere("These colours are not available.")

    def sample(sheet: draw.Sheet) -> None:
        if row.family == "categorical":
            size = 36 / len(row.colours)
            for i, swatch in enumerate(row.colours):
                sheet.fill((i * size, 0, size + 0.08, 4), swatch)
        else:
            rgb = colour(model.RasterStyle(ramp=name), np.linspace(0, 1, 360).reshape(1, -1))
            sheet.picture(np.dstack((rgb, np.full((1, 360), 255, np.uint8))), (0, 0, 36, 4), False)

    return Response(
        draw.png(sample, 36, 4, 254),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.get("/classes/{uid}", operation_id="rasterClasses")
def raster_classes(uid: UUID, band: model.Band, layers: RunningLayers) -> model.RasterStyle:
    answer = layers.describe(str(uid), "raster", do="first_look", name="", classes_band=band)
    if not answer.get("style"):
        raise Refused(answer.get("problem") or "No small set of whole numbers was found.")
    return model.RasterStyle.model_validate(answer["style"])


@router.get("/classify/{uid}", operation_id="classifyLayer")
def classify_layer(
    uid: UUID,
    layers: RunningLayers,
    field: model.Name,
    method: Literal["categories", "equal", "natural", "round", "quantiles"] = "natural",
    steps: Annotated[int, Field(ge=2, le=9)] = 5,
) -> model.Classification:
    answer = layers.describe(
        str(uid), "vector", do="classify", field=field, method=method, steps=steps
    )
    if not answer.get("by"):
        raise Refused(answer.get("problem") or "This column cannot be read.")
    return model.Classification.model_validate(answer["by"])


class NewMap(BaseModel):
    name: str = Name
    project: int | None = None
    document: MapDocument = MapDocument()


class MapName(BaseModel):
    name: str = Name


class MapChanges(BaseModel):
    revision: int  # the one that the changes were made on
    document: MapDocument


class MadeMap(Change):
    uid: str
    name: str


class FromDatasets(BaseModel):
    what: Selection | None = None  # None: an empty map
    project: int | None = None  # that it goes into


class SomeMaps(BaseModel):
    maps: list[UUID] = Field(min_length=1, max_length=1000)

    def uids(self) -> list[str]:
        return [str(uid) for uid in self.maps]


class MapMove(SomeMaps):
    project: int | None  # None: out of the one they are in


class MoreLayers(BaseModel):
    what: Selection
    revision: int | None = None  # None: whatever is saved now


# ---------- drawing for the screen ----------


class FrameRequest(BaseModel):
    online: bool = False
    document: MapDocument
    frame: Id
    pixels: Annotated[int, Field(ge=16, le=8000)]  # across, on the screen
    # Requests of one channel replace each other: only the newest is drawn.
    channel: Annotated[str, Field(max_length=100)] = ""
    number: int = 0


class LayerProblem(BaseModel):
    layer: str
    problem: str
    passing: bool = False  # it may be gone in a moment, so it is worth asking again


class FramePicture(BaseModel):
    background_problem: str | None = None
    image: str | None  # WebP in base64; None when a newer request came first
    crs: str
    crs_name: str
    centre: tuple[float, float]
    scale: float
    width: float  # in millimetres
    height: float
    # What lies where, from one map to the left and above to one to the right and below, so that
    # the picture can be moved until the next one is ready: longitude, latitude, stretch.
    places: list[frames.Place | None]
    north: float | None  # degrees clockwise from the top of the page
    problems: list[LayerProblem]
    omitted: dict[str, int] = {}
    partial: list[str]  # layers of which only a part is shown


class PageRequest(BaseModel):
    name: str = Field(default="", max_length=200)
    document: MapDocument


class TemplateRequest(PageRequest):
    preset: templates.Preset


@router.post("/template")
def apply_template(wanted: TemplateRequest) -> MapDocument:
    return templates.arrange(wanted.document, wanted.preset)


class PlacedPart(BaseModel):
    id: str
    x: float
    y: float
    width: float
    height: float
    svg: str | None = None  # of elements; maps are drawn by /draw/frame


class LegendItem(BaseModel):
    key: str
    layer: str
    name: str
    visible: bool


class PageLayout(BaseModel):
    grids: dict[str, PlacedPart]
    legends: dict[str, list[LegendItem]]
    frames: list[PlacedPart]
    elements: list[PlacedPart]


class FitRequest(BaseModel):
    document: MapDocument
    frame: Id
    layers: list[Id] | None = None  # None: all that are visible


class Fitted(BaseModel):
    centre: tuple[float, float]
    scale: float
    crs: str  # the one it was fitted in, chosen or automatic


@router.get("/showing/{uid}", operation_id="mapsShowing")
def maps_showing(uid: UUID, catalogue: OpenCatalogue) -> list[store.MapName]:
    """The maps with a layer of this dataset."""
    with catalogue.read() as db:
        return store.showing(db, str(uid))


@router.get("/losing", operation_id="mapsLosing")
def maps_losing(
    catalogue: OpenCatalogue, source: int | None = None, missing: bool = False
) -> list[store.MapName]:
    """The maps that would lose layers with a source, or with all missing entries (of it)."""
    if source is None and not missing:
        return []
    with catalogue.read() as db:
        return store.would_lose(db, source, missing)


@router.get("/layouts", operation_id="savedLayouts")
def saved_layouts(catalogue: OpenCatalogue) -> list[store.LayoutName]:
    with catalogue.read() as db:
        return store.layouts(db)


@router.post("/layouts", operation_id="keepLayout")
def keep_layout(wanted: PageRequest, catalogue: OpenCatalogue) -> Change:
    name = store.checked_name(wanted.name)
    with catalogue.write() as db, changes.recorded(db, "layout-saved", name=name) as batch:
        store.keep_layout(db, name, wanted.document)
    return outcome(1, batch)


@router.post("/layouts/{number}", operation_id="applyLayout")
def apply_layout(number: int, wanted: PageRequest, catalogue: OpenCatalogue) -> MapDocument:
    with catalogue.read() as db:
        return store.apply_layout(db, number, wanted.document)


@router.delete("/layouts/{number}", operation_id="removeLayout")
def remove_layout(number: int, catalogue: OpenCatalogue) -> Change:
    with catalogue.write() as db:
        row = store.layout_row(db, number)
        with changes.recorded(db, "layout-removed", name=row["name"]) as batch:
            db.execute("DELETE FROM map_template WHERE id=?", (number,))
    return outcome(1, batch)


@router.get("/styles/{uid}", operation_id="styleKept")
def style_kept(uid: UUID, catalogue: OpenCatalogue) -> bool:
    with catalogue.read() as db:
        return bool(
            db.execute(
                "SELECT 1 FROM layer_style WHERE dataset_id=?",
                (store.data_row(db, str(uid))["id"],),
            ).fetchone()
        )


@router.put("/styles/{uid}", operation_id="rememberStyle")
def remember_style(
    uid: UUID, layer: model.VectorLayer | model.RasterLayer, catalogue: OpenCatalogue
) -> Change:
    if uid != layer.dataset:
        raise Refused("Choose a matching dataset.")
    with catalogue.write() as db:
        row = store.data_row(db, str(uid))
        with changes.recorded(db, "style-saved", name=row["name"]) as batch:
            store.remember(db, row, layer)
    return outcome(1, batch)


@router.delete("/styles/{uid}", operation_id="forgetStyle")
def forget_style(uid: UUID, catalogue: OpenCatalogue) -> Change:
    with catalogue.write() as db:
        row = store.data_row(db, str(uid))
        with changes.recorded(db, "style-removed", name=row["name"]) as batch:
            db.execute("DELETE FROM layer_style WHERE dataset_id=?", (row["id"],))
    return outcome(0 if batch.is_empty else 1, batch)


@router.get("/qml/{uid}", operation_id="nearbyStyle")
def nearby_style(
    uid: UUID, kind: Literal["vector", "raster"], layers: RunningLayers
) -> qml.Imported | None:
    answer = layers.describe(str(uid), kind, do="qml")
    if not answer.get("qml"):
        return None
    return qml.Imported.model_validate(answer["qml"])


@router.post("/qml", operation_id="readStyle")
async def read_style(request: Request) -> qml.Imported:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > qml.LIMIT:
            raise HTTPException(413, "Choose a style of at most 2 MB.")
        data += chunk
    try:
        return await run_in_threadpool(qml.upload, bytes(data))
    except Refused as error:
        raise HTTPException(422, str(error)) from error


class AddedPicture(BaseModel):
    picture: int


@router.post("/{uid}/pictures", status_code=201)
async def upload_picture(uid: UUID, request: Request, catalogue: OpenCatalogue) -> AddedPicture:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > pictures.MAX_BYTES:
            raise HTTPException(413, "Choose a picture of at most 5 MB.")
        data += chunk
    answer = await run_in_threadpool(pictures.prepare, bytes(data))
    with catalogue.write() as db:
        row = store.find(db, str(uid))
        with changes.recorded(db, "map-picture", name=row["name"]):
            key = db.execute(
                "INSERT INTO map_picture(map_id,width,height,pixels) VALUES(?,?,?,?)",
                (row["id"], answer["width"], answer["height"], answer["pixels"]),
            ).lastrowid
    assert key
    return AddedPicture(picture=key)


class Newest:
    """The newest number of each channel."""

    def __init__(self) -> None:
        self.numbers: dict[str, int] = {}
        self.lock = threading.Lock()

    def arrived(self, channel: str, number: int) -> Callable[[], bool]:
        with self.lock:
            if len(self.numbers) > 1000:
                self.numbers.clear()
            self.numbers[channel] = max(number, self.numbers.get(channel, number))
        return lambda: self.numbers.get(channel) == number


newest = Newest()


def frame_in(document: MapDocument, frame: str) -> MapFrame:
    found = next((one for one in document.frames if one.id == frame), None)
    if found is None:
        raise NotThere(f"There is no map {frame} on this page.")
    return found


def prepared(
    layers: Layers, layer: Layer, order: Order, still_wanted: Callable[[], bool]
) -> Prepared:
    if isinstance(layer, model.ReliefLayer):
        return Prepared("none")
    if isinstance(layer, FootprintLayer):
        return layers.footprints([str(uid) for uid in layer.datasets], order)
    return layers.prepare(str(layer.dataset), order, still_wanted, layer=layer)


class Pick(PageRequest):
    frame: Id
    x: model.Share
    y: model.Share


@router.post("/draw/location", operation_id="mapLocation")
def map_location(wanted: Pick, catalogue: OpenCatalogue) -> model.Location:
    part = frame_in(wanted.document, wanted.frame)
    with catalogue.read() as db:
        systems = store.systems(db, wanted.document)
    try:
        return notes.location(pages.views(wanted.document, systems)[part.id], wanted.x, wanted.y)
    except ValueError as exc:
        raise Refused(str(exc)) from exc


@router.post("/draw/frame", operation_id="drawFrame")
def draw_frame(
    wanted: FrameRequest, catalogue: OpenCatalogue, layers: RunningLayers
) -> FramePicture:
    """One map of a page as a picture, drawn as it will be printed."""
    still_wanted = newest.arrived(wanted.channel, wanted.number)
    map_frame = frame_in(wanted.document, wanted.frame)
    with catalogue.read() as db:
        systems = store.systems(db, wanted.document)
    try:
        found = pages.views(wanted.document, systems)
        frame = found[map_frame.id]
        dpi = wanted.pixels / (frame.width / draw.INCH)
        draw.size_in_pixels(frame.width, frame.height, dpi)  # before layers are made for it
        north, places = frame.north(), frame.places()
    except ValueError as error:
        raise Refused(str(error)) from error
    answer = FramePicture(
        image=None, crs=frame.crs, crs_name=frames.name_of(frame.crs), centre=frame.centre,
        scale=frame.scale, width=frame.width, height=frame.height, places=places,
        north=north, problems=[], partial=[],
    )  # fmt: skip
    if not still_wanted():
        return answer
    order = Order(frame, dpi)
    shown = wanted.document.shown(map_frame)
    with ThreadPoolExecutor(PREPARING) as pool:
        ready = list(pool.map(lambda one: prepared(layers, one, order, still_wanted), shown))
    if not still_wanted():
        return answer
    download = fetch.Download(catalogue.path.parent, wanted.online, still_wanted)
    for i, layer in enumerate(shown):
        if isinstance(layer, model.ReliefLayer):
            shade = layers.basemap("relief", order, download)
            ready[i] = (
                shade if shade.file else Prepared("none", problem="Terrain tiles unavailable here.")
            )
    for layer, done in zip(shown, ready, strict=True):
        if done.problem:
            answer.problems.append(
                LayerProblem(layer=layer.id, problem=done.problem, passing=done.passing)
            )
        if done.partial:
            answer.partial.append(layer.id)

    base = None
    if map_frame.role != "locator" and map_frame.basemap != "none":
        base = layers.basemap(
            map_frame.basemap,
            order,
            download,
        )
        answer.background_problem = base.problem

    def page(sheet: draw.Sheet) -> None:
        answer.omitted = pages.draw_frame(
            sheet,
            frame,
            map_frame,
            list(zip(shown, ready, strict=True)),
            wanted.document.font,
            pages.extents(wanted.document, found, map_frame),
            base,
        )

    pixels = np.vstack(
        list(draw.strips(page, frame.width, frame.height, order.dpi, background=None))
    )
    out = io.BytesIO()
    Image.fromarray(pixels, "RGBA").save(out, "WEBP", quality=90, method=2)
    answer.image = base64.b64encode(out.getvalue()).decode("ascii")
    return answer


@router.post("/draw/page", operation_id="drawPage")
def draw_page(wanted: PageRequest, catalogue: OpenCatalogue) -> PageLayout:
    """Where maps and elements lie, with a drawing of each element."""
    with catalogue.read() as db:
        systems = store.systems(db, wanted.document)
        info = store.details(db, wanted.document, wanted.name)
    try:
        found = pages.layout(wanted.document, systems, info)
    except ValueError as error:
        raise Refused(str(error)) from error

    def part(key: str, svg: str | None = None) -> PlacedPart:
        where = found.placed[key]
        return PlacedPart(id=key, x=where.x, y=where.y, width=where.width, height=where.height,
                          svg=svg)  # fmt: skip

    return PageLayout(
        grids={
            key: PlacedPart(
                id=key,
                x=found.placed[key].x - grid.PAD,
                y=found.placed[key].y - grid.PAD,
                width=overlay.width,
                height=overlay.height,
                svg=overlay.svg(),
            )
            for key, overlay in found.grids.items()
        },
        legends={
            e.id: [
                LegendItem(key=r.key, layer=r.layer.id, name=r.name, visible=r.visible)
                for r in legend.entries(wanted.document.legend_layers(), e)
            ]
            for e in wanted.document.elements
            if isinstance(e, model.Legend)
        },
        frames=[part(one.id) for one in wanted.document.frames],
        elements=[part(key, picture.svg()) for key, picture in found.drawn.items()],
    )


@router.post("/fit", operation_id="fitMap")
def fit_map(wanted: FitRequest, catalogue: OpenCatalogue) -> Fitted:
    """Centre and round scale that show the whole of some layers."""
    map_frame = frame_in(wanted.document, wanted.frame)
    chosen = (
        wanted.document.shown(map_frame)
        if wanted.layers is None
        else [layer for layer in wanted.document.layers if layer.id in wanted.layers]
    )
    uids = [str(uid) for layer in chosen if not isinstance(layer,model.ReliefLayer) for uid in (
        layer.datasets if isinstance(layer, FootprintLayer) else [layer.dataset])]  # fmt: skip
    with catalogue.read() as db:
        rows = db.execute(
            f"""SELECT f.shape FROM footprint_part f JOIN dataset d ON d.id = f.dataset_id
                WHERE d.uid IN ({",".join("?" * len(uids))})""",
            uids,
        ).fetchall()
        systems = store.systems(db, wanted.document)
    if not rows:
        raise Refused("None of these layers has a known place.")
    area = around(shapely.bounds(shapely.from_wkb([row[0] for row in rows])))
    box = map_frame.box
    centre, width = frames.middle_of(area)
    crs = map_frame.crs or frames.automatic(centre, width, systems)
    found, scale = frames.fit(area, crs, box.width, box.height)
    return Fitted(centre=found, scale=scale, crs=crs)


# ---------- exporting ----------


class ExportRequest(BaseModel):
    map: UUID
    wishes: Wishes = Wishes()


@router.post("/check", operation_id="checkMap")
def check_map(wanted: ExportRequest, catalogue: OpenCatalogue) -> list[check.Finding]:
    with catalogue.read() as db:
        opened = store.opened(db, str(wanted.map))
        return check.findings(db, opened.document, wanted.wishes.dpi, opened.name)


class ExportProblem(BaseModel):
    layer: str
    problem: str


class ExportState(BaseModel):
    uid: str
    name: str  # of the map
    state: Literal["running", "ready", "failed", "cancelled"]
    total: int
    done: int
    problem: str | None
    problems: list[ExportProblem]  # layers that could not be drawn; the rest is there
    dpi: float  # of the pictures in it
    file: str | None
    size: int | None


def export_state(progress: Progress) -> ExportState:
    file = progress.file if progress.state == "ready" else None
    return ExportState(
        uid=progress.uid, name=progress.name, state=progress.state, total=progress.total,
        done=progress.done, problem=progress.problem, dpi=progress.dpi,
        problems=[ExportProblem(layer=layer, problem=why) for layer, why in progress.problems],
        file=file.name if file else None, size=file.stat().st_size if file else None,
    )  # fmt: skip


@router.post("/export", operation_id="exportMap", status_code=202)
def export_map(wanted: ExportRequest, exports: RunningExports) -> ExportState:
    """Begins to write the file of a saved map. The answer has the number to follow it with.
    Others on the network may export too: the file shows only what the map shows."""
    return export_state(exports.begin(str(wanted.map), wanted.wishes))


@router.get("/exports/{uid}", operation_id="getExport")
def get_export(uid: UUID, exports: RunningExports) -> ExportState:
    return export_state(exports.get(str(uid)))


@router.delete("/exports/{uid}", operation_id="cancelExport", status_code=204)
def cancel_export(uid: UUID, exports: RunningExports) -> None:
    exports.cancel(str(uid))


@router.get("/exports/{uid}/file", operation_id="fetchExport", response_class=FileResponse)
def fetch_export(uid: UUID, exports: RunningExports) -> FileResponse:
    progress = exports.get(str(uid))
    if progress.state != "ready" or progress.file is None:
        raise Refused("The file is not ready yet.")
    name = quote(progress.file.name, safe="")
    kind = {
        ".zip": "application/zip",
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpeg": "image/jpeg",
        ".svg": "image/svg+xml",
        ".tiff": "image/tiff",
    }[progress.file.suffix]
    return FileResponse(
        progress.file,
        media_type=kind,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )


@router.get("", operation_id="listMaps")
def list_maps(catalogue: OpenCatalogue) -> list[MapEntry]:
    with catalogue.read() as db:
        return store.listed(db)


@router.post("", operation_id="addMap", status_code=201)
def add_map(new: NewMap, catalogue: OpenCatalogue) -> MadeMap:
    name = store.checked_name(new.name)
    if any(isinstance(item, model.Logo) and item.picture for item in new.document.elements):
        raise Refused("Add a logo after making the map.")
    with catalogue.write() as db, changes.recorded(db, "map-made", name=name) as batch:
        uid = store.add(db, name, new.document, new.project)
    return MadeMap(uid=uid, name=name, changed=1, undo=batch.id)


@router.post("/from-datasets", operation_id="makeMap", status_code=201)
def make_map(
    wanted: FromDatasets, catalogue: OpenCatalogue, engine: SearchEngine, layers: RunningLayers
) -> MadeMap:
    """A new map that shows these datasets, fitted to them, with title, scale bar and north
    arrow. Without datasets, an empty one."""
    with catalogue.read() as db:
        ids = wanted.what.resolve(db, engine) if wanted.what else []
        name, document = templates.starting(db, ids, [], layers.first)
        document = templates.fitted(db, document, store.systems(db, document))
    with catalogue.write() as db, changes.recorded(db, "map-made", name=name) as batch:
        uid = store.add(db, name, document, wanted.project)
    return MadeMap(uid=uid, name=name, changed=1, undo=batch.id)


@router.post("/{uid}/layers", operation_id="addToMap")
def add_to_map(
    uid: UUID,
    wanted: MoreLayers,
    catalogue: OpenCatalogue,
    engine: SearchEngine,
    layers: RunningLayers,
) -> Saved:
    """Puts datasets on a map, above what it shows. Not a step in the list of changes: the
    composer undoes it like any other change of the content."""
    with catalogue.read() as db:
        row = store.find(db, str(uid))
        document = templates.added(
            db, model.read(row["document"]), wanted.what.resolve(db, engine), layers.first
        )
    with catalogue.write() as db:
        return store.save(db, str(uid), document, wanted.revision or row["revision"])


@router.get("/{uid}", operation_id="getMap")
def get_map(uid: UUID, catalogue: OpenCatalogue) -> OpenedMap:
    with catalogue.read() as db:
        return store.opened(db, str(uid))


SMALL = 360  # pixels of the longer side of a picture in the list of maps
MOST_KEPT = 200
kept: OrderedDict[tuple[str, int], bytes] = OrderedDict()
one_by_one = threading.Lock()


@router.get("/{uid}/picture", operation_id="mapPicture", response_class=Response)
def map_picture(uid: UUID, catalogue: OpenCatalogue, layers: RunningLayers) -> Response:
    """The page, small, for the list. Its address changes with every change of the map."""
    with catalogue.read() as db:
        opened = store.opened(db, str(uid))
        systems = store.systems(db, opened.document)
        info = store.details(db, opened.document, opened.name)
    key = (str(uid), opened.revision)
    with one_by_one:
        if key not in kept:
            try:
                data, is_passing = snapshot(opened.document, systems, info, layers, SMALL)
            except ValueError as error:
                raise Refused(str(error)) from error
            if is_passing:  # as while a drive is away
                return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})
            kept[key] = data
            while len(kept) > MOST_KEPT:
                kept.popitem(last=False)
        data = kept[key]
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=600"})


@router.put("/{uid}", operation_id="saveMap")
def save_map(uid: UUID, new: MapChanges, catalogue: OpenCatalogue) -> Saved:
    """Not a step in the list of changes: the composer saves by itself, all the time (ADR 15)."""
    with catalogue.write() as db:
        return store.save(db, str(uid), new.document, new.revision)


@router.patch("/{uid}", operation_id="renameMap")
def rename_map(uid: UUID, new: MapName, catalogue: OpenCatalogue) -> Change:
    name = store.checked_name(new.name)
    with catalogue.write() as db:
        old = store.find(db, str(uid))["name"]
        if old == name:
            return Change(changed=0, undo=None)
        with changes.recorded(db, "map-renamed", old=old, new=name) as batch:
            store.rename(db, str(uid), name)
    return outcome(1, batch)


@router.delete("/{uid}", operation_id="removeMap")
def remove_map(uid: UUID, catalogue: OpenCatalogue) -> Change:
    return remove_maps(SomeMaps(maps=[uid]), catalogue)


def described(names: list[str], **more: str | None) -> dict[str, Any]:
    """How the list of changes names one map or several."""
    return {"name": names[0], "count": len(names), **more}


@router.post("/remove", operation_id="removeMaps")
def remove_maps(wanted: SomeMaps, catalogue: OpenCatalogue) -> Change:
    with catalogue.write() as db:
        about = described(store.names(db, wanted.uids()))
        with changes.recorded(db, "map-removed", **about) as batch:
            done = store.remove(db, wanted.uids())
    return outcome(done, batch)


@router.post("/move", operation_id="moveMaps")
def move_maps(wanted: MapMove, catalogue: OpenCatalogue) -> Change:
    """Puts maps into a project, or takes them out."""
    with catalogue.write() as db:
        projects.check(db, wanted.project)
        project = None if wanted.project is None else projects.trail(db, wanted.project)[-1]
        about = described(store.names(db, wanted.uids()), project=project)
        with changes.recorded(db, "map-moved", **about) as batch:
            done = store.move(db, wanted.uids(), wanted.project)
    return outcome(done, batch)


@router.post("/{uid}/copy", operation_id="copyMap", status_code=201)
def copy_map(uid: UUID, catalogue: OpenCatalogue) -> MadeMap:
    with catalogue.write() as db:
        old = store.find(db, str(uid))["name"]
        with changes.recorded(db, "map-copied", name=old) as batch:
            made, name = store.copy(db, str(uid))
    return MadeMap(uid=made, name=name, changed=1, undo=batch.id)
