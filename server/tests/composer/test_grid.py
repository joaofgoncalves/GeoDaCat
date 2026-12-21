"""Check the grid's spacing and what lies on either side of the border."""

from typing import get_args

import numpy as np

from geodacat.composer import draw, frames, grid, model, pages, templates


def test_steps_and_units() -> None:
    assert len(grid.steps(-8.001, -7.999, 120, None)) >= 3
    assert len(grid.steps(-180, 180, 120, 1e-8)) <= 81
    assert grid.label(180.5, True, True) == "179.5°W"
    assert grid.label(-11.25, False, True) == "11.25°S"
    assert grid.label(13000, True, False) == "13000 m"
    assert (
        grid.system(
            frames.Frame("EPSG:4326", (-8, 41), 10000, 100, 100), model.Grid(units="metres")
        )
        == "EPSG:32629"
    )


def test_lines_crosses_ticks_and_outer_labels() -> None:
    frame = frames.Frame("EPSG:32629", (-8, 41), 2000, 110, 80)
    for units in get_args(model.Grid.model_fields["units"].annotation):
        coverage = {}
        for style in get_args(model.Grid.model_fields["style"].annotation):
            overlay = grid.overlay(frame, model.Grid(style=style, units=units), draw.FONT)
            assert overlay.width == 118 and overlay.height == 88
            pixels = np.vstack(list(draw.strips(overlay.paint, 118, 88, 254, background=None)))[
                :, :, 3
            ]
            assert pixels[:, :40].any() and pixels[840:, :].any()
            coverage[style] = np.count_nonzero(pixels[60:820, 60:1120])
        assert coverage["lines"] > coverage["crosses"] > coverage["ticks"] == 0


def test_comparison_legend_clears_the_numbers() -> None:
    doc = templates.arrange(model.MapDocument(page=model.PageSetup(width=175, height=123)), "two")
    for frame in doc.frames:
        frame.grid = model.Grid()
    key = next(e for e in doc.elements if isinstance(e, model.Legend))
    assert key.box.height
    found = pages.layout(doc, [])
    view = found.placed["main"]
    assert view.y + view.height + grid.PAD + key.box.height <= doc.page.height - doc.page.margin
