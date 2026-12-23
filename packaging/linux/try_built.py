"""Tries the AppImage from dist/ with invented data and a catalogue of its own. Installs nothing.

Run through pixi: pixi run package-test. The .deb and the .rpm are tried in containers, see
test-package.sh and .github/workflows/linux-packages.yml.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main() -> int:
    images = sorted((ROOT / "dist").glob("*.AppImage"), key=lambda p: p.stat().st_mtime)
    if not images:
        print("No AppImage in dist/. Run: pixi run package")
        return 1
    with tempfile.TemporaryDirectory(prefix="GeoDaCat teste é ") as folder:
        data = Path(folder) / "Dados geográficos"
        python, scripts = sys.executable, ROOT / "scripts/demo_data.py"
        subprocess.run([python, scripts, data], check=True, stdout=subprocess.DEVNULL)
        clean = {
            name: value for name, value in os.environ.items()
            if name in ("HOME", "USER", "PATH", "LANG", "TMPDIR")
        }  # fmt: skip
        clean["GEODACAT_DATA_DIR"] = str(Path(folder) / "Catálogo")
        print(images[-1].name)
        return subprocess.run(
            [python, HERE / "try_program.py", images[-1], data], env=clean, check=False
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
