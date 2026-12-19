"""Keeps a reader process busy and replaces it when a file makes it crash or hang."""

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from threading import Timer
from typing import Any

from geodacat.extract.model import Dataset

READER = (sys.executable, "-m", "geodacat.crawl.reader_process")
# Windows can refuse a process without write access everything on a share (ADR 9).
FOR_NETWORK = ("--network",)
TIME_LIMIT = 120.0  # seconds for one asset
RENEW_AFTER = 2000  # assets; libraries slowly collect memory


@dataclass(frozen=True)
class Answer:
    status: str  # read, not-spatial or unreadable
    datasets: list[Dataset] = field(default_factory=list)
    fingerprint: str | None = None
    problem: str | None = None


class ReaderProcess:
    """Used by one thread at a time."""

    def __init__(self, command: tuple[str, ...] = READER, limit: float = TIME_LIMIT) -> None:
        self.command = command
        self.limit = limit
        self.process: subprocess.Popen[bytes] | None = None
        self.done = 0

    def _start(self) -> subprocess.Popen[bytes]:
        flags = 0
        if sys.platform == "win32":
            # Scanning must not slow down what the user is doing.
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        self.done = 0
        return subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "PYTHONUTF8": "1"},
            creationflags=flags,
        )

    def read(self, path: Path, format_name: str) -> Answer:
        if self.process is None or self.process.poll() is not None or self.done >= RENEW_AFTER:
            self.close()
            self.process = self._start()
        process = self.process
        assert process.stdin and process.stdout
        task = {"path": str(path), "format": format_name, "limit": self.limit}
        expired: list[bool] = []

        def expire() -> None:
            expired.append(True)
            process.kill()

        timer = Timer(self.limit, expire)
        timer.daemon = True
        timer.start()
        try:
            process.stdin.write(json.dumps(task).encode() + b"\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except OSError:
            line = b""
        finally:
            timer.cancel()
        self.done += 1
        if not line.endswith(b"\n"):
            self.close()
            if expired:
                problem = f"Reading took longer than {self.limit:g} seconds."
            else:
                problem = "The format library crashed on this file."
            return Answer("unreadable", problem=problem)
        result: dict[str, Any] = json.loads(line)
        return Answer(
            status=result["status"],
            datasets=[Dataset(**d) for d in result.get("datasets", [])],
            fingerprint=result.get("fingerprint"),
            problem=result.get("problem"),
        )

    def close(self) -> None:
        if self.process is None:
            return
        process, self.process = self.process, None
        assert process.stdin and process.stdout
        try:
            process.stdin.close()  # the reader ends by itself
            process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait()
        process.stdout.close()
