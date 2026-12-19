"""Keeps the API description and the TypeScript types in step with the server.

python scripts/contract.py --write   regenerate both files
python scripts/contract.py           fail if either is out of date
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESCRIPTION = ROOT / "docs" / "openapi.json"
TYPES = ROOT / "web" / "src" / "api" / "schema.d.ts"


def describe() -> str:
    from geodacat.api.app import create_app
    from geodacat.config import Settings

    app = create_app(Settings(data_dir=Path("unused"), web_dir=Path("unused")))
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def typescript(description: str) -> str:
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js was not found. Run this through pixi.")
    tool = ROOT / "web" / "node_modules" / "openapi-typescript" / "bin" / "cli.js"
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "openapi.json", Path(folder) / "schema.d.ts"
        source.write_text(description, encoding="utf-8")
        subprocess.run(
            [node, str(tool), str(source), "-o", str(target), "--default-non-nullable", "false"],
            check=True,
            capture_output=True,
        )
        return target.read_text(encoding="utf-8")


def main() -> int:
    description = describe()
    wanted = {DESCRIPTION: description, TYPES: typescript(description)}
    if "--write" in sys.argv:
        for path, text in wanted.items():
            path.write_text(text, encoding="utf-8", newline="\n")
        return 0
    stale = [p for p, t in wanted.items() if not p.is_file() or p.read_text("utf-8") != t]
    for path in stale:
        print(f"{path.relative_to(ROOT)} is out of date. Run: pixi run contract")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
