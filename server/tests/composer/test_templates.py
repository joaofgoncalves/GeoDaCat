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
                assert len(doc.frames) == {"two": 2, "three": 3, "four": 4}.get(preset, 1)


def test_insets_follow_the_parent_and_draw_without_opening_data() -> None:
    from geodacat.composer import draw, outline

    page = templates.arrange(m.MapDocument(), "map")
    main = page.frames[0]
    main.centre = (-8, 41)
    main.scale = 120000
    detail = m.MapFrame(
        id="detail",
        parent=main.id,
        role="detail",
        centre=main.centre,
        scale=25000,
        box=m.MapBox(width=40, height=35),
    )
    locator = detail.model_copy(update={"role": "locator", "id": "locator"})
    page.frames.extend([detail, locator])
    for scope in get_args(m.MapFrame.model_fields["scope"].annotation):
        locator.scope = scope
        found = pages.layout(page, [])
        view = found.frames["locator"]
        assert view.scale > main.scale
        assert outline.paths(view)
        assert pages.extents(page, found.frames, main) == [found.frames["detail"]]
        assert pages.extents(page, found.frames, locator) == [found.frames[main.id]]

        def render(sheet: draw.Sheet, layout: pages.Layout = found) -> None:
            pages.draw_page(sheet, page, layout, {})

        assert draw.pdf(render, 297, 210)


def test_shared_navigation_with_independent_layers_in_user_order() -> None:
    first = m.RasterLayer(id="first", dataset=uuid4(), name="Before")
    second = m.RasterLayer(id="second", dataset=uuid4(), name="After")
    roads = m.VectorLayer(id="roads", dataset=uuid4(), name="Roads")
    doc = templates.arrange(m.MapDocument(layers=[first, roads, second]), "two")
    a, b = doc.frames
    a.centre = (-8, 41)
    a.scale = 10000
    found = pages.views(doc, ["EPSG:3763"])
    assert found[a.id] == found[b.id]
    assert doc.shown(a) == [first, roads]
    assert doc.shown(b) == [roads, second]
    assert doc.legend_layers() == [first, roads, second]
    b.hidden_layers.append("second")
    assert doc.legend_layers() == [first, roads]
    assert [f.letter for f in doc.frames] == ["a", "b"]
