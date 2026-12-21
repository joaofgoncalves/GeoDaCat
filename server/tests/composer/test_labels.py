from itertools import combinations
from pathlib import Path

import numpy as np
import shapely

from geodacat.composer import draw, labels, paint, prepare
from geodacat.composer.model import VectorStyle


def test_labels_share_the_page_without_touching(tmp_path: Path) -> None:
    shapes = [shapely.Point(20, 20)] * 12 + [
        shapely.LineString([(10, 45), (55, 32)]),
        shapely.box(65, 20, 90, 45),
        shapely.box(70, 50, 71, 51),
    ]
    text = ["São João"] * 12 + ["Δρόμος", "Wood", "Wood"]
    file = tmp_path / "labels.npz"
    prepare.save(file, np.array(shapes), np.arange(len(shapes)), labels=np.array(text))
    with np.load(file, allow_pickle=False) as data:
        assert data["point_labels"].dtype == np.uint8
    layer = paint.Shapes.load(file)
    assert layer.lines.labels == ["Δρόμος"]
    placement = labels.Placement(100, 65)
    letters = draw.Lettering(8, halo="#ffffff")
    found, omitted = placement.place(draw.measuring(), layer, VectorStyle(), letters)
    assert omitted + len(found) == len(text) and omitted > 0
    assert sum(one.text == "Wood" for one in found) == 1
    assert any(one.angle < 0 for one in found)
    assert sum(one.text == "São João" for one in found) == 4
    for a, b in combinations(found, 2):
        assert not labels.overlap(a.box, b.box)
    again, skipped = placement.place(draw.measuring(), layer, VectorStyle(), letters)
    assert not again and skipped == len(text)

    def page(sheet: draw.Sheet) -> None:
        for one in found:
            sheet.label(one.x, one.y, one.angle, one.text, letters)

    assert draw.pdf(page, 100, 65, "Labels")


def test_labels_have_the_same_boxes_on_screen_and_in_exports() -> None:
    sizes: list[tuple[float, float]] = []

    def measure(sheet: draw.Sheet) -> None:
        sizes.append(sheet.label_size("Parcel 18-22", draw.Lettering(9, halo="#ffffff")))

    draw.pdf(measure, 100, 65)
    draw.png(measure, 100, 65, 150)
    draw.png(measure, 100, 65, 96)
    assert len(set(sizes)) == 1
