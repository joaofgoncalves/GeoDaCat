"""What a web service says about itself. Runs only in a worker process.

The document was fetched by the server process. It comes from a stranger, so nothing in it is
taken for granted, and all lists have an end.
"""

import html
import json
import math
import re
from collections.abc import Iterator
from datetime import datetime, timedelta
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError, ProjError

from geodacat.extract.clean import readable

MOST_LAYERS = 20_000
MOST_ITEMS = 60
MOST_TIMES = 20_000
MOST_SYSTEMS = 10_000
TEXT = 4000
METRE = 0.00028  # of a pixel, as the standards for scales have it
WORLD = [-180.0, -90.0, 180.0, 90.0]

Element = ElementTree.Element
Record = dict[str, Any]


class NotAService(Exception):
    """The message is for the user."""


def read(path: Path) -> dict[str, Any]:
    """Kind, title and layers, whatever kind of service it is."""
    data = path.read_bytes()
    start = data.lstrip()[:1]
    if start in (b"{", b"["):
        return of_json(json.loads(data))
    if start != b"<":
        raise NotAService("The answer is not the description of a web service.")
    if re.match(rb"\s*(<!--.*?-->\s*)*<(!doctype\s+html|html)", data[:2000], re.I | re.S):
        raise NotAService("There is a web page at this address, not a web service.")
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise NotAService("The description of the service is damaged.") from error
    name = local(root)
    if name in ("WMS_Capabilities", "WMT_MS_Capabilities"):
        return wms(root)
    if name == "WFS_Capabilities":
        return wfs(root)
    if name == "Capabilities" and first(root, "Contents") is not None:
        if any(True for _ in root.iter() if local(_) == "TileMatrixSet"):
            return wmts(root)
        raise NotAService("GeoDaCat does not know this kind of service.")
    if name in ("ServiceExceptionReport", "ExceptionReport"):
        said = " ".join(" ".join(root.itertext()).split())[:300]
        raise NotAService(f"The service answers: {said or 'an error without a reason'}")
    raise NotAService("GeoDaCat does not know this kind of service.")


# ---------- XML without its namespaces ----------


def local(element: Element) -> str:
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def every(element: Element | None, name: str) -> Iterator[Element]:
    """Direct children."""
    if element is not None:
        yield from (child for child in element if local(child) == name)


def first(element: Element | None, *path: str) -> Element | None:
    for name in path:
        element = next(every(element, name), None)
    return element


def text(element: Element | None, *path: str) -> str:
    found = first(element, *path) if path else element
    return " ".join(readable("".join(found.itertext())).split())[:TEXT] if found is not None else ""


def plain(value: Any) -> str:
    """Some services write their descriptions as web pages."""
    words = readable(str(value or ""))
    if "<" in words and ">" in words:
        parser = Words()
        parser.feed(words)
        words = " ".join(parser.words)
    elif "&" in words:
        words = html.unescape(words)
    return " ".join(words.split())[:TEXT]


class Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.words: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self.hidden += tag in ("script", "style")

    def handle_endtag(self, tag: str) -> None:
        self.hidden -= tag in ("script", "style") and self.hidden > 0

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.words.append(data)


def link(element: Element | None) -> str:
    if element is None:
        return ""
    found = next((v for k, v in element.attrib.items() if k.rpartition("}")[2] == "href"), "")
    return found.strip()[:2000]


def number(value: Any) -> float | None:
    try:
        found = float(value)
    except (TypeError, ValueError):
        return None
    return found if math.isfinite(found) else None


def box(west: Any, south: Any, east: Any, north: Any) -> list[float] | None:
    """In degrees. West is greater than east for places on both sides of the antimeridian."""
    found = [number(v) for v in (west, south, east, north)]
    if any(v is None for v in found):
        return None
    w, s, e, n = (float(v or 0) for v in found)
    if s > n or n < -90 or s > 90 or (w == e and s == n == 0):
        return None
    if e - w >= 360:
        w, e = -180.0, 180.0
    if not (-180 <= w <= 180 and -180 <= e <= 180):  # 0 to 360, or a little too much
        w, e = ((v + 180) % 360 - 180 if not -180 <= v <= 180 else v for v in (w, e))
    return [w, max(-90.0, s), e, min(90.0, n)]


