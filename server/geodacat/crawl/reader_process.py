"""The program inside a reader process: one JSON line in, one JSON line out, per task."""

import base64
import faulthandler
import json
import os
import sys
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import shapely

from geodacat.composer import prepare, suggest
from geodacat.composer.classify import classify
from geodacat.composer.model import RasterStyle
from geodacat.crawl.protection import (
    crash_quietly,
    lower_own_rights,
    use_own_temporary_folder,
)
from geodacat.databases import is_database
from geodacat.extract import borrowed, handing, postgis
from geodacat.extract.areas import area_in
from geodacat.extract.clean import known, readable, to_line
from geodacat.extract.documents import read_documents
from geodacat.extract.handing import NothingThere
from geodacat.extract.model import Dataset, NotSpatial
from geodacat.extract.reader import (
    convert,
    draw_preview,
    fingerprint,
    open_table,
    open_view,
    read_asset,
    set_up_gdal,
)
from geodacat.extract.table import Order, Table
from geodacat.geometry import picture_corners, place_shape
from geodacat.paths import extended
from geodacat.preview.image import NoPreview, Output, Picture
from geodacat.preview.view import Style, View
from geodacat.programs import step_back

GRACE = 10  # seconds after the limit, if the parent process is gone and cannot end us
MAX_PROBLEM = 500
NETWORK = "--network"
DATABASE = "--database"
IN_FRONT = "--in-front"

Read = Callable[[Path, str], list[Dataset]]
Task = dict[str, Any]


def explain(error: Exception, path: Path) -> str:
    """The library's message, without the folder the user already sees."""
    text = " ".join(readable(str(error)).split()) or type(error).__name__
    if "SHAPE_RESTORE_SHX" in text:  # GDAL offers to create the file, which we never do
        return "The .shx file that belongs to this shapefile is missing or damaged."
    text = text.split(" on SELECT ")[0]  # a whole database query helps nobody
    return text.replace(f"{path.parent}{os.sep}", "")[:MAX_PROBLEM]


def describe(task: Task, read: Read) -> dict[str, Any]:
    if is_database(task["path"]):
        found = postgis.read(task["path"], task["password"])
        return {"status": "read", "datasets": [d.to_json() for d in found]}
    path = Path(task["path"])
    try:
        datasets = read(path, task["format"])
    except NotSpatial:
        return {"status": "not-spatial"}
    return {
        "status": "read",
        "datasets": [d.to_json() | {"facts": known(d.facts)} for d in datasets],
        "fingerprint": fingerprint(path),
        "documents": [d.to_json() for d in read_documents(path, task["members"])],
    }


def picture(task: Task) -> dict[str, Any]:
    output = Output.from_json(task["output"])
    if is_database(task["path"]):
        return drawn(
            postgis.picture(task["path"], task["password"], task["layer"], output, task["crs"]),
            task["crs"],
        )
    try:
        made = draw_preview(
            Path(task["path"]), task["format"], task["layer"], task["kind"],
            output, NETWORK in sys.argv, task["crs"],
        )  # fmt: skip
    except NoPreview as error:
        return {"status": "unreadable", "problem": str(error), "final": True}
    return drawn(made, task["crs"])


def drawn(made: Picture, crs: str | None) -> dict[str, Any]:
    outline = place_shape(made.outline, crs) if crs and made.outline is not None else None
    return {
        "status": "drawn",
        "image": base64.b64encode(made.data).decode("ascii"),
        "partial": made.partial,
        "corners": picture_corners(made.corners, crs) if crs and made.corners else None,
        "outline": shapely.to_wkb(outline, hex=True) if outline is not None else None,
        "facts": known(made.facts),
        "looks": {k: base64.b64encode(data).decode("ascii") for k, data in made.looks.items()},
    }


# The table asked for last. The next question is usually about the same one.
opened: dict[tuple[Any, ...], Table] = {}
# Rasters that somebody looks into. Two, because people compare.
views: dict[tuple[Any, ...], View] = {}
MOST_VIEWS = 2


