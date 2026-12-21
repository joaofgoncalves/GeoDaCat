"""Place labels in frame millimetres. One collision index covers all visible layers."""

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import shapely

from geodacat.composer import draw, paint
from geodacat.composer.model import VectorStyle

Box = tuple[float, float, float, float]  # left, top, right, bottom
CELL = 10


def overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


@dataclass(frozen=True)
class Label:
    text: str
    x: float
    y: float
    angle: float
    box: Box


class Placement:
    def __init__(self, width: float, height: float) -> None:
        self.width, self.height = width, height
        self.cells: dict[tuple[int, int], list[Box]] = defaultdict(list)

    def reserve(self, box: Box) -> bool:
        left, top, right, bottom = box
        if left < 0 or top < 0 or right > self.width or bottom > self.height:
            return False
        cells = [
            (x, y)
            for x in range(int(left / CELL), int(right / CELL) + 1)
            for y in range(int(top / CELL), int(bottom / CELL) + 1)
        ]
        if any(overlap(box, b) for cell in cells for b in self.cells[cell]):
            return False
        for cell in cells:
            self.cells[cell].append(box)
        return True

    def place(
        self, sheet: draw.Sheet, shapes: paint.Shapes, style: VectorStyle, look: draw.Lettering
    ) -> tuple[list[Label], int]:
        accepted: list[Label] = []
        todo: list[tuple[float, str, str, Any]] = []
        for kind, group in (
            ("point", shapes.points),
            ("line", shapes.lines),
            ("area", shapes.areas),
        ):
            for i, parts in enumerate(group.each()):
                text = " ".join(group.labels[i].replace("\0", "").split())[:200]
                if not text:
                    continue
                if style.by:
                    entry = paint.class_of(style.by, group.values[i])
                    if not entry or not entry.visible:
                        continue
                if kind == "point":
                    todo.append((style.point.size, kind, text, parts[0][0]))
                elif kind == "line":
                    line = max((shapely.LineString(p) for p in parts), key=lambda p: p.length)
                    todo.append((line.length, kind, text, line))
                else:
                    area = shapely.Polygon(parts[0], parts[1:])
                    todo.append((math.sqrt(area.area), kind, text, area))
        largest: set[str] = set()
        for size, kind, text, shape in sorted(todo, key=lambda item: -item[0]):
            width, height = sheet.label_size(text, look)
            angle = 0.0
            if kind == "point":
                dx, dy = (width + size) / 2 + 0.4, (height + size) / 2 + 0.4
                places = [
                    (shape[0] + u * dx, shape[1] + v * dy)
                    for u, v in ((1, -1), (1, 1), (-1, -1), (-1, 1))
                ]
            elif kind == "line":
                if size < width:
                    continue
                middle = shape.interpolate(size / 2)
                a, b = (shape.interpolate((size + d * width) / 2) for d in (-1, 1))
                angle = math.atan2(b.y - a.y, b.x - a.x)
                if abs(angle) > math.pi / 2:
                    angle -= math.copysign(math.pi, angle)
                places = [(middle.x, middle.y)]
            else:
                point = shape.representative_point()
                places = [(point.x, point.y)]
            c, s = abs(math.cos(angle)), abs(math.sin(angle))
            half_x, half_y = (width * c + height * s) / 2, (height * c + width * s) / 2
            for x, y in places:
                box = (x - half_x, y - half_y, x + half_x, y + half_y)
                if kind == "area":
                    if text in largest and not shape.covers(shapely.box(*box)):
                        continue
                    largest.add(text)
                if self.reserve(box):
                    accepted.append(Label(text, x, y, angle, box))
                    break
        return accepted, len(todo) - len(accepted)