def corners(element: Element | None) -> list[float] | None:
    low, high = text(element, "LowerCorner").split(), text(element, "UpperCorner").split()
    return box(*low[:2], *high[:2]) if len(low) >= 2 and len(high) >= 2 else None


def code_of(name: str) -> str:
    """`EPSG:3857` for the many ways to write it."""
    name = name.strip()
    if re.search(r"CRS:?84$", name, re.I):
        return "CRS:84"
    if found := re.search(r"EPSG[:/]+(?:[\d.]*[:/]+)*(\d{4,6})$", name, re.I):
        number = "3857" if found[1] in ("900913", "102100", "102113") else found[1]
        return f"EPSG:{number}"
    if "googlemapscompatible" in name.lower():
        return "EPSG:3857"
    return name[:100]


@lru_cache(maxsize=2000)
def system(code: str) -> CRS | None:
    try:
        return CRS.from_user_input("OGC:CRS84" if code == "CRS:84" else code)
    except CRSError:
        return None


def is_north_first(code: str) -> bool:
    """Whether the official definition names the northing before the easting."""
    if not code.startswith("EPSG:"):
        return False
    ref = system(code)
    axes = ref.axis_info if ref else []
    return bool(axes) and axes[0].direction.lower() in ("north", "south") and code != "EPSG:3857"


def keywords(element: Element | None) -> list[str]:
    lists = [e for name in ("KeywordList", "Keywords") for e in every(element, name)]
    found = [text(word) for one in lists for word in every(one, "Keyword")]
    if not found and lists:  # version 1.0 of WFS has them in one line
        found = [word.strip() for word in text(lists[0]).split(",")]
    return [word for word in dict.fromkeys(found) if word][:MOST_ITEMS]


def times(said: str, usual: str = "") -> dict[str, Any] | None:
    """Single moments, or periods as `from/to/step`."""
    found = [part.strip() for part in re.split(r"[,\s]+", said) if part.strip()]
    if not found:
        return None
    if usual in ("", "current", "default"):
        usual = found[-1].split("/")[1] if "/" in found[-1] else found[-1]
    return {"default": usual, "values": found[-MOST_TIMES:]}


def folder_name(title: str) -> str:
    return title.replace("/", "\u2215").replace("\\", "\u2216").strip()[:200]


# ---------- WMS ----------