def tabled(task: Task) -> Table:
    """The layer of the task, kept open for the next question."""
    key: tuple[Any, ...]
    if is_database(task["path"]):
        key = (task["path"], task["layer"])
    else:
        info = Path(extended(task["path"])).stat()
        key = (task["path"], task["layer"], info.st_mtime_ns, info.st_size)
    if key not in opened:
        opened.clear()
        if is_database(task["path"]):
            opened[key] = postgis.open_table(task["path"], task["password"], task["layer"])
        else:
            opened[key] = open_table(Path(task["path"]), task["format"], task["layer"])
    return opened[key]


def viewed(task: Task) -> View:
    """The raster of the task, kept open for the next question."""
    info = Path(extended(task["path"])).stat()
    key = (task["path"], task["layer"], task["crs"], info.st_mtime_ns, info.st_size)
    if key not in views:
        while len(views) >= MOST_VIEWS:
            views.pop(next(iter(views)))
        views[key] = open_view(Path(task["path"]), task["format"], task["layer"], task["crs"])
    return views[key]


def table(task: Task) -> dict[str, Any]:
    found = tabled(task)
    if task["do"] == "rows":
        order = Order(task["sort"], task["descending"], task["text"])
        return {"status": "read", **found.page(order, task["offset"], task["count"])}
    if task["do"] == "column":
        return {"status": "read", **found.summary(task["column"])}
    if task["do"] == "row":
        return {"status": "read", **found.row(task["fid"])}
    if task["do"] == "features":
        west, south, east, north = task["view"]
        shown = found.features(
            (west, south, east, north), task["pixel"], task["column"], task["crs"]
        )
        return {"status": "read", **shown}
    return {"status": "read", "shape": found.shape(task["fid"], task["crs"])}


def look(task: Task) -> dict[str, Any]:
    """Questions about a raster that is open on the map."""
    view = viewed(task)
    if task["do"] == "view":
        return {"status": "read", **view.describe()}
    if task["do"] == "values":
        return {"status": "read", **view.values(task["lon"], task["lat"])}
    wanted = task["style"]
    style = Style(
        bands=tuple(wanted["bands"]), ranges=tuple((a, b) for a, b in wanted["ranges"]),
        ramp=wanted["ramp"], index=wanted["index"], mode=wanted["mode"],
    )  # fmt: skip
    if task["do"] == "statistics":
        return {"status": "read", **view.statistics(style)}
    made = view.tile(task["z"], task["x"], task["y"], style)
    return {"status": "read", "image": base64.b64encode(made).decode("ascii") if made else None}


def write(task: Task) -> dict[str, Any]:
    try:
        return {"status": "read", "missing": convert(task)}
    except NothingThere:
        return {"status": "outside"}


LOOKS = ("view", "values", "statistics", "tile")


def borrowed_map(task: Task) -> dict[str, Any]:
    path = Path(task["path"])
    fmt = task["format"]
    if task["do"] == "first_look":
        ds, file = borrowed.reduced(path, fmt, Output(size=512))
        try:
            style = suggest.first(
                View(ds, path.stem, task["crs"]), task["name"], task.get("classes_band")
            )
            return {"status": "read", "style": style.model_dump() if style else None}
        finally:
            ds = None
            file.unlink(missing_ok=True)
    order = prepare.Order.from_task(task)
    style = RasterStyle.model_validate(task["style"]) if task.get("style") else None
    ds, file = borrowed.window(
        path,
        fmt,
        task["crs"],
        order.frame.crs,
        order.frame.bounds_of(*order.box),
        order.size(),
        bool(style and style.mode == "classes"),
    )
    view: View | None = None
    try:
        view = View(ds, path.stem, order.frame.crs)
        if style:
            return prepare.styled(view, order, task["out"], style)
        return prepare.raster(view, order, task["out"])
    finally:
        ds = None
        view = None
        file.unlink(missing_ok=True)


