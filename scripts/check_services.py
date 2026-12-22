"""Asks every service of the directory whether it is still there. Before a release, not in the
checks, because it needs the internet and about ten minutes.

python scripts/check_services.py [FILE ...] [--pictures] [--only-silent] [--again]

FILE is a file of `server/geodacat/online/directory`, such as `dgt`; without one, all of them.
`--pictures` also asks for one picture of a layer. A server gets two questions at a time at most.
`--again` asks only those that failed the last time, one by one with a pause, because many servers
refuse when they are asked too often. The answers go to `build/services.json`, and what differs
from the directory is said at the end.
"""

import argparse
import json
import math
import queue
import sys
import tempfile
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from geodacat.crawl.readers import ReaderProcess
from geodacat.online import client, directory, plans
from geodacat.online.address import PICTURES, Address, cleaned, joined
from geodacat.online.client import Online, Unanswered
from geodacat.online.plans import Look, NotPossible

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "services.json"
HOSTS = 24  # asked side by side
LONG = 40  # addresses of one server, from which it gets two questions at a time
READERS = 4
SLOW = 15.0  # seconds, from which the directory should say so


class Readers:
    def __init__(self) -> None:
        self.free: queue.Queue[ReaderProcess] = queue.Queue()
        self.all = [ReaderProcess() for _ in range(READERS)]
        for one in self.all:
            self.free.put(one)

    def ask(self, task: dict[str, Any]) -> dict[str, Any]:
        reader = self.free.get()
        try:
            return reader.ask(task)
        finally:
            self.free.put(reader)


def middle_tile(bounds: list[float] | None, zoom_in: bool) -> tuple[int, int, int]:
    """The square of the web map with the middle of a layer, in which most of it fits."""
    west, south, east, north = bounds or (-180, -60, 180, 70)
    east += 360 if east < west else 0
    south, north = max(-80.0, south), min(80.0, north)
    x, y = plans.between("EPSG:4326", plans.WEB).transform((west + east) / 2, (south + north) / 2)
    zoom = 16 if zoom_in else round(math.log2(360 / max(0.02, east - west, north - south)))
    zoom = max(0, min(16, zoom))
    edge = 2 * plans.EDGE / 2**zoom
    last = 2**zoom - 1
    return zoom, min(last, int((x + plans.EDGE) / edge)), min(last, int((plans.EDGE - y) / edge))


def typical(layers: list[dict[str, Any]]) -> dict[str, Any]:
    """Not a group, which some services refuse to draw."""
    return next((one for one in layers if not one.get("group")), layers[0])


def look(online: Online, readers: Readers, root: str, layer: Any, zoom_in: bool) -> str:
    try:
        z, x, y = middle_tile(layer["bbox"], zoom_in)
        if deeper := max(0, layer.get("from_zoom", 0) - z):
            z, x, y = z + deeper, x << deeper, y << deeper
        made = online.tile(joined(root, layer["name"]), z, x, y, 256, Look("", ""), readers.ask)
    except (Unanswered, NotPossible) as error:
        return f"no picture: {error}"
    return "empty" if made is None or len(made[0]) < 400 else f"{len(made[0])} bytes"


