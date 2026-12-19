from pathlib import Path

import pytest

from geodacat.config import Settings
from geodacat.extract.worker import ExtractionError, inspect_file


def listing(folder: Path) -> dict[str, tuple[int, int, bytes]]:
    return {
        p.name: (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes()) for p in folder.iterdir()
    }


def test_reads_a_raster_and_leaves_the_folder_untouched(
    settings: Settings, data_folder: Path
) -> None:
    before = listing(data_folder)
    facts = inspect_file(settings, data_folder / "elevação.tif")
    assert facts["crs"] == "EPSG:3763"
    assert (facts["width"], facts["height"], facts["bands"]) == (20, 10, 1)
    west, south, east, north = facts["bounds_wgs84"]
    assert -9.3 < west < east < -9.0
    assert 38.6 < south < north < 38.9
    assert listing(data_folder) == before


def test_a_corrupt_file_is_an_error_not_a_crash(settings: Settings, data_folder: Path) -> None:
    with pytest.raises(ExtractionError) as error:
        inspect_file(settings, data_folder / "corrupt.tif")
    assert str(error.value)


def test_a_slow_file_is_given_up(settings: Settings, data_folder: Path) -> None:
    with pytest.raises(ExtractionError, match="longer than"):
        inspect_file(settings, data_folder / "elevação.tif", timeout=0.01)
