import os
import subprocess
import sys
from pathlib import Path

import fixtures
import pytest
from fixtures import Expected

from geodacat.crawl.grouping import Asset, group
from geodacat.crawl.listing import CLOUD_ONLY, File, Folder, Rules, matches, walk


def assets(root: Path, rules: Rules | None = None) -> dict[str, Asset]:
    problems: list[tuple[str, str]] = []
    rules = rules or Rules()
    found = {a.path: a for folder in walk(str(root), rules, problems) for a in group(folder, rules)}
    assert problems == []
    return found


def names(*files: str) -> Folder:
    return Folder("f", [File(name, 1, 1) for name in files])


def test_exactly_the_expected_assets_are_found(data: tuple[Path, list[Expected]]) -> None:
    folder, expected = data
    before = fixtures.snapshot(folder)
    found = {path: a.format for path, a in assets(folder).items() if not path.startswith("outros/")}
    assert found == {item.path: item.format for item in expected}
    assert fixtures.snapshot(folder) == before


def test_companions_belong_to_their_file() -> None:
    folder = names(
        "Rios.SHP", "rios.shx", "rios.dbf", "Rios.prj", "rios.shp.xml", "rios.qmd", "rio.dbf",
        "orto.tif", "orto.tfw", "orto.tif.aux.xml", "orto.tif.ovr",
    )  # fmt: skip
    found = {a.name: set(a.members) for a in group(folder, Rules())}
    assert found == {
        "Rios.SHP": {"Rios.SHP", "rios.shx", "rios.dbf", "Rios.prj", "rios.shp.xml", "rios.qmd"},
        "orto.tif": {"orto.tif", "orto.tfw", "orto.tif.aux.xml", "orto.tif.ovr"},
    }


def test_pictures_count_only_with_a_position() -> None:
    folder = names("photo.jpg", "map.jpg", "map.jgw", "scan.png", "scan.png.aux.xml")
    assert {a.name for a in group(folder, Rules())} == {"map.jpg", "scan.png"}


def test_raw_rasters_need_their_header() -> None:
    folder = names("a.bil", "b.bil", "b.hdr", "scene", "scene.hdr", "c.dat", "c.dat.hdr", "d.dat")
    assert {a.name for a in group(folder, Rules())} == {"b.bil", "scene", "c.dat"}


def test_the_signature_changes_with_any_companion() -> None:
    before = group(Folder("", [File("a.tif", 5, 1), File("a.tfw", 5, 1)]), Rules())[0]
    after = group(Folder("", [File("a.tif", 5, 1), File("a.tfw", 5, 2)]), Rules())[0]
    assert before.signature != after.signature


def test_cloud_only_files_are_recognised() -> None:
    folder = Folder("", [File("a.tif", 5, 1, cloud_only=True), File("b.tif", 5, 1)])
    assert [a.cloud_only for a in group(folder, Rules())] == [True, False]
    assert CLOUD_ONLY & 0x00400000


def test_rules(tmp_path: Path) -> None:
    for path in ("a.tif", "b.shp", "Old/c.tif", "new/deep/d.tif", "node_modules/e.tif", "._a.tif"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(b"")
    assert set(assets(tmp_path)) == {"a.tif", "b.shp", "Old/c.tif", "new/deep/d.tif"}
    assert set(assets(tmp_path, Rules(include=["*.TIF"], exclude=["old"]))) == {
        "a.tif", "new/deep/d.tif",
    }  # fmt: skip
    assert set(assets(tmp_path, Rules(max_depth=1))) == {"a.tif", "b.shp", "Old/c.tif"}
    assert matches("new/deep/d.tif", ["new/*"])


@pytest.mark.skipif(sys.platform != "win32", reason="junctions exist on Windows only")
def test_a_junction_to_a_folder_above_is_not_followed(tmp_path: Path) -> None:
    (tmp_path / "a.tif").write_bytes(b"")
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(tmp_path / "loop"), str(tmp_path)],
        check=True, capture_output=True,
    )  # fmt: skip
    try:
        assert set(assets(tmp_path)) == {"a.tif"}
    finally:
        os.rmdir(tmp_path / "loop")  # noqa: PTH106  (removes the junction, not its target)


def test_a_folder_that_does_not_exist_is_a_problem(tmp_path: Path) -> None:
    problems: list[tuple[str, str]] = []
    assert list(walk(str(tmp_path / "gone"), Rules(), problems)) == []
    assert problems[0][0] == ""
