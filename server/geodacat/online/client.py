"""The layers of web services as files that readers can open.

This process fetches. A reader process takes apart what came (`ask`), because it may be damaged.
"""

import base64
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from tempfile import mkdtemp
from typing import Any
from urllib.parse import urljoin, urlsplit
from uuid import uuid4
from weakref import WeakKeyDictionary

from geodacat import secrets
from geodacat.catalog.database import Catalogue
from geodacat.crawl.protection import make_temporary_folder, remove_old_folders
from geodacat.errors import Refused
from geodacat.online import plans
from geodacat.online.address import (
    KINDS,
    Access,
    Address,
    cleaned,
    forgetting,
    is_same_server,
    layer_in,
    with_query,
)  # fmt: skip
from geodacat.online.fetch import PICTURE, Answer, Client, Unanswered
from geodacat.online.plans import Bounds, Look, NotPossible, Record

Ask = Callable[[dict[str, Any]], dict[str, Any]]
FOLDER = "web-"
KEPT = 400_000_000  # bytes of files
HOLDS = 86_400 * 30  # seconds, for the description of a service that a scan has read
PAGE = 1000  # shapes asked for at once
PAGES = 100  # of collections, for services that list a few at a time
AT_ONCE = 4
RECENT = 600  # seconds in which nobody asks a service again that has just described itself
IMAGES = {
    b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif",
    b"RIFF": "image/webp",
}  # fmt: skip


@dataclass(frozen=True)
class Local:
    """A layer, or a part of it, as a file on this computer."""

    path: Path | None  # None: nothing of it is there
    format: str
    crs: str
    partial: bool = False
    matched: int | None = None  # how many shapes there are in all
    size: tuple[int, int] | None = None  # of a picture


def media_type(data: bytes) -> str | None:
    return next((kind for start, kind in IMAGES.items() if data.startswith(start)), None)


def access_to(root: str) -> Access:
    """Windows keeps it. Also says which address the user has added, when there is no secret."""
    home = Address.parse(root).url
    known = secrets.load(root)
    if not known:
        return Access(home=home)
    try:
        return Access(**json.loads(known), home=home)
    except (ValueError, TypeError):
        return Access(home=home)


def keep_access(root: str, access: Access) -> None:
    if access:
        secrets.save(root, json.dumps(access.secrets))
    else:
        secrets.forget(root)


