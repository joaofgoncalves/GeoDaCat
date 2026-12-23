"""A web service as a source: `wms:https://example.org/ows`, without its passwords and keys.

Its layers take the place of files. Their path is the name of the layer (ADR 19).
"""

import re
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Self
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
QUESTION = re.compile(r"(?<=[?&])([\w.-]+)=([^&#\s]*)(?:&|(?=[#\s]|$))")  # one part of it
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
    """What nobody else may see. Kept by Windows.

    It goes to no other server than the one it was given for, whatever a service names: its
    pictures, its next page, or where it sends a request on to."""

    user: str = ""
    password: str = ""
    keys: dict[str, str] = field(default_factory=dict)
    # The address that the user gave. Without one, the secrets go nowhere.
    home: str = field(default="", compare=False)
    # Servers for which the service itself has written out the keys. It knows them already.
    also: tuple[str, ...] = field(default=(), compare=False)

    def __bool__(self) -> bool:
        return bool(self.user or self.password or self.keys)

    @property
    def secrets(self) -> dict[str, Any]:
        """What Windows keeps."""
        return {"user": self.user, "password": self.password, "keys": self.keys}

    def at(self, url: str) -> Self:
        """The part of it that a server may see."""
        if self.home and is_same_server(url, self.home):
            return self
        keys = self.keys if any(is_same_server(url, one) for one in self.also) else {}
        return replace(self, user="", password="", keys=keys)


def server_of(url: str) -> tuple[str, str, int]:
    """Scheme, name and port, which are what makes a server on the web."""
    at = urlsplit(url)
    scheme = at.scheme.lower()
    return scheme, at.hostname or "", at.port or (443 if scheme == "https" else 80)


def is_same_server(url: str, home: str) -> bool:
    """Also when it has changed from http to https, but never the other way round."""
    try:
        there, here = server_of(url), server_of(home)
    except ValueError:
        return False
    return there == here or (
        there[1] == here[1] and (*there[::2], *here[::2]) == ("https", 443, "http", 80)
    )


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
    return clean, Access(unquote(user), unquote(password), keys, home=clean)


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
    return blanked(text, [access.password, *access.keys.values()], 3)


def blanked(text: str, secrets: Iterable[str], shortest: int) -> str:
    for secret in sorted(set(secrets), key=len, reverse=True):
        if len(secret) >= shortest:
            text = text.replace(secret, "…").replace(quote(secret, safe=""), "…")
    return text


def forgetting(service: dict[str, Any], access: Access) -> dict[str, Any]:
    """What a service says about itself, without the keys that it has written into its links.
    Everybody may read that. `keyed` names the servers which need the keys, so that `with_keys`
    can add them again."""
    if not access.keys:
        return service
    values, names = set(access.keys.values()), {name.lower() for name in access.keys}
    keyed: set[str] = set()

    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: clean(one) for key, one in value.items()}
        if isinstance(value, list):
            return [clean(one) for one in value]
        return without_keys(value) if isinstance(value, str) else value

    def without_keys(text: str) -> str:
        is_key = False

        def one(part: re.Match[str]) -> str:
            nonlocal is_key
            if unquote(part[2]) not in values or not (
                part[1].lower() in names or KEYS.fullmatch(part[1])
            ):
                return part[0]
            is_key = True
            return ""

        clear = QUESTION.sub(one, text)
        if is_key:
            clear = re.sub(r"[?&]+(?=[#\s]|$)", "", clear)
            if re.match(r"https?://", clear, re.IGNORECASE):
                with suppress(ValueError):
                    scheme, host, port = server_of(clear)
                    keyed.add(f"{scheme}://{f'[{host}]' if ':' in host else host}:{port}")
        # A short key may be an ordinary word, and part of a name.
        return blanked(clear, values, 8) if "://" in clear else clear

    return {**clean(service), "keyed": sorted(keyed)}
