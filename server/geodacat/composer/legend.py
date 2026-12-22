"""Legend content is a projection of the document. No reader or catalogue needed."""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

from geodacat.composer import draw, paint, rasters
from geodacat.composer import model as m

GROUP = "\u2009"  # a thin space between groups of digits, as in the scale


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    layer: m.Layer
    colour: str | None = None
    header: bool = False
    ramp: m.RasterStyle | None = None
    visible: bool = True
    category: m.Category | None = None


def entries(layers: Sequence[m.Layer], legend: m.Legend) -> list[Row]:
    edits = {item.key: item for item in legend.entries}
    order = {key: i for i, key in enumerate(edits)}

    def adjusted(row: Row) -> Row:
        item = edits.get(row.key)
        if item:
            return replace(row, name=item.name or row.name, visible=item.visible)
        return row

    result = []
    for layer in sorted(layers, key=lambda layer: order.get(layer.id, len(order))):
        if not (layer.in_legend and layer.visible and layer.opacity):
            continue
        base = layer.id
        children: list[Row] = []
        ramp = None
        if isinstance(layer, m.VectorLayer) and layer.style.by:
            by = layer.style.by
            prefix = f"{base}/{by.field}/{by.method}/"
            for category in [*by.classes, by.other]:
                if category and category.visible:
                    children.append(
                        Row(
                            prefix + category.value,
                            category.name or category.value,
                            layer,
                            category.colour,
                            category=category,
                        )
                    )
            if not children:
                continue
        if isinstance(layer, m.RasterLayer) and layer.style:
            style = layer.style
            if style.mode == "classes":
                for swatch in style.classes:
                    if swatch.visible:
                        children.append(
                            Row(
                                f"{base}/{style.bands[0]}/{swatch.value}",
                                swatch.name or f"{swatch.value:.10g}",
                                layer,
                                swatch.colour,
                            )
                        )
                if not children:
                    continue
            elif style.mode != "rgb" and not style.sun:
                ramp = style
        result.append(
            adjusted(Row(base, layer.name or base, layer, header=bool(children or ramp), ramp=ramp))
        )
        result.extend(
            adjusted(row) for row in sorted(children, key=lambda r: order.get(r.key, len(order)))
        )
    return result


def said(value: float, span: float) -> str:
    """As exact as the range deserves: 32 for heights up to 429, 0.12 for an index."""
    places = max(0, 1 - math.floor(math.log10(span))) if span > 0 else 2
    text = f"{value:,.{places}f}".replace(",", GROUP)
    if places:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def sample(sheet: draw.Sheet, row: Row) -> None:
    layer = row.layer
    with sheet.layer(layer.opacity, layer.blend):
        square = np.array([[0, -2], [10, -2], [10, 2], [0, 2]])
        if isinstance(layer, (m.RasterLayer, m.ReliefLayer)):
            if row.colour:
                sheet.fill((0, -2, 10, 4), row.colour)
        elif isinstance(layer, m.FootprintLayer):
            paint.areas(sheet, [[square]], layer.style)
        else:
            style = (
                paint.symbol(layer.style, row.colour, row.category) if row.colour else layer.style
            )
            if layer.geometry in ("area", "mixed"):
                paint.areas(sheet, [[square]], style.area)
            if layer.geometry in ("line", "mixed"):
                sheet.lines([np.array([[0, 0], [10, 0]])], paint.line_of(style.line))
            if layer.geometry in ("point", "mixed"):
                paint.marks(sheet, np.array([[5, 0]]), style.point)


def bar(
    sheet: draw.Sheet,
    style: m.RasterStyle,
    vertical: bool,
    length: float,
    look: draw.Lettering,
    opacity: float,
) -> None:
    low, high = style.ranges[0]
    middle = style.middle
    values = np.linspace(low, high, 361)
    colours = rasters.colour(style, values.reshape(1, -1))
    pixels = np.dstack([colours, np.full((1, len(values)), 255, dtype=np.uint8)])
    with sheet.layer(opacity):
        if vertical:
            sheet.picture(pixels[:, ::-1].transpose(1, 0, 2).copy(), (0, 0, 4, length), False)
        else:
            sheet.picture(pixels, (0, 0, length, 4), False)
    ticks = [(0.0, low), (1.0, high)]
    if middle is not None:
        fraction = (middle - low) / (high - low)
        if 0.25 < fraction < 0.75:
            ticks.append((fraction, middle))
    for pos, value in ticks:
        if vertical:
            sheet.text(
                6, (1 - pos) * length + look.size * draw.POINT * 0.35, said(value, high - low), look
            )
        else:
            align: draw.Align = "left" if pos == 0 else "right" if pos == 1 else "middle"
            sheet.text(
                pos * length,
                5 + look.size * draw.POINT,
                said(value, high - low),
                replace(look, align=align),
            )


def layout(
    element: m.Legend, layers: Sequence[m.Layer], font: str, sheet: draw.Sheet
) -> tuple[float, float, draw.Page] | None:
    visible = []
    show = True
    for row in entries(layers, element):
        if row.key == row.layer.id:
            show = row.visible
        if show and row.visible:
            visible.append(row)
    if not visible:
        return None
    columns = min(element.columns, len(visible))
    each = (len(visible) + columns - 1) // columns
    normal = draw.Lettering(element.size, element.colour, font=font)
    em = element.size * draw.POINT
    step = max(6.0, em * 1.6)
    length = max(32.0, em * 13)
    positions: list[tuple[Row, float, float, draw.Lettering, bool]] = []
    x = 3.0
    height = 0.0
    for start in range(0, len(visible), each):
        y = 3.0
        width = 0.0
        for row in visible[start : start + each]:
            look = replace(normal, bold=row.header)
            symbol = not row.header and (
                not isinstance(row.layer, m.RasterLayer) or row.colour is not None
            )
            width = max(width, sheet.width(row.name, look) + (13 if symbol else 0))
            positions.append((row, x, y + step / 2, look, symbol))
            y += step
            if row.ramp:
                width = max(width, length)
                y += length + em if element.vertical else 7 + em
        height = max(height, y + 3)
        x += width + 6
    total = x - 3

    def paint_legend(target: draw.Sheet) -> None:
        target.fill((0, 0, total, height), "#ffffff")
        for one, left, middle, letters, has_symbol in positions:
            target.pen.save()
            target.pen.translate(left, middle)
            if has_symbol:
                with target.inside((-0.5, -step / 2, 11, step)):
                    sample(target, one)
            target.text(13 if has_symbol else 0, 0.35 * em, one.name, letters)
            if one.ramp:
                target.pen.translate(0, step / 2 + (0.5 * em if element.vertical else 0))
                bar(target, one.ramp, element.vertical, length, normal, one.layer.opacity)
            target.pen.restore()

    return total, height, paint_legend
