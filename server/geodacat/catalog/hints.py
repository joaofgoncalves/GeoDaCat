"""Points out datasets that work, but could work better or take less space."""

from typing import Any

# The numbers are stored, so they must not change.
NO_PYRAMIDS = 1
NOT_COMPRESSED = 2
EMPTY = 4
LARGE_SIDE = 5000  # pixels; smaller rasters are quick without reduced versions
LARGE_FILE = 100_000_000  # bytes
NAMES = {NO_PYRAMIDS: "no-pyramids", NOT_COMPRESSED: "not-compressed", EMPTY: "empty"}
PACKED = ("JPEG 2000", "ECW", "MrSID", "MBTiles", "PMTiles")


def of(
    kind: str, format_name: str, placement: str, width: int | None, height: int | None,
    size: int, facts: dict[str, Any],
) -> int:  # fmt: skip
    found = 0
    if kind == "raster":
        side = max(width or 0, height or 0)
        tells = "overviews" in facts and format_name not in PACKED
        if tells and not facts["overviews"] and side > LARGE_SIDE:
            found |= NO_PYRAMIDS
        if format_name == "GeoTIFF" and not facts.get("compression") and size > LARGE_FILE:
            found |= NOT_COMPRESSED
    if placement == "empty":
        found |= EMPTY
    return found
