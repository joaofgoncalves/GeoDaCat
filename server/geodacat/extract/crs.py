"""Finds the official code of a coordinate system. Runs only in a worker process."""

from functools import lru_cache
from typing import Any

from osgeo import osr

from geodacat.extract.model import Crs

SURE = 70  # percent; below this, GDAL offers guesses


def read_crs(srs: Any) -> Crs | None:
    return identify(srs.ExportToWkt(["FORMAT=WKT2_2019"])) if srs else None


@lru_cache(maxsize=1024)
def identify(wkt: str) -> Crs | None:
    """Comparing with thousands of official systems is slow, so each text is done once."""
    if not wkt:
        return None
    srs = osr.SpatialReference()
    srs.ImportFromWkt(wkt)
    code = None
    if not srs.IsLocal():
        for match, confidence in srs.FindMatches()[:1]:
            if confidence >= SURE:
                code = f"{match.GetAuthorityName(None)}:{match.GetAuthorityCode(None)}"
    return Crs(wkt, code)
