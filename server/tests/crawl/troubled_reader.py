"""A real reader process that crashes or hangs on files with certain names."""

import os
import time
from pathlib import Path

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


if __name__ == "__main__":
    main(read)