def prepared(task: Task) -> dict[str, Any]:
    """A layer for a map, written into the file `out` (composer/prepare.py)."""
    order = prepare.Order.from_task(task)
    if task["kind"] == "raster":
        if task.get("style"):
            return prepare.styled(
                viewed(task), order, task["out"], RasterStyle.model_validate(task["style"])
            )
        return prepare.raster(viewed(task), order, task["out"])
    return prepare.vector(
        tabled(task).layer, task["crs"], order, task["out"], task.get("field"), task.get("label")
    )


WEB = ("service", "web-picture", "web-shapes", "web-words", "web-legend")


def from_web(task: Task) -> dict[str, Any]:
    """Takes apart what the server process fetched. Readers have no internet (ADR 19)."""
    from geodacat.extract import gathered, services

    if task["do"] == "service":
        try:
            return {"status": "read", "service": services.read(Path(task["path"]))}
        except services.NotAService as error:
            return {"status": "unknown", "problem": str(error)}
    own = {
        "web-picture": gathered.picture, "web-shapes": gathered.shapes,
        "web-words": gathered.words, "web-legend": gathered.legend,
    }  # fmt: skip
    return own[task["do"]](task)


def answer(task: Task, read: Read) -> dict[str, Any]:
    try:
        if task["do"] in ("prepare", "first_look") and task.get("format") in borrowed.PLUGINS:
            return borrowed_map(task)
        if task["do"] == "series":
            from geodacat.composer import series

            return series.collect(
                tabled(task).layer, task.get("crs"), series.Series.model_validate(task["options"])
            )
        if task["do"] == "qml":
            from geodacat.composer import qml

            return qml.read(task)
        if task["do"] == "tiles":
            from geodacat.composer.basemaps import decode

            return decode.read(task)
        if task["do"] == "logo":
            from geodacat.composer.pictures import decoded

            return decoded(task["image"])
        if task["do"] == "classify":
            by = classify(tabled(task), task["field"], task["method"], task["steps"])
            return {"status": "read", "by": by.model_dump()}
        if task["do"] == "first_look":
            style = suggest.first(viewed(task), task["name"], task.get("classes_band"))
            return {"status": "read", "style": style.model_dump() if style else None}
        if task["do"] == "prepare":
            return prepared(task)
        if task["do"] == "tables":
            return {"status": "read", "tables": postgis.list_tables(task["path"], task["password"])}
        if task["do"] == "draw":
            return picture(task)
        if task["do"] in WEB:
            return from_web(task)
        if task["do"] == "area":
            return {"status": "read", **area_in(Path(task["path"]))}
        if task["do"] == "convert":
            return write(task)
        if task["do"] == "discard":
            handing.discard_layer(Path(task["path"]), task["name"])
            return {"status": "read"}
        if task["do"] in LOOKS:
            return look(task)
        return describe(task, read) if task["do"] == "read" else table(task)
    except Exception as error:  # any failure concerns this one file only
        problem = explain(error, Path(task["path"]))
        if secret := task.get("password"):
            problem = problem.replace(secret, "…")
        return {"status": "unreadable", "problem": problem}


def main(read: Read = read_asset) -> None:
    # Libraries may print. They get the error output, so that answers stay readable.
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    crash_quietly()
    step_back(IN_FRONT not in sys.argv)
    # Only on Windows does a share refuse those who have given up their rights.
    if NETWORK not in sys.argv or sys.platform != "win32":
        with suppress(OSError):  # without it, only a few files cannot be read
            use_own_temporary_folder()
        lower_own_rights(may_connect=DATABASE in sys.argv)
    set_up_gdal()
    for line in sys.stdin:
        task = json.loads(line)
        # Works even when a library hangs, because it needs no Python code to run.
        faulthandler.dump_traceback_later(task["limit"] + GRACE, exit=True)
        result = answer(task, read)
        faulthandler.cancel_dump_traceback_later()
        answers.write(to_line(result) + "\n")
        answers.flush()


if __name__ == "__main__":
    main()
