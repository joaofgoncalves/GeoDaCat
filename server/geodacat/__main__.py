"""Command line: `python -m geodacat serve | scan FOLDER | list | selfcheck`."""

import argparse
import json
import signal
import sys
import time
from contextlib import closing
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from geodacat import __version__
from geodacat.config import DEFAULT_PORT, Settings, default_data_dir, default_web_dir
from geodacat.crawl.protection import crash_quietly
from geodacat.errors import Refused
from geodacat.place import Unreadable

if TYPE_CHECKING:
    from geodacat.catalog.database import Catalogue


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="geodacat", description="Local geospatial data catalogue")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the server")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--reload", action="store_true", help="restart when the code changes")
    serve.add_argument("--exit-with-parent", action="store_true", help="stop when input closes")

    scan = commands.add_parser("scan", help="add a folder to the catalogue, or update it")
    scan.add_argument("folder", type=Path)
    scan.add_argument("--workers", type=int, help="files read at the same time")

    listing = commands.add_parser("list", help="show the datasets in the catalogue")
    listing.add_argument("--json", action="store_true", help="one JSON object per line")
    listing.add_argument("--problems", action="store_true", help="show unreadable files instead")

    commands.add_parser("selfcheck", help="test the bundled libraries")
    place = commands.add_parser("show-place", help="show a file on a share in the file manager")
    place.add_argument("path")
    forget = commands.add_parser(
        "forget-passwords", help="remove the passwords of databases that are kept"
    )
    for command in (serve, scan, listing, forget):
        command.add_argument("--data-dir", type=Path, default=None)
    return parser


def run_selfcheck() -> int:
    from geodacat.selfcheck import run

    result = run()
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 2


def open_catalogue(settings: Settings) -> "Catalogue":
    from geodacat.catalog.database import Catalogue

    folder = settings.catalogue_dir
    return Catalogue(folder, may_begin=folder == settings.data_dir)


def run_scan(settings: Settings, folder: Path, workers: int | None) -> int:
    from geodacat.crawl import jobs, scan
    from geodacat.crawl.readers import Answer

    stop = Event()
    # The first Ctrl+C finishes the files being read. The rest continues with the next scan.
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    started, shown, done, total = time.monotonic(), 0.0, 0, 0

    def listed(listing: scan.Listing) -> None:
        nonlocal total
        total = jobs.waiting(catalogue)
        counts = ", ".join(f"{n:,} {what}" for what, n in sorted(listing.counts.items()))
        print(f"Listed in {time.monotonic() - started:.1f} s: {counts or 'nothing found'}")

    def read(job: jobs.Job, answer: Answer) -> None:
        nonlocal done, shown
        done += 1
        if answer.problem:
            print(f"  Cannot read {job.path}: {answer.problem}")
        if time.monotonic() - shown > 2:
            shown = time.monotonic()
            print(f"  Read {done:,} of {total:,}", flush=True)

    with open_catalogue(settings) as catalogue:
        source = scan.add_source(catalogue, folder)
        result = scan.scan(catalogue, source, workers, stop, listed, read, thumbs=settings.thumbs)
    if result.outcome == "offline":
        print(f"{folder} cannot be reached or is empty. Nothing was changed.", file=sys.stderr)
        return 1
    for path, problem in result.problems:
        print(f"  Cannot list {path}: {problem}")
    state = "Stopped. The next scan continues" if stop.is_set() else "Finished"
    print(f"{state} after {time.monotonic() - started:.1f} s, {done:,} read.")
    return 0


def run_list(settings: Settings, as_json: bool, problems: bool) -> int:
    if problems:
        query = """SELECT a.path, a.format, a.state, a.problem FROM asset a
                   WHERE a.state IN ('unreadable', 'missing', 'cloud-only') ORDER BY a.path"""
    else:
        query = """SELECT d.name, d.kind, d.format, d.crs_code AS crs, d.placement, a.path
                   FROM dataset d JOIN asset a ON a.id = d.asset_id
                   WHERE d.present = 1 ORDER BY a.path, d.layer"""
    with open_catalogue(settings) as catalogue, catalogue.read() as db:
        rows = [dict(row) for row in db.execute(query)]
    for row in rows:
        if as_json:
            print(json.dumps(row, ensure_ascii=False))
        else:
            print("  ".join(str(value or "-").ljust(14) for value in row.values()).rstrip())
    return 0


def run_forget_passwords(settings: Settings) -> int:
    """Before the catalogue is deleted, because nobody else would remove them."""
    import sqlite3

    from geodacat import secrets
    from geodacat.databases import has_files

    try:
        file = settings.catalogue_dir / "catalogue.sqlite"
    except Unreadable:
        return 0
    if not file.is_file():
        return 0
    with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as db:
        for (path,) in db.execute("SELECT path FROM source").fetchall():
            if not has_files(path):
                secrets.forget(path)
    return 0


def run_show_place(path: str) -> int:
    from geodacat.desktop_linux import show_place

    try:
        show_place(path)
    except Refused as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "selfcheck":
        return run_selfcheck()
    if args.command == "show-place":
        return run_show_place(args.path)
    settings = Settings(
        data_dir=(args.data_dir or default_data_dir()).resolve(),
        web_dir=default_web_dir(),
        port=getattr(args, "port", DEFAULT_PORT),
    )
    # A window about a crash would keep the server alive, and the launcher waits for its end before
    # it starts a new one. Readers inherit this, so it holds for them from their first moment.
    crash_quietly()
    if args.command == "serve":
        # Imported here so that the server never loads GDAL and workers never load the server.
        from geodacat.serve import serve, serve_with_reload

        if args.reload:
            serve_with_reload(settings)
        else:
            serve(settings, exit_with_parent=args.exit_with_parent)
        return 0

    if args.command == "forget-passwords":
        return run_forget_passwords(settings)

    from geodacat.catalog.database import CatalogueError

    try:
        if args.command == "scan":
            return run_scan(settings, args.folder, args.workers)
        return run_list(settings, args.json, args.problems)
    except (CatalogueError, Unreadable) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
