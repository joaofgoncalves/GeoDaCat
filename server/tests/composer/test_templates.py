from typing import get_args
from uuid import uuid4

from geodacat.composer import model as m
from geodacat.composer import pages, templates


def test_all_templates_fit_both_ways() -> None:
    layer = m.VectorLayer(id="main", dataset=uuid4(), name="Parcels and roads " * 8)
    for w, h in [
        (148, 210),
        (210, 297),
        (297, 420),
        (420, 594),
        (594, 841),
        (841, 1189),
        (215.9, 279.4),
        (279.4, 431.8),
        (320, 180),
        (210, 210),
        (85, 60),
        (120, 84),
        (175, 123),
        (10, 10),
    ]:
        for width, height in [(w, h), (h, w)]:
            margin = min(10, width / 4, height / 4)
            page = m.PageSetup(width=width, height=height, margin=margin)
            for preset in get_args(templates.Preset):
                doc = templates.arrange(m.MapDocument(page=page, layers=[layer]), preset)
                assert doc.layers == [layer]
                found = pages.layout(doc, [])
                for placed in found.placed.values():
                    assert placed.x >= margin - 1e-6 and placed.y >= margin - 1e-6, (
                        page,
                        preset,
                        placed,
                    )
                    assert placed.x + placed.width <= width - margin + 1e-6, (page, preset, placed)
                    assert placed.y + placed.height <= height - margin + 1e-6, (
                        page,
                        preset,
                        placed,
                    )
                assert len(doc.frames) == {"two": 2, "four": 4}.get(preset, 1)
