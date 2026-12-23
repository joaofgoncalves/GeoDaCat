"""Scans stay behind what the user does. Readers that somebody waits for do not: on a busy computer
they would get no time at all."""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from geodacat.catalog.database import Catalogue
from geodacat.composer.service import Layers
from geodacat.crawl.readers import ReaderProcess
from geodacat.crawl.service import Crawler


def priority(process: subprocess.Popen[bytes]) -> int:
    """Higher means less time, on both systems."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetPriorityClass.argtypes = kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, process.pid)  # may only ask about it
        try:
            found = kernel.GetPriorityClass(handle)
        finally:
            kernel.CloseHandle(handle)
        order = {0x20: 0, 0x4000: 1, 0x40: 2}  # normal, below normal, idle
        return order[found]
    return os.getpriority(os.PRIO_PROCESS, process.pid)


@pytest.mark.parametrize("in_front", [True, False])
def test_only_readers_that_nobody_waits_for_step_back(in_front: bool, tmp_path: Path) -> None:
    plain = subprocess.Popen(
        [sys.executable, "-c", "input()"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL
    )
    reader = ReaderProcess(in_front=in_front)
    try:
        assert reader.read(tmp_path / "nothing.gpkg", "GeoPackage").status == "unreadable"
        assert reader.process
        # Whoever runs the tests may have a lower priority already, as on the computers of GitHub.
        usual = priority(plain)
        lowered = 1 if sys.platform == "win32" else min(usual + 5, 19)
        assert priority(reader.process) == (usual if in_front else lowered)
    finally:
        reader.close()
        plain.communicate(b"\n")


@pytest.fixture
def crawler(tmp_path: Path) -> Iterator[Crawler]:
    with Catalogue(tmp_path) as catalogue:
        crawler = Crawler(catalogue, tmp_path / "thumbs", workers=1)
        crawler.start()
        try:
            yield crawler
        finally:
            crawler.stop()


def test_pictures_tables_and_tiles_come_before_scans(crawler: Crawler) -> None:
    waited_for = [crawler.viewer, crawler.browser, *crawler.lookers.workers]
    assert all(worker.local.in_front and worker.remote.in_front for worker in waited_for)
    assert crawler.workers and not any(worker.local.in_front for worker in crawler.workers)


def test_maps_on_the_screen_come_before_exports(tmp_path: Path) -> None:
    with Catalogue(tmp_path) as catalogue:
        for in_front in (True, False):
            layers = Layers(catalogue, in_front=in_front)
            try:
                assert all(worker.local.in_front == in_front for worker in layers.workers)
            finally:
                layers.stop()