def check(online: Online, readers: Readers, job: dict[str, Any], pictures: bool) -> dict[str, Any]:
    url, access = cleaned(job["address"])
    root = str(Address(job["kind"], url))
    began = time.monotonic()
    found: dict[str, Any] = {**job, "ok": False}
    try:
        if job["kind"] == "tiles":
            service = client.tiles_at(url)
            service["layers"][0] |= {"from_zoom": job["from_zoom"], "to_zoom": job["to_zoom"]}
            online.reach(service, access)
        else:
            service = online.ask_service(job["kind"], url, access, readers.ask)
        kinds = {service["kind"], job["kind"]}
        found["ok"] = bool(service["layers"]) and (len(kinds) == 1 or kinds == {"features", "stac"})
        found["layers"] = len(service["layers"])
        found["title"] = service["title"][:200]
        found["first"] = [one["title"][:60] for one in service["layers"][:4]]
        if not found["ok"]:
            found["problem"] = f"answers as {service['kind']} with {len(service['layers'])} layers"
    except Unanswered as error:
        found["problem"] = str(error)[:300]
    found["seconds"] = round(time.monotonic() - began, 1)
    if found["ok"] and pictures and job["kind"] in PICTURES:
        online.services[root] = time.monotonic(), service
        layer = typical(service["layers"])
        layer = {**layer, "bbox": None} if job["kind"] == "tiles" else layer
        found["picture"] = look(online, readers, root, layer, job["zoom_in"])
        online.services.pop(root, None)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*")
    parser.add_argument("--pictures", action="store_true")
    parser.add_argument("--only-silent", action="store_true")
    parser.add_argument("--again", action="store_true")
    chosen = parser.parse_args()
    if faults := directory.faults():
        print("\n".join(faults))
        return 1
    before: list[dict[str, Any]] = json.loads(OUT.read_text("utf-8")) if chosen.again else []
    fine = {
        (one["kind"], one["address"]) for one in before
        if one["ok"] and not one.get("picture", "").startswith("no picture")
    }  # fmt: skip
    hosts: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for shelf in directory.shelves():
        for one in shelf.services:
            if (chosen.files and shelf.file not in chosen.files) or (
                chosen.only_silent and not one.silent
            ):
                continue
            for kind, address in one.ways.items():
                if (kind, address) in fine:
                    continue
                hosts[urlsplit(address).netloc].append(
                    {
                        "file": shelf.file, "name": one.name, "kind": kind, "address": address,
                        "silent": one.silent, "slow": one.slow, "zoom_in": one.zoom_in,
                        "from_zoom": one.from_zoom, "to_zoom": one.to_zoom,
                    }
                )  # fmt: skip
    readers, lock = Readers(), threading.Lock()
    results: list[dict[str, Any]] = []
    total = sum(map(len, hosts.values()))
    print(f"{total} addresses at {len(hosts)} servers", flush=True)
    with tempfile.TemporaryDirectory() as home:
        online = Online(Path(home))

        def visit(jobs: list[dict[str, Any]]) -> None:
            silent = 0
            for job in jobs:
                # A server that is off keeps nobody waiting a hundred times.
                if silent >= 3 and job["silent"]:
                    done = {**job, "ok": False, "problem": "not asked: the server is silent"}
                else:
                    done = check(online, readers, job, chosen.pictures)
                silent = 0 if done["ok"] else silent + 1
                time.sleep(1.5 if chosen.again else 0)
                with lock:
                    results.append(done)
                    if len(results) % 100 == 0:
                        print(f"{len(results)} of {total}", flush=True)

        lists = []
        for jobs in hosts.values():
            lists += [jobs[::2], jobs[1::2]] if len(jobs) >= LONG and not chosen.again else [jobs]
        with ThreadPoolExecutor(HOSTS) as pool:
            list(pool.map(visit, sorted(lists, key=len, reverse=True)))
        online.close()
    for reader in readers.all:
        reader.close()
    asked = {(one["kind"], one["address"]) for one in results}
    kept = [one for one in before if (one["kind"], one["address"]) not in asked]
    # Of the earlier ones, only those that are in the directory still.
    listed = {way for shelf in directory.shelves() for one in shelf.services
              for way in one.ways.items()}  # fmt: skip
    results += [one for one in kept if (one["kind"], one["address"]) in listed]
    results.sort(key=lambda one: (one["file"], one["name"], one["kind"]))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(one['ok'] for one in results)} of {len(results)} answer. All of it: {OUT}")
    for title, unlike in {
        "No answer": [r for r in results if not r["ok"] and not r["silent"]],
        "Answers again, so take `silent` away": [r for r in results if r["ok"] and r["silent"]],
        "Slow": [
            r for r in results if r["ok"] and r.get("seconds", 0) > SLOW and not r["slow"]
        ],
        "No picture": [r for r in results if r.get("picture", "").startswith("no picture")],
    }.items():  # fmt: skip
        if unlike:
            print(f"\n{title}: {len(unlike)}")
        for r in unlike:
            said = r.get("picture") if title == "No picture" else r.get("problem", "")
            print(f"  {r['file']}: {r['name']} [{r['kind']}] {r.get('seconds')} s {said}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
