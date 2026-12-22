"""How many files are read at the same time. It belongs to this computer, not to the catalogue."""

import os
import sqlite3

from pydantic import BaseModel, Field

KEY = "indexing"
MOST = 16  # each reader needs up to a few hundred MB
AUTOMATIC = 4  # more rarely help on hard disks and network drives


class Pace(BaseModel):
    parallel: bool = True
    readers: int | None = Field(default=None, ge=2, le=MOST)  # None: chosen by the program

    @property
    def count(self) -> int:
        if not self.parallel:
            return 1
        return min(self.readers, most()) if self.readers else automatic()


def most() -> int:
    return max(2, min(MOST, os.cpu_count() or 2))


def automatic() -> int:
    return max(1, min(AUTOMATIC, (os.cpu_count() or 2) // 2))


def load(db: sqlite3.Connection) -> Pace:
    row = db.execute("SELECT value FROM setting WHERE key = ?", (KEY,)).fetchone()
    return Pace.model_validate_json(row[0]) if row else Pace()


def save(db: sqlite3.Connection, pace: Pace) -> None:
    db.execute("INSERT OR REPLACE INTO setting VALUES (?, ?)", (KEY, pace.model_dump_json()))
