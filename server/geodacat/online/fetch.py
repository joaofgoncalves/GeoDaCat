"""Asks web services that the user has added. The only door to them (ADR 19)."""

import base64
import http.client
import re
import socket
import ssl
import time
import urllib.request
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass, replace
from threading import BoundedSemaphore, Lock
from urllib.parse import quote, urljoin, urlsplit

from geodacat.composer.basemaps.fetch import AGENT
from geodacat.network.addresses import is_near, leads_nearby
from geodacat.online.address import Access, with_keys, without_secrets

DOCUMENT = 60_000_000  # bytes; the lists of large services have 20 million
PICTURE = 30_000_000
PATIENCE = 12.0  # seconds to reach a server
# Seconds without a sign of life afterwards. Maps of a whole country are drawn anew when somebody
# asks for them. The land use map of Portugal takes 25 seconds, and nothing comes before.
PATIENCE_WITH_MAPS = 45.0
LONGEST = 60.0  # seconds for one answer
# For what a service says about itself. Some put that together anew each time.
PATIENCE_WITH_LISTS = 60.0
LONGEST_LIST = 120.0
STUMBLE = 15.0  # seconds; a gateway that gives up sooner may do better at once
AT_ONCE = 4  # requests to one host
IDLE = 6  # connections that are kept for the next request
KEPT = 96_000_000  # bytes of answers in memory
FRESH = 600  # seconds, where the service does not say how long its answer holds
LONGEST_FRESH = 86_400
REDIRECTS = 5
LONGEST_PAUSE = 6.0  # seconds to wait for a service that is asked too often


class Unanswered(Exception):
    """No useful answer. The message is for the user."""

    def __init__(
        self, message: str, status: int = 0, passing: bool = False, pause: float = 0
    ) -> None:
        super().__init__(message)
        self.status = status
        self.pause = pause  # seconds after which the service wants to be asked again
        self.passing = passing  # may work in a moment

    @property
    def is_away(self) -> bool:
        """Nobody has answered at all: no internet, or the service is switched off."""
        return self.passing and self.status == 0


@dataclass(frozen=True)
class Answer:
    data: bytes
    type: str  # the media type, in small letters and without its parameters
    url: str
    age: int  # seconds for which it holds


REASONS = {
    400: "The service does not understand this request.",
    403: "The service does not allow this.",
    404: "There is nothing at this address.",
    407: "The proxy of your network asks for a password.",
    410: "This service no longer exists.",
    429: "The service is asked too often. Try again in a while.",
}


def reason(status: int) -> str:
    if status == 401:
        return "The service asks for a user name and password."
    if status >= 500:
        return f"The service has a fault of its own (error {status})."
    return REASONS.get(status, f"The service answered with error {status}.")