def wms(root: Element) -> dict[str, Any]:
    service, capability = first(root, "Service"), first(root, "Capability")
    get_map = first(capability, "Request", "GetMap")
    info = first(capability, "Request", "GetFeatureInfo")
    systems: list[list[str]] = []
    layers: list[Record] = []
    service_title = text(service, "Title")

    def visit(element: Element, above: dict[str, Any], folder: str, depth: int) -> None:
        if depth > 30 or len(layers) >= MOST_LAYERS:
            return
        here = dict(above)
        named = [
            code_of(code)
            for tag in ("CRS", "SRS")
            for one in every(element, tag)
            for code in text(one).split()
        ]
        if named:
            here["crs"] = list(dict.fromkeys([*named, *above["crs"]]))[:MOST_SYSTEMS]
        extent = first(element, "EX_GeographicBoundingBox")
        lonlat = first(element, "LatLonBoundingBox")
        found = None
        if extent is not None:
            found = box(*(text(extent, f"{side}Bound{which}") for side, which in (
                ("west", "Longitude"), ("south", "Latitude"),
                ("east", "Longitude"), ("north", "Latitude"))))  # fmt: skip
        elif lonlat is not None:
            found = box(*(lonlat.get(k) for k in ("minx", "miny", "maxx", "maxy")))
        here["bbox"] = found or above["bbox"]
        own = [
            {"name": text(s, "Name"), "title": text(s, "Title")[:200],
             "legend": link(first(s, "LegendURL", "OnlineResource"))}
            for s in every(element, "Style")
        ]  # fmt: skip
        if own:
            names = {s["name"] for s in own}
            kept = [s for s in above["styles"] if s["name"] not in names]
            here["styles"] = [*own, *kept][:MOST_ITEMS]
        for name in ("Dimension", "Extent"):  # version 1.1 keeps the values apart
            for one in every(element, name):
                if (one.get("name") or "").lower() == "time" and text(one):
                    here["time"] = times("".join(one.itertext()), one.get("default") or "")
        credit = first(element, "Attribution")
        if credit is not None:
            here["credit"] = {
                "text": text(credit, "Title"),
                "url": link(first(credit, "OnlineResource")),
            }
        for tag, key in (
            ("MinScaleDenominator", "from_scale"),
            ("MaxScaleDenominator", "to_scale"),
        ):
            here[key] = number(text(element, tag)) or above[key]
        if element.get("queryable") is not None:
            here["queryable"] = element.get("queryable") in ("1", "true")
        name, title = text(element, "Name"), text(element, "Title")
        if name:
            about = first(element, "MetadataURL", "OnlineResource")
            if here["crs"] not in systems:
                systems.append(here["crs"])
            layers.append(
                {
                    "name": name, "title": title or name, "folder": folder,
                    "abstract": plain(text(element, "Abstract")), "keywords": keywords(element),
                    "bbox": here["bbox"], "systems": systems.index(here["crs"]),
                    "styles": here["styles"], "time": here["time"], "credit": here["credit"],
                    "from_scale": here["from_scale"], "to_scale": here["to_scale"],
                    "queryable": here["queryable"], "about": link(about),
                    "opaque": element.get("opaque") in ("1", "true"),
                    # Some services draw all of a group at once, others refuse.
                    "group": first(element, "Layer") is not None,
                }
            )  # fmt: skip
        below = folder
        if depth or (name and title != service_title):
            below = "/".join(part for part in (folder, folder_name(title or name)) if part)
        for child in every(element, "Layer"):
            visit(child, here, below, depth + 1)

    start: dict[str, Any] = {
        "crs": [], "bbox": None, "styles": [], "time": None, "credit": None,
        "from_scale": None, "to_scale": None, "queryable": False,
    }  # fmt: skip
    for top in every(capability, "Layer"):
        visit(top, start, "", 0)
    return {
        "kind": "wms", "version": root.get("version") or "1.3.0", **about_service(service),
        "formats": [text(f).lower() for f in every(get_map, "Format")][:MOST_ITEMS],
        "info_formats": [text(f).lower() for f in every(info, "Format")][:MOST_ITEMS],
        "url": link(first(get_map, "DCPType", "HTTP", "Get", "OnlineResource")),
        "widest": number(text(service, "MaxWidth")), "highest": number(text(service, "MaxHeight")),
        "systems": systems, "layers": layers,
    }  # fmt: skip


def about_service(service: Element | None, provider: str = "") -> dict[str, Any]:
    contact = first(service, "ContactInformation", "ContactPersonPrimary", "ContactOrganization")
    terms = [text(service, name) for name in ("AccessConstraints", "Fees")]
    said = [t for t in terms if t.strip(" .").lower() not in ("", "none", "no conditions apply")]
    return {
        "title": text(service, "Title"), "abstract": plain(text(service, "Abstract")),
        "provider": provider or text(contact), "terms": plain(" · ".join(dict.fromkeys(said))),
    }  # fmt: skip


# ---------- WMTS ----------


