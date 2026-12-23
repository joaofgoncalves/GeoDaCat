"""Uses an installed GeoDaCat for Linux as a person would, and says what does not work.

try_program.py PROGRAM DATA   PROGRAM: what is started, such as /usr/bin/geodacat
                              DATA: a folder made by scripts/demo_data.py

Needs nothing but Python, so the one inside the package can run it. The catalogue is the one of
the user who runs it, or GEODACAT_DATA_DIR.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "GeoDaCat"
CATALOGUE = Path(os.environ.get("GEODACAT_DATA_DIR") or HOME)
NOT_OURS = urllib.request.ProxyHandler({})  # a proxy has no business with this computer
KILL = 9
OPENER = urllib.request.build_opener(NOT_OURS)


class Failed(Exception):
    pass


def step(text: str) -> None:
    print(f"- {text}", flush=True)


def expect(condition: object, message: object) -> None:
    if not condition:
        raise Failed(message)


def until(what: str, done: Callable[[], Any], seconds: float = 60) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := done():
            return found
        time.sleep(0.2)
    raise Failed(f"waited {seconds:.0f} seconds in vain for: {what}")


class Program:
    def __init__(self, path: str) -> None:
        self.path = path
        self.url = ""
        self.launcher: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        # What another GIS program might have left in the user's settings. GeoDaCat ignores it.
        strange = {"PROJ_LIB": "/nowhere", "PYTHONHOME": "/nowhere", "LD_LIBRARY_PATH": "/nowhere"}
        self.launcher = subprocess.Popen(
            [self.path, "--background"], env={**os.environ, **strange}, start_new_session=True
        )
        self.find()

    def find(self) -> None:
        def address() -> str | None:
            try:
                url = str(json.loads((CATALOGUE / "server.json").read_text())["url"])
                with OPENER.open(f"{url}/api/health", timeout=5) as answer:
                    return url if answer.status == 200 else None
            except (OSError, ValueError, KeyError):
                return None

        self.url = until("the server", address)

    def raw(self, path: str, body: Any = None, method: str | None = None) -> tuple[bytes, str]:
        data = None if body is None else json.dumps(body).encode()
        asked = urllib.request.Request(
            self.url + path, data, {"Content-Type": "application/json"},
            method=method or ("GET" if data is None else "POST"),
        )  # fmt: skip
        try:
            with OPENER.open(asked, timeout=90) as answer:
                return answer.read(), answer.headers.get("Content-Type", "")
        except urllib.error.HTTPError as error:
            text = error.read().decode(errors="replace")[:400]
            raise Failed(f"{asked.method} {path}: {error.code} {text}") from error

    def ask(self, path: str, body: Any = None, method: str | None = None) -> Any:
        text = self.raw(path, body, method)[0]
        return json.loads(text) if text else None

    def scanned(self, source: int, seconds: float = 90) -> Any:
        def ready() -> Any:
            now = next(s for s in self.ask("/api/sources") if s["id"] == source)
            idle = now["activity"] == "idle" and not now["to_read"] and not now["to_draw"]
            return now if idle and (now["last_scan"] or {}).get("finished_at") else None

        return until("the end of the scan", ready, seconds)

    def finished(self, path: str) -> Any:
        def ready() -> Any:
            now = self.ask(path)
            return now if now["state"] != "running" else None

        return until(f"{path} to be finished", ready, 90)

    def processes(self) -> set[int]:
        """Everything that runs from the folder of the program, or was started by it."""
        found = set()
        for folder in Path("/proc").iterdir():
            if folder.name.isdigit():
                try:
                    told = (folder / "environ").read_bytes() + (folder / "cmdline").read_bytes()
                    program = str((folder / "exe").readlink())
                except OSError:
                    continue
                if program.endswith(("/geodacat", "/runtime/bin/python3")) and (
                    str(CATALOGUE).encode() in told or b"-m\0geodacat" in told
                    or b"--background" in told
                ):  # fmt: skip
                    found.add(int(folder.name))
        return found - {os.getpid()}


def snapshot(folder: Path) -> dict[str, tuple[int, int]]:
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(folder.rglob("*"))}


def use(program: Program, data: Path) -> None:
    before = snapshot(data)
    step(f"Check the libraries at {program.url}")
    report = program.ask("/api/system")
    expect(report["ok"], report)
    expect(b"GeoDaCat" in program.raw("/")[0], "the interface is served")
    state = program.ask("/api/program")
    print(f"  {state}")
    expect(state["can_quit"] and state["keeper"] in ("keyring", "file"), state)

    step("Scan a folder: facts, metadata and previews")
    source = program.ask("/api/sources", {"path": str(data)})
    now = program.scanned(source["id"])
    expect((now["datasets"], now["unreadable"], now["aside"]) == (8, 1, 1), now)
    near = {"type": "circle", "lon": -9.14, "lat": 38.75, "radius": 5000}
    expect(program.ask("/api/search", {"query": {"area": near}})["total"] >= 6, "data near Lisbon")
    expect(program.ask("/api/places?text=evora")[0]["country"] == "PT", "names of places")
    items = {item["name"]: item for item in program.ask("/api/search", {})["items"]}
    expect(all(item["preview"] == "ready" for item in items.values()), items)
    picture, kind = program.raw(f"/api/datasets/{items['Parcels']['uid']}/preview")
    expect(kind == "image/webp" and len(picture) > 1000, "a preview is a picture")

    step("Look into a table, export an image, open data on the map")
    parcels, terrain = items["Parcels"]["uid"], items["DTM_25m_2021"]["uid"]
    rows = program.ask(f"/api/datasets/{parcels}/rows?sort=0&descending=true&limit=5")
    expect(rows["total"] == 503 and len(rows["rows"]) == 5, rows["total"])
    title = urllib.parse.quote("Título")
    wishes = f"size=2000&format=png&dpi=300&title={title}&scale_bar=true&north_arrow=true"
    image, kind = program.raw(f"/api/datasets/{parcels}/image?{wishes}")
    expect(kind == "image/png" and len(image) > 10_000, "an image to keep")
    look = "bands=1&mode=relief&ramp=land&ranges=0:400"
    expect(len(program.raw(f"/api/datasets/{terrain}/tiles/10/486/392?{look}")[0]) > 500, "a tile")

    step("Copy a part of the data, ask over STAC")
    order = program.ask("/api/orders", {
        "what": {"uids": [terrain, parcels]}, "wishes": {"crs": "EPSG:32629"},
        "clip": {"type": "box", "west": -9.16, "south": 38.74, "east": -9.12, "north": 38.77},
    })  # fmt: skip
    order = program.finished(f"/api/orders/{order['uid']}")
    expect(order["state"] == "ready" and not order["failed"], order)
    expect(program.ask("/stac/search?limit=3")["numberMatched"] == 8, "datasets over STAC")

    step("Make a map of two datasets and export it")
    made = program.ask("/api/maps/from-datasets", {"what": {"uids": [terrain, parcels]}})
    for form, sign in (("pdf", b"%PDF"), ("png", b"\x89PNG"), ("svg", b"<?xml"), ("tiff", b"II*")):
        export = program.ask(
            "/api/maps/export", {"map": made["uid"], "wishes": {"format": form, "dpi": 96}}
        )
        export = program.finished(f"/api/maps/exports/{export['uid']}")
        expect(export["state"] == "ready" and not export["problems"], export)
        file = program.raw(f"/api/maps/exports/{export['uid']}/file")[0]
        expect(file.startswith(sign) and len(file) > 10_000, f"the {form} has content")
        if form == "pdf":
            expect(b"/DCTDecode" in file, "the relief lies in the PDF as a JPEG")
            expect(b"Selawik" in file, "the letters come from our own font")

    step("Make the example island, tag a dataset, back up and restore")
    island = program.ask("/api/sources/example", method="POST")
    expect(program.scanned(island["id"])["datasets"] == 12, "the example island")
    program.raw(f"/api/sources/{island['id']}", method="DELETE")
    change = program.ask("/api/tags/change", {"what": {"uids": [parcels]}, "add": ["kept"]})
    backup = program.ask("/api/backups", method="POST")["backups"][0]["name"]
    program.raw(f"/api/changes/{change['undo']}/undo", method="POST")
    expect(program.ask(f"/api/datasets/{parcels}")["tags"] == [], "the tag was taken back")
    program.raw(f"/api/backups/{urllib.parse.quote(backup)}/restore", method="POST")
    expect("kept" in program.ask(f"/api/datasets/{parcels}")["tags"], "the backup brought it back")
    expect(snapshot(data) == before, "nothing in the folder of the data has changed")

    step("Nothing listens to the network")
    network = program.ask("/api/network")
    expect(not network["on"] and not network["running"], network)
    port = f":{urllib.parse.urlsplit(program.url).port:04X}"
    lines = [
        line.split() for file in ("tcp", "tcp6") if Path(f"/proc/net/{file}").exists()
        for line in Path(f"/proc/net/{file}").read_text().splitlines()[1:]
    ]  # fmt: skip
    places = [line[1] for line in lines if line[3] == "0A" and line[1].endswith(port)]
    expect(places == [f"0100007F{port}"], places)  # 127.0.0.1


def crash(program: Program) -> None:
    step("End the server: it must come back by itself")
    before = program.ask("/api/health")["process_id"]
    os.kill(before, KILL)
    time.sleep(1)
    program.find()
    expect(program.ask("/api/health")["process_id"] != before, "another server")
    expect(program.ask("/api/search", {})["total"] == 8, "the catalogue survived")

    step("End the launcher: nothing may stay behind")
    assert program.launcher is not None
    ours = program.processes()
    expect(program.ask("/api/health")["process_id"] in ours, "the processes are found")
    launcher = min(p for p in ours if Path(f"/proc/{p}/exe").readlink().name == "geodacat")
    os.kill(launcher, KILL)
    until("all processes to end", lambda: not program.processes(), 30)
    program.launcher.wait(30)


def quit_in_order(program: Program) -> None:
    step("Start it again, ask for it twice, quit")
    program.start()
    expect(program.ask("/api/search", {})["total"] == 8, "the catalogue is still there")
    subprocess.run([program.path, "--background"], check=True, timeout=60)  # is there already
    subprocess.run([program.path, "--quit"], check=True, timeout=60)
    until("all processes to end", lambda: not program.processes(), 30)
    log = (CATALOGUE / "logs/server.log").read_text(encoding="utf-8").strip().splitlines()
    expect("Finished server process" in log[-1], log[-1])
    expect(not (CATALOGUE / "server.json").exists(), "the state file is gone")
    modes = {p.name: oct(p.stat().st_mode & 0o777) for p in (CATALOGUE, *CATALOGUE.iterdir())}
    expect(modes[CATALOGUE.name] == "0o700", modes)


def main() -> int:
    program, data = Program(sys.argv[1]), Path(sys.argv[2]).resolve()
    if (CATALOGUE / "catalogue.sqlite").exists():
        print(f"There is a catalogue in {CATALOGUE} already, which is left alone.")
        return 2
    try:
        step(f"Start {program.path}")
        program.start()
        use(program, data)
        crash(program)
        quit_in_order(program)
    except (Failed, OSError, subprocess.SubprocessError) as error:
        print(f"FAILED: {error}")
        for log in sorted((CATALOGUE / "logs").glob("*.log")):
            print(
                f"== {log.name}\n" + "\n".join(log.read_text(errors="replace").splitlines()[-30:])
            )
        for process in program.processes():
            os.kill(process, KILL)
        return 1
    print("Everything works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
