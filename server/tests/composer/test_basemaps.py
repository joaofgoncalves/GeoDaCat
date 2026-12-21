from pathlib import Path

import pytest

from geodacat.composer import draw, frames, model, pages
from geodacat.composer.basemaps import fetch

FRAME = frames.Frame("EPSG:3857", (-8, 41), 25000, 90, 65)


def test_limits_cache_and_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def mock(url: str, limit: int) -> tuple[bytes, int]:
        calls.append(url)
        assert limit <= 4_000_000
        return b"demo", 0

    monkeypatch.setattr(fetch, "request", mock)
    assert not fetch.Download(tmp_path).tiles(fetch.STREETS, FRAME, 300)
    assert not calls
    run = fetch.Download(tmp_path, True)
    result = run.tiles(fetch.STREETS, FRAME, 300)
    assert result and run.remaining == 3000 - len(calls)
    assert run.bytes == 50_000_000 - 4 * len(result)
    assert fetch.Download(tmp_path).tiles(fetch.STREETS, FRAME, 300) == result
    assert len(calls) == len(result) and fetch.AGENT.startswith("GeoDaCat/")
    assert len(fetch.coverage(FRAME, fetch.STREETS, 2, 600)) <= 2
    run.remaining = 0
    assert not run.tiles(fetch.STREETS, FRAME, 300)
    run = fetch.Download(tmp_path, True)
    run.bytes = 0
    assert not run.tiles(fetch.SATELLITE, FRAME, 300)
    assert not fetch.Download(tmp_path, True, lambda: False).tiles(fetch.SATELLITE, FRAME, 300)


def test_unreachable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(url: str, limit: int) -> tuple[bytes, int]:
        raise OSError()

    monkeypatch.setattr(fetch, "request", offline)
    run = fetch.Download(tmp_path, True)
    assert not run.tiles(fetch.RELIEF, FRAME, 96)
    assert run.failed


def test_local_outline() -> None:
    part = model.MapFrame.model_validate(
        dict(
            id="map",
            box=dict(width=90, height=65),
            centre=FRAME.centre,
            scale=25000,
            basemap="outline",
        )
    )

    def paint(sheet: draw.Sheet) -> None:
        pages.draw_frame(sheet, FRAME, part, [])

    assert next(iter(draw.strips(paint, 90, 65, 96, background=None)))[15, 15, 3] == 255
