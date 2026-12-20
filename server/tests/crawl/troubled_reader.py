"""A real reader process that crashes or hangs on files with certain names."""

import os
import time
from pathlib import Path
from typing import Any

from geodacat.crawl import reader_process
from geodacat.crawl.reader_process import main
from geodacat.extract.model import Dataset
from geodacat.extract.reader import read_asset


def read(path: Path, format_name: str) -> list[Dataset]:
    if path.name.startswith("crash"):
        os._exit(3)
    if path.name.startswith("hang"):
        time.sleep(60)
    if path.name.startswith("noisy"):
        os.write(1, b"a library prints to the output\n")
    if path.name.startswith("writes"):
        path.with_suffix(".aux.xml").write_text("forbidden")
    return read_asset(path, format_name)


def prepared(task: dict[str, Any]) -> dict[str, Any]:
    """Preparing a layer for a map fails in the same ways."""
    name = Path(task["path"]).name
    if name.startswith("crash"):
        os._exit(3)
    if name.startswith("hang"):
        time.sleep(60)
    return usual(task)


usual = reader_process.prepared

if __name__ == "__main__":
    reader_process.prepared = prepared
    main(read)
