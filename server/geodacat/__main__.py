"""Command line: `python -m geodacat serve | inspect FILE | selfcheck`."""

import argparse
import json
import os
import sys
from pathlib import Path

from geodacat import __version__
from geodacat.config import DEFAULT_PORT, Settings, default_data_dir, default_web_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="geodacat", description="Local geospatial data catalogue")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the server")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--reload", action="store_true", help="restart when the code changes")
    serve.add_argument("--exit-with-parent", action="store_true", help="stop when input closes")

    inspect = commands.add_parser("inspect", help="print what is known about one raster file")
    inspect.add_argument("file", type=Path)

    selfcheck = commands.add_parser("selfcheck", help="test the bundled libraries")

    for command in (serve, inspect, selfcheck):
        command.add_argument("--data-dir", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings(
        data_dir=(args.data_dir or default_data_dir()).resolve(),
        web_dir=default_web_dir(),
        port=getattr(args, "port", DEFAULT_PORT),
    )
    if args.command == "serve":
        # Imported here so that the server never loads GDAL and workers never load the server.
        from geodacat.serve import serve, serve_with_reload

        if args.reload:
            serve_with_reload(settings)
        else:
            serve(settings, exit_with_parent=args.exit_with_parent)
        return 0

    settings.create_folders()
    os.environ.setdefault("GDAL_PAM_PROXY_DIR", str(settings.gdal_side_files))
    try:
        if args.command == "inspect":
            from geodacat.extract.raster import read_raster

            result = read_raster(args.file)
        else:
            from geodacat.selfcheck import run

            result = run()
    except Exception as error:  # the caller shows this message to the user
        print(f"{error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok", True) or args.command == "inspect" else 2


if __name__ == "__main__":
    sys.exit(main())
