"""Decides when a source is due for a scan."""

from datetime import datetime, time, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Schedule(BaseModel):
    """`manual` only on request, `start` once each time GeoDaCat starts, the others by the clock."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    every: Literal["manual", "start", "hours", "day", "week"] = "manual"
    hours: int = Field(default=6, ge=1, le=168)
    at: Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")] = "03:00"
    weekday: int = Field(default=0, ge=0, le=6, description="0 is Monday")


def next_due(schedule: Schedule, last: datetime | None, started: datetime) -> datetime | None:
    """When to scan next, in local time. A time in the past means: it was missed, do it now."""
    if schedule.every == "manual":
        return None
    if last is None:
        return started
    if schedule.every == "start":
        return started if last < started else None
    if schedule.every == "hours":
        return last + timedelta(hours=schedule.hours)
    hour, minute = (int(part) for part in schedule.at.split(":"))
    # Counted on the wall clock, so that 03:00 stays 03:00 when summer time begins or ends.
    local = last.astimezone().replace(tzinfo=None)
    due = datetime.combine(local.date(), time(hour, minute))
    if schedule.every == "week":
        due += timedelta(days=(schedule.weekday - due.weekday()) % 7)
    if due <= local:
        due += timedelta(days=7 if schedule.every == "week" else 1)
    return due.astimezone()
