"""Which datasets a change is meant for: some that were picked, or everything a search finds."""

import json
import sqlite3
from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from geodacat.search.engine import Engine
from geodacat.search.query import Frozen, Query

MOST = 10_000


class Selection(Frozen):
    uids: tuple[UUID, ...] | None = Field(default=None, max_length=MOST)
    query: Query | None = None
    # Taken out again after everything was picked.
    without: tuple[UUID, ...] | None = Field(default=None, max_length=MOST)

    @model_validator(mode="after")
    def one_of_both(self) -> Self:
        if (self.uids is None) == (self.query is None):
            raise ValueError("Give either uids or a query.")
        return self

    def resolve(self, db: sqlite3.Connection, engine: Engine) -> list[int]:
        """The ids of the datasets, in rising order."""
        if self.query is not None:
            result = engine.search(db, self.query)
            ids: list[int] = result.snapshot.ids[result.matches].tolist()
            spared = set(ids_of(db, self.without or ()))
            return [one for one in ids if one not in spared] if spared else ids
        return ids_of(db, self.uids or ())


def ids_of(db: sqlite3.Connection, uids: tuple[UUID, ...]) -> list[int]:
    rows = db.execute(
        "SELECT d.id FROM json_each(?) j JOIN dataset d ON d.uid = j.value ORDER BY d.id",
        (json.dumps([str(uid) for uid in uids]),),
    )
    return [row[0] for row in rows]
