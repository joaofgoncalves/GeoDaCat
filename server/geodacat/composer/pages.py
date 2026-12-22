"""Puts maps and elements on the page, and draws the page or one of its maps."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from geodacat.composer import draw, frames, grid, labels, notes, outline, paint, store
from geodacat.composer.basemaps import streets
from geodacat.composer.draw import Sheet
from geodacat.composer.elements import Drawn, credit_box, credits, drawn
from geodacat.composer.frames import Frame
from geodacat.composer.model import (
    Box,
    Credits,
    Element,
    FootprintLayer,
    Layer,
    MapDocument,
    MapFrame,
    PageSetup,
    ReliefLayer,
    ScaleBar,
    VectorLayer,
)
from geodacat.composer.service import Prepared


@dataclass(frozen=True)
class Placed:
    """Where something lies on the page, in millimetres from its top left corner."""

    x: float
    y: float
    width: float
    height: float

    @property
    def box(self) -> tuple[float, float, float, float]:
        return self.x, self.y, self.width, self.height


def place(box: Box, width: float, height: float, page: PageSetup) -> Placed:
    """The anchor is a point of the area inside the margins. Offsets lead towards the middle of
    the page; from the middle itself, right and down."""
    margin = page.margin
    inner_width, inner_height = page.width - 2 * margin, page.height - 2 * margin
    side, _, end = box.anchor.partition("-")
    across = end or ("" if side in ("top", "bottom") else side)
    down = side if side in ("top", "bottom") else ""
    if across == "left":
        x = margin + box.dx
    elif across == "right":
        x = margin + inner_width - width - box.dx
    else:
        x = margin + (inner_width - width) / 2 + box.dx
    if down == "top":
        y = margin + box.dy
    elif down == "bottom":
        y = margin + inner_height - height - box.dy
    else:
        y = margin + (inner_height - height) / 2 + box.dy
    return Placed(x, y, width, height)


def frame_of(map_frame: MapFrame, systems: Sequence[str]) -> Frame:
    """`systems` are those of the layers, top first, for a map that chooses its own."""
    box = map_frame.box
    width = box.width / 1000 * map_frame.scale / 1000  # kilometres on the ground
    crs = map_frame.crs or frames.automatic(map_frame.centre, width, list(systems))
    return Frame(crs, map_frame.centre, map_frame.scale, box.width, box.height)


@dataclass(frozen=True)
class Layout:
    frames: dict[str, Frame]
    placed: dict[str, Placed]  # maps and elements
    drawn: dict[str, Drawn]  # elements only
    grids: dict[str, Drawn]
    credits: str = ""  # what has to stand on the page


def bounded(picture: Drawn, element: Element, page: PageSetup) -> Drawn:
    """Keep automatic text and legends within the available space. Never rescale a ruler."""
    box = element.box
    w = page.width - 2 * page.margin
    h = page.height - 2 * page.margin
    pad = 1.5 if element.panel else 0.0
    if isinstance(element, ScaleBar):
        factor = 1.0
    else:
        width = min(w, box.width or w)
        height = min(h, box.height or h)
        pad = min(pad, width / 5, height / 5)
        factor = min(
            1.0,
            (width - 2 * pad) / max(0.001, picture.width),
            (height - 2 * pad) / max(0.001, picture.height),
        )
    if factor == 1 and not pad:
        return picture
    wide, high = picture.width * factor + 2 * pad, picture.height * factor + 2 * pad

    def paint_box(sheet: Sheet) -> None:
        if pad:
            sheet.fill((0, 0, wide, high), "#ffffff")
        sheet.pen.save()
        sheet.pen.translate(pad, pad)
        sheet.pen.scale(factor, factor)
        picture.paint(sheet)
        sheet.pen.restore()

    return Drawn(wide, high, paint_box)


def views(document: MapDocument, systems: Sequence[str]) -> dict[str, Frame]:
    found = {one.id: frame_of(one, systems) for one in document.frames if one.role != "locator"}
    for item in document.frames:
        if item.linked_to:
            parent = found[item.linked_to]
            found[item.id] = frame_of(
                item.model_copy(update={"centre": parent.centre, "scale": parent.scale}), systems
            )
    for item in document.frames:
        if item.role == "locator" and item.parent:
            found[item.id] = outline.locator(
                found[item.parent], item.scope, item.box.width, item.box.height
            )
    return found


def extents(document: MapDocument, found: dict[str, Frame], item: MapFrame) -> list[Frame]:
    if item.role == "locator" and item.parent:
        return [found[item.parent]]
    return [
        found[one.id] for one in document.frames if one.role == "detail" and one.parent == item.id
    ]


def layout(
    document: MapDocument, systems: Sequence[str], details: store.Details | None = None
) -> Layout:
    found = views(document, systems)
    placed = {one.id: place(one.box, one.box.width, one.box.height, document.page)
              for one in document.frames}  # fmt: skip
    pictures: dict[str, Drawn] = {}
    sheet = draw.measuring()
    for element in document.elements:
        picture = drawn(element, document.font, found, sheet, document.legend_layers(), details)
        if picture is not None:
            picture = bounded(picture, element, document.page)
            pictures[element.id] = picture
            placed[element.id] = place(element.box, picture.width, picture.height, document.page)
    content = credits(document, others=details.web if details else ())
    if content:
        item = next((e for e in document.elements if isinstance(e, Credits) and e.visible), None)
        if item is None:
            key = "auto-credits"
            while key in placed or any(e.id == key for e in document.elements):
                key += "x"
            item = Credits(id=key)
        picture = credit_box(document, sheet, item, content)
        pictures[item.id] = picture
        where = place(item.box, picture.width, picture.height, document.page)
        if item.box == Credits(id=item.id).box:
            # Try the open strip below the panels before covering part of a map.
            maps = [placed[f.id] for f in document.frames if f.role == "map"]
            if maps:
                bottom = max(p.y + p.height for p in maps)
                start = bottom + (grid.PAD if any(f.grid for f in document.frames) else 0)
                end = min(
                    (p.y for p in placed.values() if p.y >= bottom),
                    default=document.page.height - document.page.margin,
                )
                y = start if start + picture.height <= end else bottom - picture.height - 0.8
                where = Placed(document.page.margin, y, picture.width, picture.height)
        placed[item.id] = Placed(
            max(0, min(document.page.width - picture.width, where.x)),
            max(0, min(document.page.height - picture.height, where.y)),
            picture.width,
            picture.height,
        )
    grids = {
        f.id: grid.overlay(found[f.id], f.grid, document.font) for f in document.frames if f.grid
    }
    return Layout(found, placed, pictures, grids, content)


def draw_frame(
    sheet: Sheet,
    frame: Frame,
    map_frame: MapFrame,
    layers: Sequence[tuple[Layer, Prepared]],
    font: str = draw.FONT,
    marks: Sequence[Frame] = (),
    base: Prepared | None = None,
) -> dict[str, int]:
    """The map with its top left corner at 0, 0. `layers` are top first, as in the document."""
    box = (0.0, 0.0, frame.width, frame.height)
    with sheet.inside(box):
        if map_frame.role == "locator":
            outline.background(sheet, frame)
            layers = []
        if map_frame.role == "detail":
            sheet.fill(box, "#ffffff")
        if base and base.file and base.kind == "raster":
            paint.raster(sheet, base.file, box)
        elif base and base.file:
            streets.streets(sheet, frame, base.file, map_frame.basemap)
        elif map_frame.basemap != "none" and map_frame.role != "locator":
            outline.background(sheet, frame)
        selected: dict[str, paint.Shapes] = {}
        for layer, prepared in reversed(layers):
            if not layer.visible or prepared.file is None:
                continue
            if prepared.selected is not None and isinstance(layer, VectorLayer):
                shapes = paint.Shapes.load(prepared.file)
                if prepared.fade:
                    with sheet.layer(layer.opacity * 0.2, layer.blend):
                        paint.vector(sheet, shapes.subset(prepared.selected, False), layer.style)
                selected[layer.id] = shapes.subset(prepared.selected)
                with sheet.layer(layer.opacity, layer.blend):
                    paint.vector(sheet, selected[layer.id], layer.style)
                continue
            with sheet.layer(layer.opacity, layer.blend):
                draw_layer(sheet, layer, prepared.file, prepared.part or box, frame.scale)
        placement = labels.Placement(frame.width, frame.height)
        omitted: dict[str, int] = {}
        for layer, prepared in layers:
            if (
                not isinstance(layer, VectorLayer)
                or not layer.visible
                or not prepared.file
                or not layer.opacity
            ):
                continue
            settings = layer.style.labels
            if settings:
                look = draw.Lettering(settings.size, settings.colour, font=font, halo=settings.halo)
                placed, omitted[layer.id] = placement.place(
                    sheet,
                    selected.get(layer.id, paint.Shapes.load(prepared.file)),
                    layer.style,
                    look,
                )
                with sheet.layer(layer.opacity, layer.blend):
                    for label in placed:
                        sheet.label(label.x, label.y, label.angle, label.text, look)
        if base and base.file and base.kind == "vector" and map_frame.place_names:
            streets.names(sheet, base.file, placement, map_frame.basemap, font)
        for other in marks:
            outline.extent(sheet, frame, other)
        notes.draw_notes(sheet, frame, map_frame.notes, font)
        if map_frame.letter:
            look = draw.Lettering(size=10, bold=True, font=font)
            width = sheet.width(map_frame.letter, look) + 4
            sheet.fill((1.5, 1.5, width, 6), "#ffffff")
            sheet.text(3.5, 5.8, map_frame.letter, look)
    if map_frame.border:
        width = map_frame.border.width
        inside = (width / 2, width / 2, frame.width - width, frame.height - width)
        sheet.frame(inside, paint.line_of(map_frame.border))
    return omitted


def draw_layer(
    sheet: Sheet, layer: Layer, file: Path, box: tuple[float, ...], scale: float = 1
) -> None:
    if isinstance(layer, VectorLayer):
        paint.vector(sheet, paint.Shapes.load(file), layer.style)
    elif isinstance(layer, FootprintLayer):
        paint.outlines(sheet, paint.Shapes.load(file), layer.style)
    elif isinstance(layer, ReliefLayer):
        paint.raster(sheet, file, (box[0], box[1], box[2], box[3]))
    else:
        left, top, width, height = box
        paint.raster(sheet, file, (left, top, width, height), layer.style, scale)


def draw_page(
    sheet: Sheet, document: MapDocument, found: Layout,
    layers: Mapping[str, Sequence[tuple[Layer, Prepared]]],
    bases:Mapping[str,Prepared]|None=None,
) -> None:  # fmt: skip
    """The whole page. `layers` hold, for every map, its prepared layers."""
    for map_frame in document.frames:
        where = found.placed[map_frame.id]
        sheet.pen.save()
        sheet.pen.translate(where.x, where.y)
        draw_frame(
            sheet,
            found.frames[map_frame.id],
            map_frame,
            layers.get(map_frame.id, []),
            document.font,
            extents(document, found.frames, map_frame),
            bases.get(map_frame.id) if bases else None,
        )
        if overlay := found.grids.get(map_frame.id):
            sheet.pen.translate(-grid.PAD, -grid.PAD)
            overlay.paint(sheet)
        sheet.pen.restore()
    for key, picture in found.drawn.items():
        where = found.placed[key]
        sheet.pen.save()
        sheet.pen.translate(where.x, where.y)
        picture.paint(sheet)
        sheet.pen.restore()