def wmts(root: Element) -> dict[str, Any]:
    contents = first(root, "Contents")
    sets = {}
    for one in every(contents, "TileMatrixSet"):
        name, code = text(one, "Identifier"), code_of(text(one, "SupportedCRS"))
        if matrices := [m for m in map(matrix_in(code), every(one, "TileMatrix")) if m]:
            matrices.sort(key=lambda m: -m["pixel"])
            sets[name] = {"crs": code, "matrices": matrices}
    layers: list[Record] = []
    for one in every(contents, "Layer"):
        if len(layers) >= MOST_LAYERS:
            break
        name = text(one, "Identifier")
        used = [text(link_, "TileMatrixSet") for link_ in every(one, "TileMatrixSetLink")]
        styles = [
            {"name": text(s, "Identifier"), "title": text(s, "Title")[:200],
             "legend": link(first(s, "LegendURL"))}
            for s in sorted(every(one, "Style"), key=lambda s: s.get("isDefault") != "true")
        ]  # fmt: skip
        templates = [
            {"format": (r.get("format") or "").lower(), "url": (r.get("template") or "")[:2000]}
            for r in every(one, "ResourceURL") if r.get("resourceType") == "tile"
        ]  # fmt: skip
        time = None
        others = {}
        for dimension in every(one, "Dimension"):
            called = text(dimension, "Identifier")
            values = ",".join(text(v) for v in every(dimension, "Value"))
            if called.lower() == "time":
                time = times(values, text(dimension, "Default"))
                if time:
                    time["name"] = called
            elif called:
                others[called] = text(dimension, "Default") or values.split(",")[0]
        extent = first(one, "WGS84BoundingBox")
        layers.append(
            {
                "name": name, "title": text(one, "Title") or name, "folder": "",
                "abstract": plain(text(one, "Abstract")), "keywords": keywords(one),
                "bbox": corners(extent), "sets": [s for s in used if s in sets][:MOST_ITEMS],
                "styles": styles[:MOST_ITEMS], "time": time, "others": others,
                "formats": [text(f).lower() for f in every(one, "Format")][:MOST_ITEMS],
                "templates": templates[:MOST_ITEMS], "credit": None,
                "about": link(first(one, "Metadata")),
            }
        )  # fmt: skip
    address = ""
    for operation in every(first(root, "OperationsMetadata"), "Operation"):
        if operation.get("name") == "GetTile":
            address = link(first(operation, "DCP", "HTTP", "Get"))
    return {
        "kind": "wmts", "version": root.get("version") or "1.0.0",
        **about_service(
            first(root, "ServiceIdentification"), text(root, "ServiceProvider", "ProviderName")
        ),
        "url": address, "sets": sets, "layers": layers,
    }  # fmt: skip


def matrix_in(code: str) -> Any:
    ref = system(code)
    unit = 1.0
    if ref is not None:
        axis = ref.axis_info[0].unit_conversion_factor if ref.axis_info else 1.0
        # Degrees are given in radians there. The standard wants them as metres on the equator.
        unit = 1 / 111319.49079327358 if ref.is_geographic else 1 / (axis or 1.0)
    swap = is_north_first(code)

    def matrix(one: Element) -> dict[str, Any] | None:
        corner = [number(v) for v in text(one, "TopLeftCorner").split()]
        scale = number(text(one, "ScaleDenominator"))
        sizes = [number(text(one, n)) for n in
                 ("TileWidth", "TileHeight", "MatrixWidth", "MatrixHeight")]  # fmt: skip
        if not scale or len(corner) != 2 or None in corner or not all(sizes):
            return None
        x, y = (float(v or 0) for v in corner)
        # A few services write the corner the other way round. Nothing lies beyond 90 north.
        if swap and not (ref is not None and ref.is_geographic and abs(x) > 90.001):
            x, y = y, x
        return {
            "id": text(one, "Identifier"), "pixel": scale * METRE * unit, "left": x, "top": y,
            "width": int(sizes[0] or 0), "height": int(sizes[1] or 0),
            "columns": int(sizes[2] or 0), "rows": int(sizes[3] or 0),
        }  # fmt: skip

    return matrix


