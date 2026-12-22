"""A web service as a source: `wms:https://example.org/ows`, without its passwords and keys.

Its layers take the place of files. Their path is the name of the layer (ADR 19).
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

from geodacat.errors import Refused

KINDS = {
    "wms": "WMS",
    "wmts": "WMTS",
    "wfs": "WFS",
    "features": "OGC API Features",
    "stac": "STAC",
    "tiles": "Map tiles",
    "arcgis": "ArcGIS",  # MapServer or ImageServer
}
FORMATS = {name: kind for kind, name in KINDS.items()}
PICTURES = ("wms", "wmts", "tiles", "arcgis")  # the others hand over shapes
SERVICE = re.compile(rf"({'|'.join(KINDS)}):(https?://.+)", re.IGNORECASE | re.DOTALL)
# Parts of an address that open a door. They go to the Windows Credential Manager.
KEYS = re.compile(
    r"(api[-_]?|access[-_]?|auth[-_]?|map[-_]?|user[-_]?|subscription[-_]?)?"
    r"(key|token|secret|password|pwd|sig|signature)|authkey|apikey|sid|tk",
    re.IGNORECASE,
)
# What a request adds by itself. An address copied from another program often still has it.
REQUEST = (
    "service", "request", "version", "acceptversions", "layers", "layer", "styles", "style",
    "format", "transparent", "crs", "srs", "bbox", "width", "height", "tilematrix",
    "tilematrixset", "tilerow", "tilecol", "typename", "typenames", "outputformat", "srsname",
    "count", "maxfeatures", "startindex", "exceptions", "bgcolor", "dpi", "map_resolution",
    "format_options",
)  # fmt: skip


def is_service(path: str | Path) -> bool:
    return SERVICE.match(str(path)) is not None


def kind_of(path: str | Path) -> str:
    """The kind of a service, or nothing for any other source."""
    found = SERVICE.match(str(path))
    return found[1].lower() if found else ""


@dataclass(frozen=True)
class Access:
    """What nobody else may see. Kept by Windows."""

    user: str = ""
    password: str = ""
    keys: dict[str, str] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.user or self.password or self.keys)


@dataclass(frozen=True)
class Address:
    kind: str
    url: str

    @classmethod
    def parse(cls, path: str) -> Self:
        """Of a source, or of one of its layers."""
        found = SERVICE.match(path)
        if found is None:
            raise ValueError("This is no web service.")
        return cls(found[1].lower(), found[2].partition("#")[0])

    def __str__(self) -> str:
        return f"{self.kind}:{self.url}"

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


def joined(root: str, layer: str) -> str:
    return f"{root}#{layer}"


def layer_in(path: str) -> str:
    return path.partition("#")[2]


def cleaned(text: str) -> tuple[str, Access]:
    """An address as people paste it, without what belongs to one request, and its secrets."""
    text = text.strip().strip('"<>')
    if not re.match(r"[a-z][a-z0-9+.-]*://", text, re.IGNORECASE):
        text = f"https://{text}"
    try:
        found = urlsplit(text)
        host, port = found.hostname, found.port
        user, password = found.username or "", found.password or ""
    except ValueError as error:
        raise Refused("This is no address of a web service.") from error
    if found.scheme.lower() not in ("http", "https"):
        raise Refused("The address of a web service begins with https:// or http://.")
    if not host or not re.fullmatch(r"[\w.-]+|[0-9a-f:]+", host, re.IGNORECASE):
        raise Refused("This is no address of a web service.")
    keys, rest = {}, []
    for name, value in parse_qsl(found.query, keep_blank_values=True):
        if KEYS.fullmatch(name):
            keys[name] = value
        elif name.lower() not in REQUEST:
            rest.append((name, value))
    place = f"[{host}]" if ":" in host else host if host.isascii() else host.encode("idna").decode()
    place = f"{place}:{port}" if port else place
    # Braces stay as they are, because they mark where the numbers of a tile go.
    path = quote(found.path, safe="/%:@!$&'()*+,;=~{}-._")
    query = urlencode(rest, safe="/:,{}$")
    clean = urlunsplit((found.scheme.lower(), place, path, query, ""))
    return clean, Access(unquote(user), unquote(password), keys)


def with_query(url: str, items: Iterable[tuple[str, str]]) -> str:
    """Adds questions to an address that may have some already."""
    found = urlsplit(url)
    more = urlencode(list(items), safe="/:,")
    query = "&".join(part for part in (found.query.strip("&"), more) if part)
    return urlunsplit((found.scheme, found.netloc, found.path, query, ""))


def with_keys(url: str, access: Access) -> str:
    return with_query(url, access.keys.items()) if access.keys else url


def without_secrets(text: str, access: Access) -> str:
    """For messages, because servers like to repeat what they were asked."""
    for secret in sorted({access.password, *access.keys.values()}, key=len, reverse=True):
        if len(secret) > 2:
            text = text.replace(secret, "…").replace(quote(secret, safe=""), "…")
    return text
