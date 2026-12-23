"""Runs the checks side by side and prints the output of those that fail.

python scripts/check.py          quick checks, before each commit
python scripts/check.py --full   also the slow tests, before each pull request
"""

import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
# Each system has code that the type check leaves out on the other one.
OTHER, GO_OTHER = ("linux", "linux") if sys.platform == "win32" else ("win32", "windows")


@dataclass(frozen=True)
class Check:
    name: str
    command: tuple[str, ...]
    folder: str = "."
    silent: bool = False  # any output means failure, as with gofmt -l
    system: str | None = None  # for which Go is to look at the code


def checks(full: bool) -> list[Check]:
    tests = (PYTHON, "-m", "pytest", "-n", "4", *(() if full else ("-m", "not slow")))
    browser = [Check("web: browser test", ("npm", "run", "-s", "e2e"), "web")] if full else []
    return [
        *browser,
        Check("server: lint", ("ruff", "check", "server", "scripts", "packaging")),
        Check("server: format", ("ruff", "format", "--check", "server", "scripts", "packaging")),
        Check("server: types", (PYTHON, "-m", "mypy")),
        Check(
            f"server: types on {OTHER}",
            (
                PYTHON,
                "-m",
                "mypy",
                "--platform",
                OTHER,
                "--cache-dir",
                f".mypy_cache/{OTHER}",
            ),
        ),
        Check("server: tests", tests),
        Check("contract", (PYTHON, "scripts/contract.py")),
        Check("web: lint and format", ("npm", "run", "-s", "lint"), "web"),
        Check("web: types", ("npm", "run", "-s", "types"), "web"),
        Check("web: tests", ("npm", "run", "-s", "test"), "web"),
        Check("native: format", ("gofmt", "-l", "."), "native", silent=True),
        Check("native: vet", ("go", "vet", "./..."), "native"),
        Check(f"native: vet for {GO_OTHER}", ("go", "vet", "./..."), "native", system=GO_OTHER),
        Check("native: tests", ("go", "test", "./..."), "native"),
    ]


def run(check: Check) -> tuple[Check, bool, float, str]:
    started = time.monotonic()
    program = shutil.which(check.command[0]) or check.command[0]
    done = subprocess.run(
        (program, *check.command[1:]),
        cwd=ROOT / check.folder,
        env={
            **os.environ,
            "CGO_ENABLED": "0",
            "NO_COLOR": "1",
            **({"GOOS": check.system} if check.system else {}),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    output = done.stdout.decode("utf-8", errors="replace").strip()
    passed = done.returncode == 0 and not (check.silent and output)
    return check, passed, time.monotonic() - started, output


def main() -> int:
    started = time.monotonic()
    # The large ones use several processors themselves. Small computers, as those of GitHub, would
    # be so crowded that tests wait too long for what they expect.
    at_once = 6 if (os.cpu_count() or 1) >= 8 else 2
    with ThreadPoolExecutor(at_once) as pool:
        results = list(pool.map(run, checks("--full" in sys.argv)))
    for check, passed, seconds, _ in results:
        print(f"{'ok    ' if passed else 'FAILED'} {check.name} ({seconds:.1f} s)")
    failed = [r for r in results if not r[1]]
    for check, _, _, output in failed:
        print(f"\n=== {check.name}\n{output}")
    print(f"\n{len(results) - len(failed)} of {len(results)} passed in "
          f"{time.monotonic() - started:.0f} s")  # fmt: skip
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