# ---------- WFS ----------


def wfs(root: Element) -> dict[str, Any]:
    service = first(root, "ServiceIdentification")
    service = service if service is not None else first(root, "Service")
    formats: list[str] = []
    for operation in every(first(root, "OperationsMetadata"), "Operation"):
        if operation.get("name") != "GetFeature":
            continue
        for parameter in every(operation, "Parameter"):
            if (parameter.get("name") or "").lower() == "outputformat":
                formats += [text(v) for v in parameter.iter() if local(v) == "Value"]
    if old := first(root, "Capability", "Request", "GetFeature", "ResultFormat"):
        formats += [local(one) for one in old]
    layers: list[Record] = []
    types = list(every(first(root, "FeatureTypeList"), "FeatureType"))[:MOST_LAYERS]
    spaces = {text(one, "Name").rpartition(":")[0] for one in types}
    for one in types:
        name = text(one, "Name")
        code = next((c for tag in ("DefaultCRS", "DefaultSRS", "SRS") if (c := text(one, tag))), "")
        old_box = first(one, "LatLongBoundingBox")
        extent = corners(first(one, "WGS84BoundingBox")) or (
            box(*(old_box.get(k) for k in ("minx", "miny", "maxx", "maxy")))
            if old_box is not None else None
        )  # fmt: skip
        own = [text(f) for f in every(first(one, "OutputFormats"), "Format")]
        space = name.rpartition(":")[0]
        layers.append(
            {
                "name": name, "title": text(one, "Title") or name,
                "folder": folder_name(space) if len(spaces) > 1 else "",
                "abstract": plain(text(one, "Abstract")), "keywords": keywords(one),
                "bbox": extent, "crs": code_of(code), "formats": own[:MOST_ITEMS],
                "styles": [], "time": None, "credit": None,
                "about": link(first(one, "MetadataURL")) or text(one, "MetadataURL"),
            }
        )  # fmt: skip
    return {
        "kind": "wfs", "version": root.get("version") or "2.0.0",
        **about_service(service, text(root, "ServiceProvider", "ProviderName")),
        "formats": list(dict.fromkeys(formats))[:MOST_ITEMS], "layers": layers,
    }  # fmt: skip


# ---------- OGC API and STAC ----------


def of_json(found: Any) -> dict[str, Any]:
    if not isinstance(found, dict):
        raise NotAService("The answer is not the description of a web service.")
    if isinstance(error := found.get("error"), dict):  # as ArcGIS servers say it, with status 200
        if error.get("code") in (401, 403, 498, 499):
            raise NotAService("The service asks for a user name and password.")
        raise NotAService(f"The service answers: {plain(error.get('message'))[:300] or 'an error'}")
    if "currentVersion" in found or ("layers" in found and "tables" in found):
        return arcgis(found)
    links = [one for one in found.get("links") or [] if isinstance(one, dict)][:1000]
    conforms = " ".join(map(str, found.get("conformsTo") or []))
    is_stac = "stac_version" in found or "stacspec.org" in conforms
    if isinstance(tiles := found.get("tiles"), list) and tiles and "links" not in found:
        return tile_json(found, str(tiles[0]))
    if "collections" not in found:
        lists = [one for one in links if one.get("rel") in ("data", "collections")]
        if not lists:
            if is_stac:
                raise NotAService(
                    "This STAC catalogue consists of files only. GeoDaCat needs one that can be "
                    "searched (a STAC API)."
                )
            raise NotAService("GeoDaCat does not know this kind of service.")
        wanted = next((one for one in lists if "json" in str(one.get("type"))), lists[0])
        return {
            "kind": "stac" if is_stac else "features", "title": plain(found.get("title")),
            "abstract": plain(found.get("description")), "provider": "", "terms": "",
            "version": str(found.get("stac_version") or ""), "layers": [],
            "collections": str(wanted.get("href") or ""),
        }  # fmt: skip
    layers = [
        record
        for one in (found.get("collections") or [])[:MOST_LAYERS]
        if isinstance(one, dict) and (record := collection(one))
    ]
    after = next((str(one.get("href")) for one in links if one.get("rel") == "next"), "")
    return {
        "kind": "stac" if is_stac or any(one["is_stac"] for one in layers) else "features",
        "title": plain(found.get("title")), "abstract": plain(found.get("description")),
        "provider": "", "terms": "", "version": "", "layers": layers, "next": after,
    }  # fmt: skip


