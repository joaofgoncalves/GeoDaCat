"""What users say about a dataset in their own words. The scanned values stay as they are."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from geodacat.catalog import indexing
from geodacat.ids import now

FIELDS = ("title", "description", "theme", "year", "credit", "licence", "link", "aside")
IN_TEXT = {"title", "description", "theme", "credit"}

# For a query in which `d` is the dataset: whether it stays out of the results until somebody asks.
# What was given a place is map data, whatever it looked like before.
ASIDE = """coalesce((SELECT aside FROM edit WHERE dataset_id = d.id),
  d.aside AND NOT EXISTS (SELECT 1 FROM own_place WHERE dataset_id = d.id))"""

Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)]


class Edit(BaseModel):
    """NULL means: not edited. For theme, '' says that there is none; for year, 0 does."""

    model_config = ConfigDict(extra="forbid")

    title: Line | None = None
    description: Text | None = None
    theme: Line | None = None
    year: int | None = Field(default=None, ge=0)
    credit: Line | None = None
    licence: Text | None = None
    link: Line | None = None
    aside: bool | None = None  # left out of the results; False: never left out

    @field_validator("link")
    @classmethod
    def opens_a_page(cls, value: str | None) -> str | None:
        # It is shown as a link, so it must not be able to run anything.
        if value and not value.lower().startswith(("https://", "http://")):
            raise ValueError("A link has to begin with https:// or http://.")
        return value

    @field_validator("year")
    @classmethod
    def is_a_year(cls, value: int | None) -> int | None:
        if value and not 1000 <= value <= datetime.now(UTC).year + 100:
            raise ValueError("This is not a year.")
        return value


def change(db: sqlite3.Connection, datasets: list[int], edit: Edit) -> int:
    """Saves the fields that were given, and only those. Returns how many datasets there were."""
    given = edit.model_dump(include=edit.model_fields_set)
    if not given or not datasets:
        return 0
    for name in ("title", "description", "credit", "licence", "link"):
        if given.get(name) == "":
            given[name] = None  # an emptied field shows the scanned value again
    columns = [name for name in FIELDS if name in given]
    db.execute(
        f"""INSERT INTO edit (dataset_id, changed_at, {", ".join(columns)})
            SELECT value, ?, {", ".join("?" * len(columns))} FROM json_each(?) WHERE true
            ON CONFLICT (dataset_id) DO UPDATE SET changed_at = excluded.changed_at,
              {", ".join(f"{c} = excluded.{c}" for c in columns)}""",
        (now(), *(given[c] for c in columns), json.dumps(datasets)),
    )
    db.execute(
        f"""DELETE FROM edit WHERE coalesce({", ".join(FIELDS)}) IS NULL
            AND dataset_id IN (SELECT value FROM json_each(?))""",
        (json.dumps(datasets),),
    )
    if IN_TEXT & given.keys():
        indexing.renew(db, datasets)
    return len(datasets)


def of(db: sqlite3.Connection, dataset_id: int) -> dict[str, Any]:
    row = db.execute(
        f"SELECT {', '.join(FIELDS)} FROM edit WHERE dataset_id = ?", (dataset_id,)
    ).fetchone()
    return dict(row) if row else dict.fromkeys(FIELDS)