class Client:
    """Keeps connections open, waits its turn, and remembers answers for a while."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.turns: dict[str, BoundedSemaphore] = {}
        self.idle: list[tuple[tuple[str, str, int], http.client.HTTPConnection]] = []
        self.known: OrderedDict[tuple[str, str], tuple[float, Answer]] = OrderedDict()
        self.size = 0
        self.context: ssl.SSLContext | None = None

    # ---------- answers ----------

    def get(
        self,
        url: str,
        access: Access | None = None,
        *,
        limit: int = DOCUMENT,
        fresh: bool = False,
        patient: bool = False,
        wanted: Callable[[], bool] = lambda: True,
    ) -> Answer:
        """`fresh` asks again even when the last answer still holds. `patient` waits long, for
        the description of a service that somebody has chosen. `access` says which service the
        user has added; without it, this is the address itself."""
        access = Access() if access is None else access  # one without secrets says something too
        access = access if access.home else replace(access, home=url)
        key = (url, f"{access.user}\n{access.password}\n{sorted(access.keys.items())}")
        if not fresh and (known := self.remembered(key)):
            return known
        host = urlsplit(url).netloc
        with self.lock:
            turn = self.turns.setdefault(host, BoundedSemaphore(AT_ONCE))
        with turn:
            if not fresh and (known := self.remembered(key)):
                return known  # asked twice at the same moment
            if not wanted():
                raise Unanswered("No longer needed.", passing=True)
            begun = time.monotonic()
            try:
                try:
                    found = self.follow(url, access, limit, patient)
                except Unanswered as error:
                    stumbled = patient and error.status in (502, 503, 504)
                    pause = error.pause or (2.0 if stumbled else 0.0)
                    took = time.monotonic() - begun
                    if not 0 < pause <= LONGEST_PAUSE or (stumbled and took > STUMBLE):
                        raise
                    time.sleep(pause)  # as it has asked for
                    found = self.follow(url, access, limit, patient)
            except Unanswered as error:
                error.args = (without_secrets(str(error), access),)
                raise
        if found.age > 0:
            self.remember(key, found)
        return found

    def remembered(self, key: tuple[str, str]) -> Answer | None:
        with self.lock:
            found = self.known.get(key)
            if found is None or found[0] < time.monotonic():
                return None
            self.known.move_to_end(key)
            return found[1]

    def remember(self, key: tuple[str, str], answer: Answer) -> None:
        if len(answer.data) > KEPT / 4:
            return
        with self.lock:
            if old := self.known.pop(key, None):
                self.size -= len(old[1].data)
            self.known[key] = time.monotonic() + answer.age, answer
            self.size += len(answer.data)
            while self.size > KEPT:
                _, (_, gone) = self.known.popitem(last=False)
                self.size -= len(gone.data)

    def forget(self, begins: str) -> None:
        """After a service was changed or is scanned again."""
        with self.lock:
            for key in [key for key in self.known if key[0].startswith(begins)]:
                self.size -= len(self.known.pop(key)[1].data)

    # ---------- one request ----------

    def follow(self, url: str, access: Access, limit: int, patient: bool = False) -> Answer:
        url = with_keys(url, access.at(url))
        until = time.monotonic() + (LONGEST_LIST if patient else LONGEST)
        patience = PATIENCE_WITH_LISTS if patient else PATIENCE_WITH_MAPS
        for _ in range(REDIRECTS + 1):
            at = urlsplit(url)
            if at.scheme not in ("http", "https") or not at.hostname:
                raise Unanswered("The service leads to an address that is not on the web.")
            status, headers, data = self.ask(url, access.at(url), limit, until, patience)
            if status in (301, 302, 303, 307, 308) and (place := headers.get("Location")):
                url = urljoin(url, place)
                continue
            if status == 204:
                data = b""
            elif status != 200:
                raise Unanswered(
                    reason(status), status, status in (408, 429, 502, 503, 504),
                    pause_of(headers) if status in (429, 503) else 0,
                )  # fmt: skip
            kind = (headers.get("Content-Type") or "").partition(";")[0].strip().lower()
            return Answer(data, kind, url, age_of(headers))
        raise Unanswered("The service sends every request on to another address.")

    def ask(
        self, url: str, access: Access, limit: int, until: float, patience: float
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        at, home = urlsplit(url), urlsplit(access.home).hostname or ""
        assert at.hostname
        path = quote(at.path or "/", safe="/%:@!$&'()*+,;=~-._")
        path += f"?{quote(at.query, safe='/%:@!$&()*+,;=~?-._')}" if at.query else ""
        headers = {"User-Agent": AGENT, "Accept": "*/*", "Accept-Encoding": "gzip"}
        if access.user or access.password:
            pair = f"{access.user}:{access.password}".encode()
            headers["Authorization"] = f"Basic {base64.b64encode(pair).decode('ascii')}"
        place = (at.scheme, at.hostname, at.port or (443 if at.scheme == "https" else 80))
        for connection, is_used in self.connections(place):
            try:
                if not is_used:
                    connection.connect()
                    connection.is_near = ends_near(connection, at.hostname)  # type: ignore[attr-defined]
                # Before anything is sent. A service on the internet has no business with this
                # computer, nor with those around it.
                if getattr(connection, "is_near", False) and not leads_nearby(home):
                    raise Unanswered("The service leads to a computer on your own network.")
                through = getattr(connection, "through_proxy", False)
                full = f"http://{at.netloc}{path}" if through else path
                connection.request("GET", full, headers=headers)
                connection.sock.settimeout(patience)  # to connect takes as long as ever
                response = connection.getresponse()
                data = body(response, limit, until)
            except (http.client.HTTPException, OSError, Unanswered, zlib.error) as error:
                connection.close()
                gone = isinstance(error, (ConnectionError, http.client.BadStatusLine))
                if is_used and gone:
                    continue  # closed in the meantime by the other side; a new one decides
                raise plainly(error, at.hostname) from error
            except BaseException:
                connection.close()
                raise
            self.give_back(place, connection, response)
            return response.status, response.headers, data
        raise Unanswered(f"{at.hostname} does not answer.", passing=True)

    def connections(
        self, place: tuple[str, str, int]
    ) -> Iterator[tuple[http.client.HTTPConnection, bool]]:
        """One that is still open, if there is one, then a new one."""
        with self.lock:
            i = next((i for i, (at, _) in enumerate(self.idle) if at == place), None)
            old = self.idle.pop(i)[1] if i is not None else None
        if old is not None:
            yield old, True
        yield self.connect(place), False

    def connect(self, place: tuple[str, str, int]) -> http.client.HTTPConnection:
        scheme, host, port = place
        proxy = proxy_for(scheme, host)
        if scheme == "http":
            made = http.client.HTTPConnection(*(proxy or (host, port)), timeout=PATIENCE)
            made.through_proxy = proxy is not None  # type: ignore[attr-defined]
            return made
        with self.lock:
            # With the certificates that Windows trusts, those of the user's company too.
            self.context = self.context or ssl.create_default_context()
        secure = http.client.HTTPSConnection(
            *(proxy or (host, port)), timeout=PATIENCE, context=self.context
        )
        if proxy:
            secure.set_tunnel(host, port)
        return secure

    def give_back(
        self,
        place: tuple[str, str, int],
        connection: http.client.HTTPConnection,
        response: http.client.HTTPResponse,
    ) -> None:
        if response.will_close or not response.isclosed():
            connection.close()
            return
        with self.lock:
            self.idle.append((place, connection))
            old = self.idle.pop(0)[1] if len(self.idle) > IDLE else None
        if old:
            old.close()

    def close(self) -> None:
        with self.lock:
            idle, self.idle = self.idle, []
        for _, connection in idle:
            with suppress(OSError):
                connection.close()


def ends_near(connection: http.client.HTTPConnection, host: str) -> bool:
    """By the address that has really answered, because a name may lead to another one each time.
    Behind a proxy only the proxy knows it."""
    is_direct = connection.host == host
    return is_near(str(connection.sock.getpeername()[0]) if is_direct else host)


def body(response: http.client.HTTPResponse, limit: int, until: float) -> bytes:
    """Never more than the limit, also when it was packed, and never longer than `until`."""
    unpack = None
    if (response.getheader("Content-Encoding") or "").lower() == "gzip":
        unpack = zlib.decompressobj(16 + zlib.MAX_WBITS)
    pieces, size = [], 0
    while piece := response.read1(262_144):
        piece = unpack.decompress(piece, limit + 1 - size) if unpack else piece
        pieces.append(piece)
        size += len(piece)
        if size > limit or (unpack and unpack.unconsumed_tail):
            raise Unanswered(f"The answer has more than {limit // 1_000_000} MB.")
        if time.monotonic() > until:
            raise Unanswered("The service takes too long.", passing=True)
    return b"".join(pieces)


def pause_of(headers: http.client.HTTPMessage) -> float:
    said = (headers.get("Retry-After") or "").strip()
    return float(max(1, int(said))) if said.isdigit() and len(said) < 6 else 2.0


def age_of(headers: http.client.HTTPMessage) -> int:
    said = (headers.get("Cache-Control") or "").lower()
    if "no-store" in said:
        return 0
    if found := re.search(r"max-age=(\d{1,9})", said):
        # Many services say 0 without meaning it. A minute spares them a second request for
        # the same picture while somebody drags a map to and fro.
        return min(LONGEST_FRESH, max(60, int(found[1])))
    return 60 if "no-cache" in said else FRESH


def proxy_for(scheme: str, host: str) -> tuple[str, int] | None:
    """The one that is set in Windows, or in the environment."""
    if host in ("localhost", "127.0.0.1", "::1"):
        return None
    with suppress(OSError):
        if urllib.request.proxy_bypass(host):
            return None
    found = urllib.request.getproxies().get(scheme)
    at = urlsplit(found if "://" in found else f"http://{found}") if found else None
    return (at.hostname, at.port or 8080) if at and at.hostname else None


def plainly(error: Exception, host: str) -> Unanswered:
    if isinstance(error, Unanswered):
        return error
    if isinstance(error, ssl.SSLCertVerificationError):
        return Unanswered(f"The certificate of {host} is not valid: {error.verify_message}.")
    if isinstance(error, socket.gaierror):
        return Unanswered(
            f"There is no computer with the name {host}, or no internet.", passing=True
        )
    if isinstance(error, TimeoutError):
        return Unanswered(f"{host} does not answer in time.", passing=True)
    if isinstance(error, ConnectionRefusedError):
        return Unanswered(f"No web server answers at {host}.", passing=True)
    if isinstance(error, ssl.SSLError):
        return Unanswered(f"No safe connection to {host} is possible.", passing=True)
    return Unanswered(f"The connection to {host} broke off.", passing=True)