def collection(one: dict[str, Any]) -> Record | None:
    name = str(one.get("id") or one.get("name") or "")
    if not name or one.get("itemType", "feature") not in ("feature", "Feature"):
        return None
    links = [link_ for link_ in one.get("links") or [] if isinstance(link_, dict)]
    said = one.get("extent")
    extent: dict[str, Any] = said if isinstance(said, dict) else {}
    boxes = (extent.get("spatial") or {}).get("bbox") or []
    if boxes and isinstance(boxes[0], list):  # as the standard wants it: a list of boxes
        boxes = boxes[0]
    if len(boxes) == 6:  # with heights
        boxes = [*boxes[:2], *boxes[3:5]]
    period = (extent.get("temporal") or {}).get("interval") or []
    if period and isinstance(period[0], list):
        period = period[0]
    providers = [p for p in one.get("providers") or [] if isinstance(p, dict)]
    is_stac = one.get("type") == "Collection" or "stac_version" in one
    items = [link_ for link_ in links if link_.get("rel") == "items"]
    chosen = next((i for i in items if "geo+json" in str(i.get("type"))), items[0] if items else {})
    names = [plain(p.get("name")) for p in providers][:10]
    return {
        "name": name, "title": plain(one.get("title")) or name, "folder": "",
        "abstract": plain(one.get("description")),
        "keywords": [plain(k) for k in one.get("keywords") or []][:MOST_ITEMS],
        "bbox": box(*boxes) if len(boxes) == 4 else None, "crs": "EPSG:4326",
        "styles": [], "time": None, "is_stac": is_stac,
        "period": [str(v)[:40] if v else None for v in period[:2]] if len(period) >= 2 else None,
        "licence": str(one.get("license") or "")[:200],
        "credit": {"text": ", ".join(names), "url": ""} if names else None,
        "items": str(chosen.get("href") or ""),
        "about": next((str(x.get("href")) for x in links if x.get("rel") in
                       ("license", "describedby", "about")), ""),
    }  # fmt: skip


def tile_json(found: dict[str, Any], address: str) -> dict[str, Any]:
    if re.search(r"\.(pbf|mvt)(\?|$)", address) or found.get("vector_layers"):
        raise NotAService("These are vector tiles. GeoDaCat shows tiles that are pictures.")
    extent = found.get("bounds")
    title = plain(found.get("name")) or "Map tiles"
    return {
        "kind": "tiles", "title": title, "abstract": plain(found.get("description")),
        "provider": "", "terms": "", "version": "",
        "layers": [
            {
                "name": "tiles", "title": title, "folder": "", "keywords": [], "styles": [],
                "abstract": plain(found.get("description")), "time": None, "about": "",
                "bbox": box(*extent) if isinstance(extent, list) and len(extent) == 4 else None,
                "from_zoom": int(number(found.get("minzoom")) or 0),
                "to_zoom": int(number(found.get("maxzoom")) or 19), "template": address[:2000],
                "credit": {"text": plain(found.get("attribution")), "url": ""},
            }
        ],
    }  # fmt: skip


# ---------- ArcGIS ----------

STEPS = {
    "esriTimeUnitsSeconds": "PT{}S", "esriTimeUnitsMinutes": "PT{}M", "esriTimeUnitsHours": "PT{}H",
    "esriTimeUnitsDays": "P{}D", "esriTimeUnitsWeeks": "P{}W", "esriTimeUnitsMonths": "P{}M",
    "esriTimeUnitsYears": "P{}Y",
}  # fmt: skip


