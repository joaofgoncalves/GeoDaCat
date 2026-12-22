"""How much of the computer reading files may use."""

from fastapi import APIRouter, Depends

from geodacat.api.security import host_only
from geodacat.api.services import OpenCatalogue, RunningCrawler
from geodacat.crawl import pace

router = APIRouter(prefix="/api/indexing", tags=["indexing"])


class PaceReport(pace.Pace):
    automatic: int  # how many the program chooses by itself
    most: int


def report(current: pace.Pace) -> PaceReport:
    return PaceReport(**current.model_dump(), automatic=pace.automatic(), most=pace.most())


@router.get("", operation_id="getIndexing")
def get_indexing(catalogue: OpenCatalogue) -> PaceReport:
    with catalogue.read() as db:
        return report(pace.load(db))


@router.put("", operation_id="setIndexing", dependencies=[Depends(host_only)])
def set_indexing(
    wanted: pace.Pace, catalogue: OpenCatalogue, crawler: RunningCrawler
) -> PaceReport:
    """Works at once. A reader that is no longer wanted finishes its file first."""
    with catalogue.write() as db:
        pace.save(db, wanted)
    crawler.employ(wanted.count)
    return report(wanted)
