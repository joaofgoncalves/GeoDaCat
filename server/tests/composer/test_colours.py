"""Check neighbouring swatches in linear light under both Machado et al. (2009) models."""

from geodacat.composer.check import safe
from geodacat.composer.colours import PALETTES


def test_safety() -> None:
    for row in PALETTES.values():
        assert row.safe == safe(row.colours), row.name