def arcgis(found: dict[str, Any]) -> dict[str, Any]:
    """A map (MapServer), pictures (ImageServer), or what `/layers` tells about each layer."""
    given = [one for one in found.get("layers") or [] if isinstance(one, dict)][:MOST_LAYERS]
    if "currentVersion" not in found:
        return {"kind": "arcgis", "layers": [
            {
                "name": str(one.get("id")), "bbox": esri_box(one.get("extent"), None),
                "abstract": plain(one.get("description")),
                "credit": {"text": plain(one.get("copyrightText")), "url": ""},
            }
            for one in given
        ]}  # fmt: skip
    if isinstance(services := found.get("services"), list):
        maps = [one for one in services if isinstance(one, dict)]
        raise NotAService(listing(maps, list(found.get("folders") or [])))
    is_images = "pixelType" in found or "bandCount" in found
    if not is_images and "mapName" not in found:
        raise NotAService("There is no map at this address of an ArcGIS server.")
    said = found.get("documentInfo")
    about: dict[str, Any] = said if isinstance(said, dict) else {}
    abilities = str(found.get("capabilities") or "")
    ref = found.get("spatialReference")
    bbox = esri_box(found.get("fullExtent") or found.get("extent"), ref)
    title = plain(about.get("Title")) or (plain(found.get("name")) if is_images else "")
    abstract = plain(found.get("serviceDescription")) or plain(found.get("description"))
    common: Record = {
        "abstract": "", "keywords": [], "bbox": bbox, "styles": [], "about": "",
        "time": esri_times(found.get("timeInfo")), "from_scale": None, "to_scale": None,
        "credit": {"text": plain(found.get("copyrightText")), "url": ""}, "folder": "",
        "queryable": is_images or "query" in abilities.lower(), "group": False, "below": [],
    }  # fmt: skip
    matrices: list[Record] = []
    if "tilesonly" in abilities.lower() and isinstance(tiles := found.get("tileInfo"), dict):
        matrices = esri_matrices(tiles, found.get("fullExtent"))
        common["queryable"] = False
    if is_images or matrices:
        layers = [{**common, "name": "all", "title": title}]
    else:
        layers = esri_layers(given, common)
    return {
        "kind": "arcgis", "version": str(found.get("currentVersion") or ""), "title": title,
        "abstract": abstract, "provider": plain(about.get("Author")), "terms": "",
        "images": is_images, "matrices": matrices, "crs": esri_code(ref) or "",
        "widest": number(found.get("maxImageWidth")),
        "highest": number(found.get("maxImageHeight")), "layers": layers,
    }  # fmt: skip


def listing(services: list[dict[str, Any]], folders: list[Any]) -> str:
    """People copy the address of the server, not that of one of its maps."""
    maps = [
        f"{one.get('name')}/{one.get('type')}" for one in services
        if one.get("type") in ("MapServer", "ImageServer")
    ]  # fmt: skip
    if not maps:
        inside = ", ".join(str(one) for one in folders[:5]) + (" …" if len(folders) > 5 else "")
        return f"This address of an ArcGIS server lists no maps. It has folders: {inside or 'none'}"
    some = ", ".join(maps[:3]) + (" …" if len(maps) > 3 else "")
    return f"This address lists {len(maps)} maps. Give the address of one of them, such as {some}"


