"""Keeps a reader process busy and replaces it when a file makes it crash or hang."""

import base64
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Timer
from typing import Any

import shapely
from shapely.geometry.base import BaseGeometry

from geodacat import secrets
from geodacat.databases import Address, is_database
from geodacat.extract.documents import Document
from geodacat.extract.model import Dataset
from geodacat.paths import extended
from geodacat.preview.image import Output
from geodacat.programs import BEHIND, QUIET

READER = (sys.executable, "-m", "geodacat.crawl.reader_process")
# Windows can refuse a process without write access everything on a share (ADR 9).
FOR_NETWORK = ("--network",)
# On Linux only readers of databases may connect to anything.
FOR_DATABASES = () if sys.platform == "win32" else ("--database",)
# On Linux a reader gives itself its priority. On Windows it is given one.
IN_FRONT = () if sys.platform == "win32" else ("--in-front",)
TIME_LIMIT = 120.0  # seconds for one asset
SLOWEST = 4_000_000  # bytes a second; a file that needs longer is taken for one that hangs
MOST_PATIENCE = 5  # times the limit, however large a file is
RENEW_AFTER = 2000  # assets; libraries slowly collect memory
PREVIEW = Output()
PATIENT = ("read", "draw")  # nobody sits in front of these


@dataclass(frozen=True)
class Answer:
    status: str  # read, not-spatial or unreadable
    datasets: list[Dataset] = field(default_factory=list)
    documents: list[Document] = field(default_factory=list)
    fingerprint: str | None = None
    problem: str | None = None
    away: bool = False  # not the layer fails, but its web service does not answer
    final: bool = False  # trying again would end in the same way


@dataclass(frozen=True)
class Drawing:
    image: bytes | None
    partial: bool = False
    corners: list[list[float]] | None = None
    outline: BaseGeometry | None = None
    problem: str | None = None
    facts: dict[str, Any] = field(default_factory=dict)  # better than those of the first look
    looks: dict[str, bytes] = field(default_factory=dict)
    away: bool = False
    final: bool = False


def patience(limit: float, path: Path | str) -> float:
    """Seconds for one task. A large file may take longer than a small one."""
    try:
        file = Path(extended(path)).stat()
    except (OSError, ValueError):  # not a file, but a layer of a server
        return limit
    return max(limit, min(MOST_PATIENCE * limit, file.st_size / SLOWEST))


class ReaderProcess:
    """Used by one thread at a time. `in_front` when somebody waits for the answer: on a busy
    computer a reader that stays behind gets no time at all, for as long as others work."""

    def __init__(
        self, command: tuple[str, ...] = READER, limit: float = TIME_LIMIT, in_front: bool = False
    ) -> None:
        self.in_front = in_front
        self.command = (*command, *IN_FRONT) if in_front else command
        self.limit = limit
        self.process: subprocess.Popen[bytes] | None = None
        self.extra: tuple[str, ...] = ()
        self.done = 0

    def _start(self) -> subprocess.Popen[bytes]:
        self.done = 0
        return subprocess.Popen(
            (*self.command, *self.extra),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "PYTHONUTF8": "1"},
            creationflags=QUIET if self.in_front else BEHIND,
        )

    def read(self, path: Path | str, format_name: str, members: Sequence[str] = ()) -> Answer:
        result = self.ask(
            {"do": "read", "path": str(path), "format": format_name, "members": list(members)}
        )
        return Answer(
            status=result["status"],
            datasets=[Dataset(**d) for d in result.get("datasets", [])],
            documents=[Document(**d) for d in result.get("documents", [])],
            fingerprint=result.get("fingerprint"),
            problem=result.get("problem"),
            final=result.get("final", False),
        )

    def draw(
        self,
        path: Path | str,
        format_name: str,
        layer: str,
        kind: str,
        crs: str | None = None,
        output: Output = PREVIEW,
    ) -> Drawing:
        result = self.ask(
            {"do": "draw", "path": str(path), "format": format_name, "layer": layer, "kind": kind,
             "crs": crs, "output": asdict(output)}
        )  # fmt: skip
        image, outline = result.get("image"), result.get("outline")
        return Drawing(
            image=base64.b64decode(image) if image else None,
            partial=result.get("partial", False),
            corners=result.get("corners"),
            outline=shapely.from_wkb(outline) if outline else None,
            problem=result.get("problem"),
            facts=result.get("facts") or {},
            looks={k: base64.b64decode(v) for k, v in (result.get("looks") or {}).items()},
            final=result.get("final", False),
        )

    def ask(self, task: dict[str, Any]) -> dict[str, Any]:
        """Sends one task and waits. The status is `unreadable` when anything goes wrong."""
        extra: tuple[str, ...] = ()
        if is_database(task["path"]):
            extra = FOR_DATABASES
            # The system keeps the password. It goes to the reader and nowhere else.
            root = str(Address.parse(task["path"]))
            task = {**task, "password": task.get("password") or secrets.load(root)}
        worn_out = self.done >= RENEW_AFTER or extra != self.extra
        if self.process is None or self.process.poll() is not None or worn_out:
            self.close()
            self.extra = extra
            self.process = self._start()
        process = self.process
        assert process.stdin and process.stdout
        expired: list[bool] = []
        limit = patience(self.limit, task["path"]) if task["do"] in PATIENT else self.limit

        def expire() -> None:
            expired.append(True)
            process.kill()

        timer = Timer(limit, expire)
        timer.daemon = True
        timer.start()
        try:
            process.stdin.write(json.dumps({**task, "limit": limit}).encode() + b"\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except (OSError, ValueError):  # ValueError: closed by abort()
            line = b""
        finally:
            timer.cancel()
        self.done += 1
        if not line.endswith(b"\n"):
            self.close()
            if expired:
                problem = f"Reading took longer than {limit:g} seconds."
            else:
                problem = "The format library crashed on this file."
            return {"status": "unreadable", "problem": problem, "final": bool(expired)}
        result: dict[str, Any] = json.loads(line)
        return result

    def abort(self) -> None:
        """Ends the reading from another thread, when GeoDaCat quits."""
        process = self.process
        if process is not None:
            process.kill()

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