class Online:
    """One for each running GeoDaCat. Used by many threads."""

    def __init__(self, data_dir: Path) -> None:
        self.home = data_dir / "services"  # what services said about themselves
        self.client = Client()
        self.lock = threading.Lock()
        self.folder: Path | None = None
        self.services: dict[str, tuple[float, Record]] = {}
        self.known: dict[str, tuple[float, Local]] = {}
        self.recent: dict[str, tuple[float, Record]] = {}
        self.making = [threading.Lock() for _ in range(32)]

    # ---------- files ----------

    def place(self, name: str) -> Path:
        """For a new file, where readers may write too."""
        with self.lock:
            if self.folder is None or not self.folder.is_dir():
                home = make_temporary_folder()
                self.folder = Path(mkdtemp(prefix=f"{FOLDER}{os.getpid()}-", dir=home))
                remove_old_folders(self.folder, FOLDER)
            return self.folder / name

    def close(self) -> None:
        self.client.close()
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)

    def keep(self, key: str, found: Local, seconds: float) -> Local:
        with self.lock:
            self.known[key] = time.monotonic() + seconds, found
            files = [(k, one.path) for k, (_, one) in self.known.items() if one.path]
            sizes = {k: size_of(path) for k, path in files}
            total = sum(sizes.values())
            for old, path in files:
                if total <= KEPT:
                    break
                if old != key:
                    path.unlink(missing_ok=True)
                    del self.known[old]
                    total -= sizes[old]
        return found

    def at_hand(self, key: str) -> Local | None:
        with self.lock:
            until, found = self.known.get(key, (0.0, None))
        if found is None or until < time.monotonic() or (found.path and not found.path.is_file()):
            return None
        return found

    # ---------- what a service says about itself ----------

    def find(
        self, text: str, url: str, access: Access, ask: Ask, kind: str = ""
    ) -> list[Record]:  # fmt: skip
        """What answers at an address that somebody pasted. Tried side by side, because an
        address does not say what it leads to. The first is the most likely one. When the kind
        is known, a slow service gets the time it needs."""
        kinds = [kind] if kind else guesses(text)
        if kinds == ["tiles"]:
            return [tiles_at(url)]
        if kinds == ["arcgis"] and not kind:
            # Its WMS is better: other programs know it, and it says more about its layers.
            with suppress(Unanswered):
                other = arcgis_wms(url)
                service = self.ask_service("wms", other, access, ask, patient=False)
                return [service | {"address": other, "found_elsewhere": True}]

        def attempt(kind: str) -> Record | Unanswered:
            try:
                return self.ask_service(kind, url, access, ask, patient=len(kinds) == 1)
            except Unanswered as error:
                return error

        with ThreadPoolExecutor(AT_ONCE) as pool:
            answers = list(pool.map(attempt, kinds))
        found: dict[str, Record] = {}
        for answer in answers:
            if isinstance(answer, dict):
                found.setdefault(answer["kind"], answer)
        if not found:
            errors = [answer for answer in answers if isinstance(answer, Unanswered)]
            # A name that is asked for, or a wrong password, says more than "not found".
            raise max(errors, key=lambda e: (e.status in (401, 403), not e.status, e.status == 0))
        return list(found.values())

    def recall(self, root: str, access: Access, service: Record) -> None:
        """Somebody looks at a service, and may add it. A slow one is asked only once for the
        look, for adding it and for the first scan."""
        now = time.monotonic()
        with self.lock:
            self.recent = {k: v for k, v in self.recent.items() if v[0] > now}
            self.recent[digest(root.lower(), access.secrets)] = now + RECENT, service

    def just_said(self, root: str, access: Access, *, last: bool = False) -> Record | None:
        """`last`: the next time, the service is asked again."""
        key = digest(root.lower(), access.secrets)
        with self.lock:
            until, service = self.recent.get(key, (0.0, None))
            if last:
                self.recent.pop(key, None)
        return service if until > time.monotonic() else None

    def ask_service(
        self, kind: str, url: str, access: Access, ask: Ask, patient: bool = True
    ) -> Record:
        """`address` in the answer is where to send questions."""
        if kind == "arcgis":
            url = arcgis_map(url)
        access = access if access.home else replace(access, home=url)
        answer = self.client.get(described_at(kind, url), access, fresh=True, patient=patient)
        service = self.read_service(answer, ask)
        if collections := service.pop("collections", None):
            first = self.collections(urljoin(answer.url, collections), access, ask)
            service["layers"] = first["layers"]
            if first["kind"] == "stac":
                service["kind"] = "stac"
        elif service.get("next") and service["kind"] in ("features", "stac"):
            service["layers"] = self.collections(answer.url, access, ask)["layers"]
        service.pop("next", None)
        if service["kind"] == "arcgis":
            self.more_about_layers(service, url, access, ask)
        address = url
        if service["kind"] in ("wms", "wmts") and (named := service.get("url")):
            # Many services give an address that only works inside their own network. It is used
            # only where the user's address is a file, or where both are on one host. With a
            # password it is used only where the password may go too.
            with suppress(Refused):
                named = secure(cleaned(named)[0], url)
                same = urlsplit(named).hostname == urlsplit(url).hostname
                is_file = re.search(r"\.xml$", urlsplit(url).path, re.I) is not None
                if access:
                    is_useful = is_same_server(named, url)
                else:
                    is_useful = same or is_file or self.is_stored(url, service["kind"], access)
                address = named if is_useful else url
        if service["kind"] == "tiles":  # a TileJSON file, which names the tiles
            address = secure(urljoin(answer.url, service["layers"][0]["template"]), url)
            service["layers"][0]["template"] = address
        service["address"] = address.rstrip("?&")
        for layer in service["layers"]:
            if service["kind"] in ("features", "stac"):
                given = layer["items"] or f"{url.rstrip('/')}/collections/{layer['name']}/items"
                layer["items"] = secure(urljoin(answer.url, given), url)
        if not service["title"]:
            service["title"] = urlsplit(url).hostname or url
        # Tiles become an address with a key, as if the user had typed it (`cleaned`).
        return service if service["kind"] == "tiles" else forgetting(service, access)

    def is_stored(self, url: str, kind: str, access: Access) -> bool:
        """Whether only the description lies at this address, which comes whatever one asks."""
        question = with_query(url, [("SERVICE", kind.upper()), ("REQUEST", "GetMap")])
        with suppress(Unanswered):
            return b"_Capabilities" in self.client.get(question, access).data[:2000]
        return False

    def more_about_layers(self, service: Record, url: str, access: Access, ask: Ask) -> None:
        """Where each layer lies. The description of an ArcGIS map knows only their names."""
        if not service["title"] or UNNAMED.search(service["title"]):
            service["title"] = url.split("/")[-2].replace("_", " ")
        for layer in service["layers"]:
            layer["title"] = layer["title"] or service["title"]
        if service["images"] or service["matrices"]:
            return
        with suppress(Unanswered):
            answer = self.client.get(f"{url}/layers?f=json", access, patient=True)
            found = {one["name"]: one for one in self.read_service(answer, ask)["layers"]}
            for layer in service["layers"]:
                if more := found.get(layer["name"]):
                    layer["bbox"] = more["bbox"] or layer["bbox"]
                    layer["abstract"] = more["abstract"]
                    if more["credit"]["text"]:
                        layer["credit"] = more["credit"]

    def collections(self, url: str, access: Access, ask: Ask) -> Record:
        kind, layers = "features", []
        if "limit=" not in url and "?" not in url:  # or some hand over ten at a time
            with suppress(Unanswered):
                self.client.get(many := f"{url}?limit=1000", access, patient=True)
                url = many
        for _ in range(PAGES):
            answer = self.client.get(url, access, patient=True)
            page = self.read_service(answer, ask)
            layers += page["layers"]
            kind = "stac" if page["kind"] == "stac" else kind
            following = page.get("next")
            if not following or not page["layers"] or urljoin(answer.url, following) == url:
                break
            url = urljoin(answer.url, following)
        return {"kind": kind, "layers": list({one["name"]: one for one in layers}.values())}

    def read_service(self, answer: Answer, ask: Ask) -> Record:
        file = self.place(f"{uuid4().hex}.service")
        file.write_bytes(answer.data)
        try:
            found = ask({"do": "service", "path": str(file)})
        finally:
            file.unlink(missing_ok=True)
        if found["status"] != "read":
            raise Unanswered(found.get("problem") or "The service cannot be understood.")
        service: Record = found["service"]
        return service

    def file_of(self, root: str) -> Path:
        name = hashlib.blake2b(root.encode(), digest_size=12).hexdigest()
        return self.home / f"{name}.json.gz"

    def remember(self, root: str, service: Record) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        file = self.file_of(root)
        unfinished = file.with_suffix(f".{uuid4().hex[:8]}")
        unfinished.write_bytes(gzip.compress(json.dumps(service).encode(), 5))
        unfinished.replace(file)
        with self.lock:
            self.services[root] = time.monotonic(), service

    def forget(self, root: str) -> None:
        with self.lock:
            self.services.pop(root, None)
        with suppress(OSError):
            self.file_of(root).unlink(missing_ok=True)

    def forget_all(self) -> None:
        with self.lock:
            self.services.clear()
            self.recent.clear()
            self.known.clear()
        for file in self.home.glob("*"):
            with suppress(OSError):
                file.unlink(missing_ok=True)

    def renew(self, root: str, ask: Ask, options: Any = None) -> Record:
        """Asks the service again. For a scan. `options` hold what tiles cannot say."""
        address = Address.parse(root)
        if address.kind == "tiles":
            found = with_options(tiles_at(address.url), options)
            self.reach(found, access_to(root))
            self.remember(root, found)
            return found
        access = access_to(root)
        found = self.just_said(root, access, last=True) or self.ask_service(
            address.kind, address.url, access, ask
        )
        if found["kind"] != address.kind and {found["kind"], address.kind} != {"features", "stac"}:
            raise Unanswered(f"This is no {KINDS[address.kind]} any more.")
        self.remember(root, found)
        return found

    def reach(self, service: Record, access: Access) -> None:
        """Tiles have no description, so the topmost one says whether the service is there."""
        layer = service["layers"][0]
        url = plans.tile_url(layer["template"], layer["from_zoom"], 0, 0)
        try:
            self.client.get(url, access, limit=PICTURE, fresh=True)
        except Unanswered as error:
            if error.status not in (400, 404):  # nothing just there
                raise

    def service(self, root: str, ask: Ask) -> Record:
        """What is known already, or else asked now."""
        with self.lock:
            if known := self.services.get(root):
                return known[1]
        with suppress(OSError, ValueError, EOFError):
            kept: Record = json.loads(gzip.decompress(self.file_of(root).read_bytes()))
            # Up to 1.0.6, keys in links were kept with them.
            found = kept if "keyed" in kept else forgetting(kept, access_to(root))
            with self.lock:
                self.services[root] = time.monotonic(), found
            return found
        address = Address.parse(root)
        if address.kind == "tiles":
            found = tiles_at(address.url)
        else:
            found = self.ask_service(address.kind, address.url, access_to(root), ask)
        self.remember(root, found)
        return found

    def layer(self, path: str, ask: Ask) -> tuple[Record, Record]:
        """The service and the layer of `wms:https://...#name`."""
        root, name = str(Address.parse(path)), layer_in(path)
        service = self.service(root, ask)
        layer = next((one for one in service["layers"] if one["name"] == name), None)
        if layer is None:
            raise Unanswered("The service no longer has this layer.")
        return service, layer

    def access(self, path: str, service: Record) -> Access:
        """For what a layer names: its pictures, its legend, its next page."""
        known = access_to(str(Address.parse(path)))
        return replace(known, also=tuple(service.get("keyed", ())))

    # ---------- pictures ----------

    def pieces(
        self, plan: plans.Plan, access: Access, wanted: Callable[[], bool] = lambda: True
    ) -> list[tuple[plans.Piece, bytes]]:
        """Those that are there. Services leave out tiles where they have nothing."""

        def fetch(piece: plans.Piece) -> bytes | None:
            try:
                data = self.client.get(piece.url, access, limit=PICTURE, wanted=wanted).data
            except Unanswered as error:
                if error.status in (400, 404) and len(plan.pieces) > 1:
                    return None
                raise
            if data and media_type(data) is None and not data.startswith((b"II*", b"MM\0*", b"BM")):
                raise Unanswered(complaint(data))
            return data or None

        with ThreadPoolExecutor(AT_ONCE) as pool:
            found = list(pool.map(fetch, plan.pieces))
        return [(p, data) for p, data in zip(plan.pieces, found, strict=True) if data]

    def tile(
        self, path: str, z: int, x: int, y: int, size: int, look: Look, ask: Ask,
        wanted: Callable[[], bool] = lambda: True,
    ) -> tuple[bytes, str] | None:  # fmt: skip
        """A square of a web map. As it came, when the service can do this itself."""
        service, layer = self.layer(path, ask)
        bounds = plans.web_tile(z, x, y)
        plan = plans.plan(service, layer, plans.WEB, bounds, (size, size), look)
        if not plan.pieces:
            return None
        found = self.pieces(plan, self.access(path, service), wanted)
        if not found:
            return None
        if plan.is_exactly(plans.WEB, bounds, (size, size)) and (kind := media_type(found[0][1])):
            return found[0][1], kind
        answer = self.join(found, plan.crs, plans.WEB, bounds, (size, size), None, ask)
        if answer.get("empty"):
            return None
        return base64.b64decode(answer["image"]), "image/webp"

    def join(
        self, found: Sequence[tuple[plans.Piece, bytes]], source: str, crs: str, bounds: Bounds,
        size: tuple[int, int], out: Path | None, ask: Ask,
    ) -> dict[str, Any]:  # fmt: skip
        folder = self.place(uuid4().hex)
        folder.mkdir()
        try:
            pieces = []
            for i, (piece, data) in enumerate(found):
                (folder / str(i)).write_bytes(data)
                pieces.append(
                    {"file": str(folder / str(i)), "bounds": piece.bounds, "size": piece.size}
                )
            answer = ask(
                {
                    "do": "web-picture", "path": str(folder), "pieces": pieces, "from": source,
                    "crs": crs, "bounds": bounds, "size": size, "out": str(out) if out else None,
                }
            )  # fmt: skip
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        if answer["status"] != "read":
            raise Unanswered("The service hands over a damaged picture.")
        return answer

    def picture(
        self, path: str, crs: str, bounds: Bounds, size: tuple[int, int], look: Look, ask: Ask,
        wanted: Callable[[], bool] = lambda: True,
    ) -> Local:  # fmt: skip
        """A part of a map as a GeoTIFF, in the system of the map."""
        service, layer = self.layer(path, ask)
        shrink = min(1.0, math.sqrt(plans.SHARPEST / (size[0] * size[1])))
        size = max(1, round(size[0] * shrink)), max(1, round(size[1] * shrink))
        key = digest(path, crs, [round(v, 6) for v in bounds], size, asdict(look))
        with self.making[int(key[:2], 16) % len(self.making)]:
            if known := self.at_hand(key):
                return known
            plan = plans.plan(service, layer, crs, bounds, size, look)
            found = self.pieces(plan, self.access(path, service), wanted)
            out = self.place(f"{key}-{uuid4().hex[:6]}.tif")
            there = bool(found) and not self.join(found, plan.crs, crs, bounds, size, out, ask).get(
                "empty"
            )
            return self.keep(key, Local(out if there else None, "GeoTIFF", crs, size=size), 600)

    def cut(
        self, whole: Local, bounds: Bounds, part: Bounds, size: tuple[int, int], out: Path, ask: Ask
    ) -> bool:
        """A piece of a picture for the drawing of a map. False when there is nothing on it."""
        assert whole.path and whole.size
        pieces = [(plans.Piece("", bounds, whole.size), whole.path.read_bytes())]
        return not self.join(pieces, whole.crs, whole.crs, part, size, out, ask).get("empty")

    # ---------- shapes ----------

    def shapes(
        self, path: str, bounds: Bounds | None, most: int, ask: Ask,
        wanted: Callable[[], bool] = lambda: True,
    ) -> Local:  # fmt: skip
        """The shapes in a rectangle of degrees, or the first ones, as a GeoPackage."""
        service, layer = self.layer(path, ask)
        key = digest(path, bounds and [round(v, 7) for v in bounds], most)
        access = self.access(path, service)
        with self.making[int(key[:2], 16) % len(self.making)]:
            if known := self.at_hand(key):
                return known
            out = self.place(f"{key}-{uuid4().hex[:6]}.gpkg")
            url, form = plans.features_url(service, layer, bounds, min(PAGE, most))
            count, matched, seen = 0, None, set()
            while url and url not in seen and count < most:
                seen.add(url)
                page = self.page(url, form, access, bounds or layer.get("bbox"), out, ask, wanted)
                matched = page.get("matched") if matched is None else matched
                count += page["count"]
                if not page["count"] or (matched is not None and count >= matched):
                    url = ""
                elif form == "json" and page.get("next"):
                    url = secure(urljoin(url, page["next"]), url)
                elif (
                    service["kind"] == "wfs"
                    and service["version"] >= "2"
                    and (matched is not None or page["count"] >= PAGE)
                ):
                    url, _ = plans.features_url(service, layer, bounds, min(PAGE, most), count)
                else:
                    url = ""
            is_partial = bool(url) or (matched is not None and matched > count)
            there = out if count and out.is_file() else None
            return self.keep(key, Local(there, "GeoPackage", "EPSG:4326", is_partial, matched), 600)

    def page(
        self, url: str, form: str, access: Access, expected: Any, out: Path, ask: Ask,
        wanted: Callable[[], bool],
    ) -> dict[str, Any]:  # fmt: skip
        try:
            data = self.client.get(url, access, wanted=wanted).data
        except Unanswered as error:
            smaller = re.sub(r"(?<=[?&])limit=\d+", "limit=100", url)
            if error.status != 400 or smaller == url:
                raise  # some allow no more than a hundred
            data = self.client.get(smaller, access, wanted=wanted).data
        file = self.place(f"{uuid4().hex}.{'json' if form == 'json' else 'gml'}")
        file.write_bytes(data)
        try:
            found = ask(
                {
                    "do": "web-shapes", "path": str(file), "form": form, "out": str(out),
                    "expected": expected,
                }
            )  # fmt: skip
        finally:
            file.unlink(missing_ok=True)
        if found["status"] != "read":
            said = complaint(data) if data.lstrip()[:1] == b"<" and form == "json" else None
            raise Unanswered(said or "The service hands over something that holds no shapes.")
        return found

    # ---------- the rest ----------

    def legend(self, path: str, look: Look, ask: Ask) -> tuple[bytes, str] | None:
        service, layer = self.layer(path, ask)
        if service["kind"] == "arcgis":
            return self.arcgis_legend(service, layer, self.access(path, service), ask)
        styles = {style["name"]: style for style in layer["styles"]}
        style = styles.get(look.style) or next(iter(styles.values()), None)
        url = style["legend"] if style else ""
        if not url and service["kind"] == "wms":
            url = with_query(service["address"], [
                ("SERVICE", "WMS"), ("VERSION", service["version"]),
                ("REQUEST", "GetLegendGraphic"), ("LAYER", layer["name"]),
                ("FORMAT", "image/png"), ("STYLE", look.style),
            ])  # fmt: skip
        if not url:
            return None
        address = Address.parse(path)
        url = secure(urljoin(address.url, url), address.url)
        try:
            data = self.client.get(url, self.access(path, service), limit=PICTURE).data
        except Unanswered as error:
            if error.passing:
                raise
            return None
        kind = media_type(data)
        return (data, kind) if kind else None

    def arcgis_legend(
        self, service: Record, layer: Record, access: Access, ask: Ask
    ) -> tuple[bytes, str] | None:
        """The server hands over signs and words, so a reader puts the picture together."""
        if service["matrices"]:
            return None
        url = f"{service['address']}/legend?f=json"
        file = self.place(f"{uuid4().hex}.legend")
        file.write_bytes(self.client.get(url, access, limit=PICTURE).data)
        layers = None if service["images"] else [layer["name"], *layer["below"]]
        try:
            found = ask({"do": "web-legend", "path": str(file), "layers": layers})
        finally:
            file.unlink(missing_ok=True)
        image = found.get("image")
        return (base64.b64decode(image), "image/png") if image else None

    def about_place(
        self, path: str, longitude: float, latitude: float, zoom: int, look: Look, ask: Ask
    ) -> list[list[str]] | None:
        """What the service says about a place. None when it cannot be asked."""
        service, layer = self.layer(path, ask)
        x, y = plans.between("EPSG:4326", plans.WEB).transform(longitude, latitude)
        half = plans.EDGE / 2**zoom / 256 * 101  # a small map with the place in the middle
        bounds = (x - half, y - half, x + half, y + half)
        question = plans.info_url(service, layer, bounds, (101, 101), (50, 50), look)
        if question is None:
            return None
        url, form = question
        data = self.client.get(url, self.access(path, service), limit=PICTURE).data
        file = self.place(f"{uuid4().hex}.txt")
        file.write_bytes(data)
        try:
            found = ask({"do": "web-words", "path": str(file), "form": form})
        finally:
            file.unlink(missing_ok=True)
        lines: list[list[str]] = found.get("lines") or []
        return lines