def esri_layers(given: list[dict[str, Any]], common: Record) -> list[Record]:
    known = {one.get("id"): one for one in given}
    below: dict[Any, list[str]] = {}
    layers = []
    for one in given:
        chain: list[dict[str, Any]] = []
        above = one.get("parentLayerId")
        while above in known and len(chain) < 30:
            chain.append(known[above])
            below.setdefault(above, []).append(str(one.get("id")))
            above = known[above].get("parentLayerId")
        scales = [
            [v for part in (one, *chain) if (v := number(part.get(key)))]
            for key in ("maxScale", "minScale")
        ]
        layers.append(
            {
                **common, "name": str(one.get("id")), "title": plain(one.get("name")) or "Layer",
                "folder": "/".join(folder_name(plain(p.get("name"))) for p in reversed(chain)),
                "from_scale": max(scales[0], default=None),
                "to_scale": min(scales[1], default=None),
                "group": bool(one.get("subLayerIds")),
            }
        )  # fmt: skip
    for layer, one in zip(layers, given, strict=True):
        layer["below"] = below.get(one.get("id"), [])[:200]
    return layers


def esri_code(ref: Any) -> str | None:
    if not isinstance(ref, dict):
        return None
    for key in ("latestWkid", "wkid"):
        if isinstance(ref.get(key), int):
            for code in (code_of(f"EPSG:{ref[key]}"), f"ESRI:{ref[key]}"):
                if system(code) is not None:
                    return code
    return None


def esri_box(extent: Any, ref: Any) -> list[float] | None:
    """In degrees."""
    if not isinstance(extent, dict):
        return None
    corners_ = [number(extent.get(k)) for k in ("xmin", "ymin", "xmax", "ymax")]
    if any(v is None for v in corners_):
        return None
    own = extent.get("spatialReference") or ref
    code = esri_code(own)
    source = system(code) if code else None
    if source is None and isinstance(own, dict) and isinstance(own.get("wkt"), str):
        try:
            source = CRS.from_user_input(own["wkt"][:20_000])
        except CRSError:
            return None
    if source is None:
        return None
    if source.is_geographic:
        return box(*corners_)
    try:
        turned = Transformer.from_crs(source, "EPSG:4326", always_xy=True)
        west, south, east, north = (float(v or 0) for v in corners_)
        return box(*turned.transform_bounds(west, south, east, north, densify_pts=21))
    except ProjError:
        return None


def esri_times(info: Any) -> dict[str, Any] | None:
    """Only of maps that come in steps. Where single things happen at any time, the service
    shows all of them, and one moment would show nearly nothing."""
    if not isinstance(info, dict) or not isinstance(info.get("timeExtent"), list):
        return None
    moments = [number(v) for v in info["timeExtent"][:2]]
    step, unit = number(info.get("defaultTimeInterval")), info.get("defaultTimeIntervalUnits")
    if len(moments) != 2 or None in moments or not step or unit not in STEPS:
        return None
    try:
        start, end = (
            (datetime(1970, 1, 1) + timedelta(milliseconds=float(v or 0))).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            for v in moments
        )
    except (OverflowError, ValueError):
        return None
    return {"default": end, "values": [f"{start}/{end}/{STEPS[unit].format(round(step) or 1)}"]}


def esri_matrices(tiles: dict[str, Any], extent: Any) -> list[Record]:
    origin = tiles.get("origin")
    corner = [number(origin.get(k)) if isinstance(origin, dict) else None for k in ("x", "y")]
    wide, high = number(tiles.get("cols")), number(tiles.get("rows"))
    if None in corner or not wide or not high:
        return []
    left, top = (float(v or 0) for v in corner)
    ends = [number(extent.get(k)) if isinstance(extent, dict) else None for k in ("xmax", "ymin")]
    found = []
    for one in (tiles.get("lods") or [])[:40]:
        if not isinstance(one, dict) or not (pixel := number(one.get("resolution"))):
            continue
        columns = math.ceil((ends[0] - left) / pixel / wide) if ends[0] is not None else 2**24
        rows = math.ceil((top - ends[1]) / pixel / high) if ends[1] is not None else 2**24
        found.append(
            {
                "id": str(one.get("level")), "pixel": pixel, "left": left, "top": top,
                "width": int(wide), "height": int(high),
                "columns": max(1, columns), "rows": max(1, rows),
            }
        )  # fmt: skip
    return found
