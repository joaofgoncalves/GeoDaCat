"""Collects licence texts and source addresses of everything in the installer, and refuses parts
that may not be passed on under GPL-3.0 (ADR 7).

python scripts/third_party.py RUNTIME_ENV TARGET_FOLDER

On Linux `packaging/linux/build.py` calls it, and says what is really packed: only a part of the
environment, so most of what nobody needs has no part in this list.
"""

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = "see the page where you got this installer"  # the address of the repository, once public
# Not used by any bundled file, removed by packaging/build.ps1. Cairo brings fonts and GLib along,
# but GeoDaCat uses it with the fonts of Windows and without GLib.
LEFT_OUT = {
    "lzo", "libglib", "fonts-conda-ecosystem", "fonts-conda-forge", "font-ttf-dejavu-sans-mono",
    "font-ttf-inconsolata", "font-ttf-source-code-pro", "font-ttf-ubuntu",
}  # fmt: skip
# The package says MPL-1.1, which does not go with the GPL. The source files offer a choice.
CHOICE = "MPL-1.1 OR GPL-2.0-or-later OR LGPL-2.1-or-later"
CORRECTED = {"freexl": CHOICE, "libspatialite": CHOICE}
# Parts of Windows and its compiler, which the GPL exempts as system libraries.
SYSTEM = {"ucrt", "vc14_runtime", "vcomp14"}
NOT_WITH_GPL3 = re.compile(
    r"AGPL|(?<!L)GPL-[12]\.\d(-only)?$|MPL-1|CDDL|EPL|SSPL|BUSL|CC-BY-NC|Proprietary|not stated",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Part:
    name: str
    version: str
    licence: str
    texts: tuple[Path, ...]
    source: str


def fits_gpl3(licence: str) -> bool:
    """True when one of the alternatives of `A OR B` can be combined with GPL-3.0."""
    choices = re.split(r"\s+OR\s+", licence.strip("()"))
    return any(not any(map(NOT_WITH_GPL3.search, re.split(r"\s+AND\s+", c))) for c in choices)


def source_of(recipe: Path) -> str:
    """Where conda-forge took the source code from, as noted in the package."""
    for name in ("rendered_recipe.yaml", "meta.yaml"):
        if not (recipe / name).is_file():
            continue
        lines = (recipe / name).read_text(encoding="utf-8").splitlines()
        found, inside = [], -1
        for line in lines:
            indent = len(line) - len(line.lstrip(" -"))
            if re.match(r"^\s*source:", line):
                inside = len(line) - len(line.lstrip())
            elif inside >= 0 and line.strip() and indent <= inside:
                break
            elif inside >= 0:
                found += re.findall(r"https?://[^\s'\"]+", line)
        if found:
            return " ".join(found)
    return ""


def licence_files(folder: Path) -> tuple[Path, ...]:
    if not folder.is_dir():
        return ()
    names = re.compile(r"^(licen[cs]e|copying|notice|copyright)", re.IGNORECASE)
    return tuple(p for p in sorted(folder.iterdir()) if p.is_file() and names.match(p.name))


def conda_parts(environment: Path, packed: Path | None = None) -> list[Part]:
    parts = []
    for path in sorted((environment / "conda-meta").glob("*.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        if packed and not any((packed / name).is_file() for name in meta["files"]):
            continue
        texts = Path(meta.get("extracted_package_dir") or "missing") / "info" / "licenses"
        found = tuple(p for p in sorted(texts.rglob("*")) if p.is_file()) if texts.is_dir() else ()
        licence = CORRECTED.get(meta["name"]) or str(meta.get("license") or "not stated")
        source = source_of(Path(meta.get("extracted_package_dir") or "missing") / "info/recipe")
        source = f"{source} (built by conda-forge: {meta['url']})"
        parts.append(Part(meta["name"], meta["version"], licence, found, source.strip()))
    return parts


def web_parts() -> list[Part]:
    lock = json.loads((ROOT / "web" / "package-lock.json").read_text(encoding="utf-8"))
    parts = []
    for location, meta in lock["packages"].items():
        if location and not meta.get("dev") and not meta.get("optional"):
            name = location.split("node_modules/")[-1]
            licence = meta.get("license", "not stated")
            parts.append(
                Part(
                    name,
                    meta["version"],
                    licence,
                    licence_files(ROOT / "web" / location),
                    meta["resolved"],
                )
            )
    return parts


def data_parts() -> list[Part]:
    """Data that is copied into GeoDaCat and not installed as a package."""
    folder = ROOT / "packaging/palettes"
    return [
        Part(
            "IBM Plex Mono, Sans Condensed and Serif",
            "",
            "OFL-1.1",
            tuple(sorted((ROOT / "server/geodacat/composer/fonts").glob("*.txt"))),
            "https://github.com/google/fonts/tree/main/ofl/ibmplexmono",
        ),
        Part(
            "Copernicus Land Monitoring Service CORINE classes",
            "2018",
            "Copernicus open access",
            (),
            "https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_CORINE_V20_100m",
        ),
        Part(
            "ESA WorldCover classes (adapted)",
            "2021 v200",
            "CC BY 4.0",
            (),
            "https://doi.org/10.5281/zenodo.7254221",
        ),
        Part(
            "ColorBrewer",
            "2",
            "Apache-style",
            (folder / "ColorBrewer.txt", ROOT / "LICENSE"),
            "https://github.com/axismaps/colorbrewer",
        ),
        Part(
            "Scientific colour maps",
            "8",
            "MIT",
            (folder / "scientific.txt",),
            "https://zenodo.org/records/8409685",
        ),
        Part(
            "BIDS colour maps", "", "CC0", (folder / "CC0.txt",), "https://github.com/BIDS/colormap"
        ),
        Part(
            "cividis",
            "2017",
            "LicenseRef-Battelle",
            (folder / "cividis.txt",),
            "https://github.com/pnnl/cmaputil",
        ),
        Part(
            "Okabe-Ito",
            "3.11.0",
            "Matplotlib",
            (folder / "Okabe-Ito.txt",),
            "https://github.com/matplotlib/matplotlib/blob/v3.11.0/lib/matplotlib/_cm.py",
        ),
        Part("GeoNames place names", "2022", "CC BY 4.0", (), "https://www.geonames.org"),
        Part(
            "Natural Earth countries",
            "110m and 10m",
            "public domain",
            (),
            "https://www.naturalearthdata.com",
        ),
    ]


def linux_parts() -> list[Part]:
    fonts = ROOT / "server/geodacat/composer/fonts/standins"
    return [
        Part("Selawik", "1.01", "OFL-1.1", (fonts / "Selawik.txt",),
             "https://github.com/microsoft/Selawik/tree/1.01"),
        Part("Liberation Sans and Serif", "2.1.5", "OFL-1.1", (fonts / "Liberation.txt",),
             "https://github.com/liberationfonts/liberation-fonts/tree/2.1.5"),
        Part("Carlito", "", "OFL-1.1", (fonts / "Carlito.txt",),
             "https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/carlito"),
        Part("Gelasio", "", "OFL-1.1", (fonts / "Gelasio.txt",),
             "https://github.com/SorkinType/Gelasio/tree/7ab20e7e5c42791e603b9ee3201a0b49849cfdb2"),
        Part(
            "Start part of the AppImage (only in the AppImage)",
            "20251108",
            "MIT, with libfuse (LGPL-2.1), squashfuse (BSD-2-Clause), zstd (BSD-3-Clause) and zlib",
            tuple(sorted((ROOT / "packaging/linux/appimage-licences").glob("*.txt"))),
            "https://github.com/AppImage/type2-runtime/tree/20251108",
        ),
    ]  # fmt: skip


def go_parts() -> list[Part]:
    """Only modules that are really compiled into the program."""
    template = "{{with .Module}}{{.Path}}|{{.Version}}|{{.Dir}}{{end}}"
    done = subprocess.run(
        ["go", "list", "-deps", "-f", template, "."],
        cwd=ROOT / "native", check=True, capture_output=True, text=True,
    )  # fmt: skip
    root = subprocess.run(
        ["go", "env", "GOROOT", "GOVERSION"], check=True, capture_output=True, text=True
    ).stdout.splitlines()  # fmt: skip
    go = Part("Go", root[1].removeprefix("go"), "BSD-3-Clause", (Path(root[0]) / "LICENSE",),
              f"https://go.dev/dl/{root[1]}.src.tar.gz")  # fmt: skip
    parts = [go]
    for line in sorted({x for x in done.stdout.splitlines() if x.count("|") == 2}):
        name, version, folder = line.split("|")
        if version:
            address = f"https://{name}/tree/{version}" if "github" in name else f"https://{name}"
            parts.append(Part(name, version, "see text", licence_files(Path(folder)), address))
    return parts


def main(environment: Path, target: Path, packed: Path | None = None) -> int:
    parts = [p for p in conda_parts(environment, packed) if packed or p.name not in LEFT_OUT]
    refused = [p for p in parts if p.name not in SYSTEM and not fits_gpl3(p.licence)]
    if refused:
        for part in refused:
            print(f"{part.name} {part.version} is {part.licence}. That does not fit GPL-3.0.")
        return 1
    parts += web_parts() + go_parts() + data_parts()
    if packed:
        parts += linux_parts()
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
    rows = [
        "Where the source code of every part of this installer is.",
        "",
        f"GeoDaCat: {HOME}",
        *(f"{p.name} {p.version}: {p.source}" for p in sorted(parts, key=lambda p: p.name.lower())),
    ]
    (target / "SOURCES.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    unknown = [p.name for p in parts if not p.source or p.source.startswith("(")]
    print(f"No source address in the package: {', '.join(unknown) or 'none'}")
    without = [p.name for p in parts if not p.texts]
    print(f"{len(parts)} parts, {len(without)} without a licence text: {', '.join(without)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
