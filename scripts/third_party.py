"""Collects the licence texts of everything in the installer and refuses unexpected GPL code.

python scripts/third_party.py RUNTIME_ENV TARGET_FOLDER
"""

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEFT_OUT = {"lzo"}  # not used by any bundled file, removed by packaging/build.ps1
KNOWN_GPL = {"librttopo"}  # see docs/adr/0007-gpl-code-inside-gdal.md


@dataclass(frozen=True)
class Part:
    name: str
    version: str
    licence: str
    texts: tuple[Path, ...]


def is_gpl_only(licence: str) -> bool:
    """True when every alternative of `A OR B` is GPL or AGPL. LGPL is fine: those are DLLs."""
    return all(re.search(r"(?<!L)GPL", choice) for choice in re.split(r"\s+OR\s+", licence))


def licence_files(folder: Path) -> tuple[Path, ...]:
    if not folder.is_dir():
        return ()
    names = re.compile(r"^(licen[cs]e|copying|notice|copyright)", re.IGNORECASE)
    return tuple(p for p in sorted(folder.iterdir()) if p.is_file() and names.match(p.name))


def conda_parts(environment: Path) -> list[Part]:
    parts = []
    for path in sorted((environment / "conda-meta").glob("*.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        texts = Path(meta.get("extracted_package_dir") or "missing") / "info" / "licenses"
        found = tuple(p for p in sorted(texts.rglob("*")) if p.is_file()) if texts.is_dir() else ()
        licence = str(meta.get("license") or "not stated")
        parts.append(Part(meta["name"], meta["version"], licence, found))
    return parts


def web_parts() -> list[Part]:
    lock = json.loads((ROOT / "web" / "package-lock.json").read_text(encoding="utf-8"))
    parts = []
    for location, meta in lock["packages"].items():
        if location and not meta.get("dev") and not meta.get("optional"):
            name = location.split("node_modules/")[-1]
            licence = meta.get("license", "not stated")
            parts.append(
                Part(name, meta["version"], licence, licence_files(ROOT / "web" / location))
            )
    return parts


def data_parts() -> list[Part]:
    """Data that is copied into GeoDaCat and not installed as a package."""
    return [
        Part("GeoNames place names", "2022", "CC BY 4.0, https://www.geonames.org", ()),
        Part("Natural Earth countries", "110m", "public domain, naturalearthdata.com", ()),
    ]


def go_parts() -> list[Part]:
    """Only modules that are really compiled into GeoDaCat.exe."""
    template = "{{with .Module}}{{.Path}}|{{.Version}}|{{.Dir}}{{end}}"
    done = subprocess.run(
        ["go", "list", "-deps", "-f", template, "."],
        cwd=ROOT / "native", check=True, capture_output=True, text=True,
    )  # fmt: skip
    parts = []
    for line in sorted({x for x in done.stdout.splitlines() if x.count("|") == 2}):
        name, version, folder = line.split("|")
        if version:
            parts.append(Part(name, version, "see text", licence_files(Path(folder))))
    return parts


def main(environment: Path, target: Path) -> int:
    parts = [p for p in conda_parts(environment) if p.name not in LEFT_OUT]
    refused = [p for p in parts if is_gpl_only(p.licence) and p.name not in KNOWN_GPL]
    if refused:
        for part in refused:
            print(f"{part.name} {part.version} is {part.licence}. See ADR 7.")
        return 1
    parts += web_parts() + go_parts() + data_parts()
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    rows = ["GeoDaCat contains the following software by others. The texts are in this folder.", ""]
    for part in sorted(parts, key=lambda p: p.name.lower()):
        rows.append(f"{part.name} {part.version}: {part.licence}")
        folder = target / re.sub(r"[^\w.-]+", "_", part.name)
        for text in part.texts:
            folder.mkdir(exist_ok=True)
            shutil.copyfile(text, folder / text.name)
    (target / "THIRD-PARTY.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    without = [p.name for p in parts if not p.texts]
    print(f"{len(parts)} parts, {len(without)} without a licence text: {', '.join(without)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
