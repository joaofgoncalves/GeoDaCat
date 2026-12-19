"""The program inside a reader process: one JSON line in, one JSON line out, per task."""

import base64
import faulthandler
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import shapely

from geodacat.crawl.protection import crash_quietly, lower_own_rights
from geodacat.extract.documents import read_documents
from geodacat.extract.model import Dataset, NotSpatial
from geodacat.extract.reader import draw_preview, fingerprint, read_asset, set_up_gdal
from geodacat.geometry import picture_corners, place_shape
from geodacat.preview.image import NoPreview

GRACE = 10  # seconds after the limit, if the parent process is gone and cannot end us
MAX_PROBLEM = 500
NETWORK = "--network"

Read = Callable[[Path, str], list[Dataset]]
Task = dict[str, Any]


def explain(error: Exception, path: Path) -> str:
    """The library's message, without the folder the user already sees."""
    text = " ".join(str(error).split()) or type(error).__name__
    if "SHAPE_RESTORE_SHX" in text:  # GDAL offers to create the file, which we never do
        return "The .shx file that belongs to this shapefile is missing or damaged."
    return text.replace(f"{path.parent}{os.sep}", "")[:MAX_PROBLEM]


def describe(task: Task, read: Read) -> dict[str, Any]:
    path = Path(task["path"])
    try:
        datasets = read(path, task["format"])
    except NotSpatial:
        return {"status": "not-spatial"}
    return {
        "status": "read",
        "datasets": [d.to_json() for d in datasets],
        "fingerprint": fingerprint(path),
        "documents": [d.to_json() for d in read_documents(path, task["members"])],
    }


def picture(task: Task) -> dict[str, Any]:
    try:
        made = draw_preview(
            Path(task["path"]), task["format"], task["layer"], task["kind"], task["size"],
            NETWORK in sys.argv,
        )  # fmt: skip
    except NoPreview as error:
        return {"status": "unreadable", "problem": str(error)}
    crs = task["crs"]
    outline = place_shape(made.outline, crs) if crs and made.outline is not None else None
    return {
        "status": "drawn",
        "image": base64.b64encode(made.data).decode("ascii"),
        "partial": made.partial,
        "corners": picture_corners(made.corners, crs) if crs and made.corners else None,
        "outline": shapely.to_wkb(outline, hex=True) if outline is not None else None,
    }


def answer(task: Task, read: Read) -> dict[str, Any]:
    try:
        return picture(task) if task["do"] == "draw" else describe(task, read)
    except Exception as error:  # any failure concerns this one file only
        return {"status": "unreadable", "problem": explain(error, Path(task["path"]))}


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
        result = answer(task, read)
        faulthandler.cancel_dump_traceback_later()
        answers.write(json.dumps(result) + "\n")
        answers.flush()


if __name__ == "__main__":
    main()
