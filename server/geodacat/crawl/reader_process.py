"""The program inside a reader process: one JSON line in, one JSON line out, per asset."""

import faulthandler
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from geodacat.crawl.protection import crash_quietly, lower_own_rights
from geodacat.extract.model import Dataset, NotSpatial
from geodacat.extract.reader import fingerprint, read_asset, set_up_gdal

GRACE = 10  # seconds after the limit, if the parent process is gone and cannot end us
MAX_PROBLEM = 500
NETWORK = "--network"

Read = Callable[[Path, str], list[Dataset]]


def explain(error: Exception, path: Path) -> str:
    """The library's message, without the folder the user already sees."""
    text = " ".join(str(error).split()) or type(error).__name__
    if "SHAPE_RESTORE_SHX" in text:  # GDAL offers to create the file, which we never do
        return "The .shx file that belongs to this shapefile is missing or damaged."
    return text.replace(f"{path.parent}{os.sep}", "")[:MAX_PROBLEM]


def answer(path: Path, format_name: str, read: Read) -> dict[str, Any]:
    try:
        datasets = read(path, format_name)
        return {
            "status": "read",
            "datasets": [d.to_json() for d in datasets],
            "fingerprint": fingerprint(path),
        }
    except NotSpatial:
        return {"status": "not-spatial"}
    except Exception as error:  # any failure concerns this one file only
        return {"status": "unreadable", "problem": explain(error, path)}


def main(read: Read = read_asset) -> None:
    # Libraries may print. They get the error output, so that answers stay readable.
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    crash_quietly()
    if NETWORK not in sys.argv:
        lower_own_rights()
    set_up_gdal()
    for line in sys.stdin:
        task = json.loads(line)
        # Works even when a library hangs, because it needs no Python code to run.
        faulthandler.dump_traceback_later(task["limit"] + GRACE, exit=True)
        result = answer(Path(task["path"]), task["format"], read)
        faulthandler.cancel_dump_traceback_later()
        answers.write(json.dumps(result) + "\n")
        answers.flush()


if __name__ == "__main__":
    main()
