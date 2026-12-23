"""Gathers GeoDaCat for Linux in build/linux/app and packs it as .deb, .rpm and AppImage.

Run on Linux through pixi: pixi run package
--gather-only: no packages, for trying things.   --fast: packed in less time, and larger.
"""

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import elf  # noqa: E402
import make_icons  # noqa: E402
import third_party  # noqa: E402

BUILD, DIST = ROOT / "build/linux", ROOT / "dist"
APP = BUILD / "app"
RUNTIME = ROOT / ".pixi/envs/runtime"
INSTALLED = "/opt/geodacat/runtime"  # also for the AppImage, where nobody can put anything
VERSION = re.search(r'__version__ = "(.+)"', (ROOT / "server/geodacat/__init__.py").read_text())[1]  # type: ignore[index]
ARCH = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
NEWEST_GLIBC = 28  # as in pixi.toml
MOMENT = int(os.environ.get("SOURCE_DATE_EPOCH") or time.time())  # written into the packages

# What every Linux with glibc has. Anything else must be inside.
OF_THE_SYSTEM = re.compile(
    r"(libc|libm|libdl|libpthread|librt|libutil|libresolv)\.so\.\d+|ld-linux[\w.-]*"
)
PYTHON = "lib/python3.13"
# Parts of Python that GeoDaCat never uses.
NOT_OF_PYTHON = {
    "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "pydoc_data", "__pycache__", "tests",
}  # fmt: skip
FOLDERS = ("lib/gdalplugins", "lib/hdf5/plugin", "share/gdal", "share/proj", "share/zoneinfo")
FILES = ("ssl/cacert.pem",)

# The part that starts an AppImage. Built without libraries of its own, so it runs everywhere.
STARTER = "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-{}"
STARTERS = {
    "x86_64": "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
    "aarch64": "00cbdfcf917cc6c0ff6d3347d59e0ca1f7f45a6df1a428a0d6d8a78664d87444",
}


def run(*command: str | Path, folder: Path = ROOT, **more: str) -> None:
    subprocess.run([str(c) for c in command], cwd=folder, check=True, env={**os.environ, **more})


def wanted(path: Path) -> bool:
    return not NOT_OF_PYTHON & set(path.parts) and path.suffix not in (
        ".pyc",
        ".pyi",
        ".a",
        ".orig",
    )


def copy_tree(source: Path, target: Path) -> None:
    for path in source.rglob("*"):
        inside = path.relative_to(source)
        if path.is_file() and wanted(inside) and not inside.parts[0].startswith("config-3."):
            (target / inside).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target / inside)


def gather_runtime(target: Path) -> None:
    """Python, our libraries and what these need. Three quarters of the environment stay behind."""
    for folder in (PYTHON, *FOLDERS):
        copy_tree(RUNTIME / folder, target / folder)
    for file in FILES:
        (target / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RUNTIME / file, target / file)
    (target / "bin").mkdir()
    shutil.copyfile(RUNTIME / "bin/python3.13", target / "bin/python3")
    lib = RUNTIME / "lib"
    # The plugins of others name paths of the computer that built them.
    (target / PYTHON / "site-packages/conda-site.pth").unlink(missing_ok=True)
    parts = [RUNTIME / "bin/python3.13", *(p for p in target.rglob("*") if p.is_file())]
    for name, found in elf.closure([p for p in parts if elf.is_elf(p)], lib).libraries.items():
        shutil.copyfile(found, target / "lib" / name)
    settle([p for p in target.rglob("*") if p.is_file()])


