"""Permanent ids and timestamps."""

import os
import time
import uuid
from datetime import UTC, datetime


def new_uid() -> str:
    """A version 7 UUID. It starts with the time, so new rows sort after old ones."""
    value = (time.time_ns() // 1_000_000) << 80 | int.from_bytes(os.urandom(10))
    value = value & ~(0xF << 76) | 0x7 << 76
    value = value & ~(0x3 << 62) | 0x2 << 62
    return str(uuid.UUID(int=value))


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def from_ns(nanoseconds: int) -> str:
    return datetime.fromtimestamp(nanoseconds // 1_000_000_000, UTC).isoformat(timespec="seconds")
