from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import fixtures
import pytest
from pydantic import ValidationError

from geodacat.catalog.database import Catalogue
from geodacat.crawl import scan
from geodacat.crawl.schedule import Schedule, next_due
from geodacat.crawl.service import Crawler


def local(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone()


START = local("2026-05-06 09:00")  # a Wednesday


@pytest.mark.parametrize(
    ("schedule", "last", "due"),
    [
        ({"every": "manual"}, "2020-01-01 00:00", None),
        ({"every": "start"}, "2026-05-05 12:00", "2026-05-06 09:00"),
        ({"every": "start"}, "2026-05-06 09:01", None),
        ({"every": "hours", "hours": 6}, "2026-05-06 08:00", "2026-05-06 14:00"),
        ({"every": "day", "at": "03:00"}, "2026-05-06 08:00", "2026-05-07 03:00"),
        ({"every": "day", "at": "21:30"}, "2026-05-06 08:00", "2026-05-06 21:30"),
        # The computer was off for days: due since then, so it is made up for now.
        ({"every": "day", "at": "03:00"}, "2026-05-01 08:00", "2026-05-02 03:00"),
        ({"every": "week", "at": "03:00", "weekday": 6}, "2026-05-06 08:00", "2026-05-10 03:00"),
        ({"every": "week", "at": "03:00", "weekday": 2}, "2026-05-06 08:00", "2026-05-13 03:00"),
        ({"every": "week", "at": "20:00", "weekday": 2}, "2026-05-06 08:00", "2026-05-06 20:00"),
    ],
)
def test_the_next_scan(schedule: dict[str, Any], last: str, due: str | None) -> None:
    found = next_due(Schedule(**schedule), local(last), START)
    assert found == (local(due) if due else None)


def test_a_source_that_was_never_scanned_is_due_at_once() -> None:
    assert next_due(Schedule(every="week"), None, START) == START
    assert next_due(Schedule(), None, START) is None


@pytest.mark.parametrize("wrong", [{"at": "25:00"}, {"at": "3:00"}, {"hours": 0}, {"weekday": 7}])
def test_impossible_times_are_refused(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Schedule(**wrong)


@pytest.fixture
def work(tmp_path: Path) -> Path:
    fixtures.write_raster(tmp_path / "Work/a.tif")
    return tmp_path / "Work"


@pytest.fixture
def crawler(tmp_path: Path, work: Path) -> Iterator[Crawler]:
    """Not started, so that only the decisions are seen."""
    with Catalogue(tmp_path / "c") as catalogue:
        scan.scan(catalogue, scan.add_source(catalogue, work))
        yield Crawler(catalogue, tmp_path / "thumbs", workers=1)


def plan(crawler: Crawler, schedule: Schedule) -> None:
    with crawler.catalogue.write() as db:
        db.execute("UPDATE source SET schedule = ?", (schedule.model_dump_json(),))


def test_due_sources_are_queued_once(crawler: Crawler) -> None:
    now = datetime.now().astimezone()
    crawler.look_around(now + timedelta(days=400))
    assert crawler.to_list == []
    plan(crawler, Schedule(every="hours", hours=2))
    crawler.look_around(now + timedelta(hours=1))
    assert crawler.to_list == []
    crawler.look_around(now + timedelta(hours=3))
    crawler.look_around(now + timedelta(hours=3))
    assert crawler.to_list == [1]


def test_a_paused_source_stays_alone(crawler: Crawler) -> None:
    plan(crawler, Schedule(every="hours"))
    with crawler.catalogue.write() as db:
        db.execute("UPDATE source SET paused = 1")
    crawler.look_around(datetime.now().astimezone() + timedelta(days=9))
    assert crawler.to_list == []


def test_a_drive_that_goes_and_comes_back(crawler: Crawler, work: Path, tmp_path: Path) -> None:
    def online() -> bool:
        with crawler.catalogue.read() as db:
            return bool(db.execute("SELECT online FROM source").fetchone()[0])

    now = datetime.now().astimezone()
    work.rename(tmp_path / "unplugged")
    crawler.look_around(now)
    assert not online()
    crawler.look_around(now)
    assert crawler.to_list == []
    (tmp_path / "unplugged").rename(work)
    crawler.look_around(now)
    assert crawler.to_list == [1]