everywhere: WeakKeyDictionary[Catalogue, Online] = WeakKeyDictionary()
beginning = threading.Lock()


def of(catalogue: Catalogue) -> Online:
    """The same for all who work with a catalogue, so that nothing is asked twice."""
    with beginning:
        return everywhere.setdefault(catalogue, Online(catalogue.path.parent))


def size_of(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def digest(*parts: Any) -> str:
    return hashlib.blake2b(json.dumps(parts, default=str).encode(), digest_size=16).hexdigest()


def complaint(data: bytes) -> str:
    """Services explain themselves in XML or JSON, with the status of an answer that worked."""
    text = data[:20_000].decode("utf-8", "replace")
    if text.lstrip().startswith("{"):
        found = re.search(r'"message"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
        text = found[1] if found else ""
    said = " ".join(re.sub(r"<[^>]*>", " ", text).split())[:300]
    return f"The service answers: {said}" if said else "The service hands over no picture."


def secure(url: str, asked: str) -> str:
    """Services behind another server often give out http addresses of themselves."""
    found, known = urlsplit(url), urlsplit(asked)
    if known.scheme == "https" and found.scheme == "http" and found.hostname == known.hostname:
        return found._replace(scheme="https", netloc=known.netloc).geturl()
    return url


def guesses(text: str) -> list[str]:
    """What an address may lead to, by its words. Asking for all of it takes a second."""
    low = text.lower()
    if re.search(r"\{-?[xyzq]\}|\$\{z\}", low):
        return ["tiles"]
    if found := re.search(r"service=(wms|wmts|wfs)", low):
        return [found[1]]
    path = urlsplit(low).path
    if path.endswith((".xml", ".json")):
        return ["file"]
    if "/rest/services" in path and "/wmts" not in path:
        return ["arcgis"]
    order = ["wms", "wmts", "wfs", "features"]
    return sorted(order, key=lambda kind: kind not in path)


def described_at(kind: str, url: str) -> str:
    if kind == "arcgis":
        return f"{url}?f=json"
    if kind in ("file", "features", "stac", "tiles") or urlsplit(url).path.lower().endswith(".xml"):
        return url
    return with_query(url, [("SERVICE", kind.upper()), ("REQUEST", "GetCapabilities")])


# What ArcGIS calls a map that nobody has named: "Map1", "Layers", or the file on somebody's disk.
UNNAMED = re.compile(r"^(map|layers|mapa|camadas|capas)\s*\d*$|\\|\.(aprx|mxd)$", re.IGNORECASE)
ARCGIS = re.compile(r"(.*?)/rest/services/(.+?)/(Map|Image|Feature)Server\b", re.IGNORECASE)


def arcgis_map(url: str) -> str:
    """The map that holds a layer or answer whose address somebody pasted. Shapes of a
    FeatureServer are mostly drawn by a map of the same name."""
    if not (found := ARCGIS.match(url)):
        return url.partition("?")[0].rstrip("/")
    kind = "Image" if found[3].lower() == "image" else "Map"
    return f"{found[1]}/rest/services/{found[2]}/{kind}Server"


def arcgis_wms(url: str) -> str:
    """ArcGIS servers keep their WMS at another address than the one people know."""
    if not (found := ARCGIS.match(url)) or found[3].lower() == "feature":
        raise Unanswered("There is no WMS beside this address.")
    return f"{found[1]}/services/{found[2]}/{found[3]}Server/WMSServer"


def tiles_at(template: str) -> Record:
    host = urlsplit(template).hostname or "Map tiles"
    return {
        "kind": "tiles", "title": host, "abstract": "", "provider": "", "terms": "",
        "version": "", "address": template,
        "layers": [
            {
                "name": "tiles", "title": host, "folder": "", "keywords": [], "styles": [],
                "abstract": "", "time": None, "about": "", "bbox": [-180.0, -85.06, 180.0, 85.06],
                "from_zoom": 0, "to_zoom": 19, "template": template, "credit": None,
            }
        ],
    }  # fmt: skip


def with_options(service: Record, options: Any) -> Record:
    """Map tiles say nothing about themselves, so the user does."""
    if service["kind"] != "tiles" or options is None:
        return service
    layer = {**service["layers"][0], "from_zoom": options.from_zoom, "to_zoom": options.to_zoom}
    if options.title:
        layer["title"] = options.title
    return {**service, "title": layer["title"], "layers": [layer]}


__all__ = ["Local", "Look", "NotPossible", "Online", "Unanswered", "of"]
