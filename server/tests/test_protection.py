"""Whose files these are, before a program among them is started."""

import sys
from pathlib import Path

import pytest

from geodacat.crawl import protection
from geodacat.extract import borrowed

if sys.platform != "win32":
    pytest.skip("Accounts of Windows", allow_module_level=True)
assert sys.platform == "win32"  # the type check leaves out the rest on other systems

from geodacat.crawl import rights_windows  # noqa: E402


def test_files_of_this_user_and_of_windows_are_trusted(tmp_path: Path) -> None:
    file = tmp_path / "tool.exe"
    file.write_bytes(b"MZ")
    assert rights_windows.own_account().startswith("S-1-")
    assert protection.is_ours(file) and protection.is_ours(tmp_path)
    assert rights_windows.owner_of(Path(r"C:\Windows\explorer.exe")) in rights_windows.KEEPERS
    assert not protection.is_ours(tmp_path / "nothing.exe")


def test_a_program_that_another_account_has_put_there_is_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("bin/gdalinfo.exe", "bin/gdal.dll", "apps/gdal/lib/gdalplugins/gdal_MrSID.dll"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"MZ")
    names = {path.name for path in borrowed.programs(tmp_path)}
    assert names == {"bin", "gdalplugins", "gdalinfo.exe", "gdal.dll", "gdal_MrSID.dll"}
    mine, stranger = rights_windows.own_account(), "S-1-5-21-1-2-3-1002"
    monkeypatch.setattr(
        rights_windows, "owner_of", lambda path: stranger if path.suffix == ".dll" else mine
    )
    assert protection.is_ours(tmp_path / "bin/gdalinfo.exe")
    assert not protection.is_ours(tmp_path / "bin/gdal.dll")
