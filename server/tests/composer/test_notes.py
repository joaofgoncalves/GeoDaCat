import io

import numpy as np
import pytest
from PIL import Image

from geodacat.composer import draw, model, notes
from geodacat.composer.frames import Frame


@pytest.mark.parametrize("kind", ["arrow", "line", "box", "circle", "text"])
def test_marks_follow_ground(kind: str) -> None:
    frame = Frame("EPSG:3857", (0, 0), 1000, 100, 50)
    start = notes.location(frame, 0.4, 0.4)
    end = notes.location(frame, 0.6, 0.6)
    note = model.Note.model_validate(dict(start=start, end=end, kind=kind, text="School"))

    def render(view: Frame) -> float:
        def page(sheet: draw.Sheet) -> None:
            notes.draw_notes(sheet, view, [note], draw.FONT)

        rgb = np.asarray(Image.open(io.BytesIO(draw.png(page, 100, 50, 127))))
        y, x = np.where(rgb[:, :, 1] < 100)
        assert len(y) > 10
        return float(x.mean())

    original = render(frame)
    assert render(
        Frame(frame.crs, notes.location(frame, 0.55, 0.5), 1000, 100, 50)
    ) == pytest.approx(original - 25, abs=1)
    assert notes.location(Frame("EPSG:4326", start, 2000, 100, 50), 0.5, 0.5) == pytest.approx(
        start
    )
