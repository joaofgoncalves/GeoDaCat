"""Finds the official code of a coordinate system. Runs only in a worker process."""

from functools import lru_cache
from typing import Any

from osgeo import osr

from geodacat.extract.clean import readable
from geodacat.extract.model import Crs

SURE = 70  # percent; below this, GDAL offers guesses


def read_crs(srs: Any) -> Crs | None:
    # Old .prj files name the system in the encoding of some computer.
    return identify(readable(srs.ExportToWkt(["FORMAT=WKT2_2019"]))) if srs else None


@lru_cache(maxsize=1024)
def identify(wkt: str) -> Crs | None:
    """Comparing with thousands of official systems is slow, so each text is done once."""
    if not wkt:
        return None
    srs = osr.SpatialReference()
    srs.ImportFromWkt(wkt)
    code = None
    if not srs.IsLocal():
        try:
            matches = srs.FindMatches()
        except RuntimeError:
            matches = []  # the file can be read and placed without an official code
        for match, confidence in matches[:1]:
            if confidence >= SURE:
                code = f"{match.GetAuthorityName(None)}:{match.GetAuthorityCode(None)}"
    return Crs(wkt, code)