def settle(files: Iterable[Path]) -> None:
    """Puts the installed place where libraries name the one they were built in.

    They look there for settings and plugins, such as openssl.cnf. On the computer of a user this
    folder would belong to anybody who has the right name. Installing a conda package works alike:
    a shorter path and zeros behind it, so that nothing in the file moves.
    """
    old, new = str(RUNTIME).encode(), INSTALLED.encode()
    if len(new) > len(old):
        raise SystemExit(f"{RUNTIME} is too short a path to build in.")
    text = re.compile(re.escape(old) + rb"[^\0]*")
    for file in files:
        content = file.read_bytes()
        if old not in content:
            continue
        if elf.is_elf(file):
            changed = text.sub(
                lambda found: found[0].replace(old, new).ljust(len(found[0]), b"\0"), content
            )
        else:
            changed = content.replace(old, new)
        file.write_bytes(changed)


def gather() -> None:
    shutil.rmtree(APP, ignore_errors=True)
    APP.mkdir(parents=True)
    run("npm", "run", "--silent", "build", folder=ROOT / "web")
    run("go", "build", "-trimpath", "-ldflags", "-s -w", "-o", APP / "geodacat", ".",
        folder=ROOT / "native", CGO_ENABLED="0")  # fmt: skip
    run("pixi", "install", "--frozen", "-e", "runtime", "--no-progress")
    gather_runtime(APP / "runtime")
    copy_tree(ROOT / "server/geodacat", APP / "server/geodacat")
    copy_tree(ROOT / "web/dist", APP / "web")
    for name in ("LICENSE", "aidecl.json"):
        shutil.copyfile(ROOT / name, APP / name)
    # The package as a whole is under GPL-3.0 (ADR 7).
    terms = [ROOT / "packaging" / name for name in ("INSTALLER-LICENCE.txt", "GPL-3.0.txt")]
    text = "\n".join(p.read_text(encoding="utf-8-sig") for p in terms).replace(
        "licenses\\", "licenses/"
    )
    (APP / "LICENCE-INSTALLER.txt").write_text(text, encoding="utf-8")
    shutil.copyfile(HERE / "fonts.conf", APP / "fonts.conf")
    if third_party.main(RUNTIME, APP / "licenses", APP / "runtime"):
        raise SystemExit(1)
    set_modes()
    # Compiled once here: the installed program never writes into its own folder. The last setting
    # keeps the compiler from storing what it uses itself, with the path of this computer.
    run(APP / "runtime/bin/python3", "-m", "compileall", "-q", "-j", "0", "-s", APP, "-p",
        "/opt/geodacat", "--invalidation-mode", "unchecked-hash", APP / "runtime" / PYTHON,
        APP / "server", PYTHONPATH="", PYTHONHOME="",
        PYTHONDONTWRITEBYTECODE="1")  # fmt: skip


def set_modes() -> None:
    for path in (APP, *APP.rglob("*")):
        path.chmod(0o755 if path.is_dir() else 0o644)
    for program in (APP / "geodacat", APP / "runtime/bin/python3"):
        program.chmod(0o755)


def verify() -> None:
    """Nothing may be missing on a computer that has only glibc, in an old enough version."""
    parts = [p for p in APP.rglob("*") if p.is_file() and elf.is_elf(p)]
    outside = elf.closure(parts, APP / "runtime/lib").outside
    strange = {k: sorted(v)[:3] for k, v in outside.items() if not OF_THE_SYSTEM.fullmatch(k)}
    if strange:
        raise SystemExit(f"Libraries are missing: {strange}")
    here = str(ROOT).encode()
    if told := [p.name for p in APP.rglob("*") if p.is_file() and here in p.read_bytes()]:
        raise SystemExit(f"These name a folder of this computer: {told}")
    newer = {p.name: n for p in parts if (n := elf.newest_glibc(p)) > NEWEST_GLIBC}
    if newer:
        raise SystemExit(f"These need a newer glibc than 2.{NEWEST_GLIBC}: {newer}")
    files = [p for p in APP.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files) / 1e6
    print(
        f"    {size:,.0f} MB in {len(files):,} files, {len(parts)} of them programs and libraries"
    )


def prepare() -> None:
    """What the packages contain beside the program."""
    make_icons.linux(BUILD / "icons")
    shutil.copyfile(HERE / "copyright", BUILD / "copyright")
    about = (HERE / "io.github.joaofgoncalves.geodacat.metainfo.xml").read_text(encoding="utf-8")
    day = time.strftime("%Y-%m-%d", time.gmtime(MOMENT))
    about = about.replace("VERSION", VERSION).replace("DATE", day)
    (BUILD / "metainfo.xml").write_text(about, encoding="utf-8")


def with_nfpm(kind: str, fast: bool) -> Path:
    name = {"deb": f"geodacat_{VERSION}_{ARCH}.deb",
            "rpm": f"geodacat-{VERSION}-1.{platform.machine()}.rpm"}[kind]  # fmt: skip
    icons = "".join(
        f"  - src: ../../build/linux/icons/{size}.png\n"
        f"    dst: /usr/share/icons/hicolor/{size}x{size}/apps/geodacat.png\n"
        for size in make_icons.LINUX_SIZES
    )
    text = (HERE / "nfpm.yaml").read_text(encoding="utf-8").replace("ICONS\n", icons)
    config = BUILD / f"nfpm-{kind}.yaml"
    config.write_text(text.replace("COMPRESSION", f"zstd:{3 if fast else 19}"), encoding="utf-8")
    run("go", "tool", "nfpm", "package", "--config", config, "--packager", kind,
        "--target", DIST / name, folder=HERE, ARCH=ARCH, VERSION=VERSION,
        SOURCE_DATE_EPOCH=str(MOMENT))  # fmt: skip
    return DIST / name


def appimage(fast: bool) -> Path:
    folder = BUILD / "AppDir"
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(APP, folder, copy_function=os.link)
    (folder / "AppRun").symlink_to("geodacat")
    shutil.copyfile(BUILD / "icons/256.png", folder / "geodacat.png")
    (folder / ".DirIcon").symlink_to("geodacat.png")
    entry = (HERE / "geodacat.desktop").read_text().replace("/usr/bin/geodacat", "geodacat")
    (folder / "geodacat.desktop").write_text(entry)
    machine = platform.machine()
    starter = BUILD / f"runtime-{machine}"
    if not starter.exists():
        with urllib.request.urlopen(STARTER.format(machine), timeout=60) as answer:
            starter.write_bytes(answer.read())
    if hashlib.sha256(starter.read_bytes()).hexdigest() != STARTERS[machine]:
        starter.unlink()
        raise SystemExit("The start part of the AppImage is not the one that was checked.")
    packed = BUILD / "app.squashfs"
    packed.unlink(missing_ok=True)
    run("mksquashfs", folder, packed, "-root-owned", "-noappend", "-quiet", "-no-progress",
        "-comp", "zstd", "-Xcompression-level", "3" if fast else "19", "-b", "1M")  # fmt: skip
    target = DIST / f"GeoDaCat-{VERSION}-{machine}.AppImage"
    with target.open("wb") as file:
        for part in (starter, packed):
            with part.open("rb") as source:
                shutil.copyfileobj(source, file)
    target.chmod(0o755)
    return target


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--gather-only", action="store_true")
    options.add_argument("--fast", action="store_true")
    chosen = options.parse_args()
    print(f"GeoDaCat {VERSION} for {ARCH}\n1/3 Gather all parts")
    gather()
    print("2/3 Look for missing libraries")
    verify()
    if chosen.gather_only:
        return
    print("3/3 Pack")
    DIST.mkdir(exist_ok=True)
    prepare()

    def pack(kind: str) -> str:
        started = time.monotonic()
        made = appimage(chosen.fast) if kind == "AppImage" else with_nfpm(kind, chosen.fast)
        seconds = time.monotonic() - started
        return f"    {made.name}: {made.stat().st_size / 1e6:,.0f} MB, {seconds:.0f} s"

    with ThreadPoolExecutor() as pool:
        for line in pool.map(pack, ("deb", "rpm", "AppImage")):
            print(line)


if __name__ == "__main__":
    main()
