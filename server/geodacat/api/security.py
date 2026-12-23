"""Decides who may ask for what (ADR 5 and 12). Every request passes here first.

There are no accounts. What counts is whether a request comes from the computer GeoDaCat runs
on, and whether a website open in somebody's browser is behind it.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from geodacat.network.addresses import is_loopback
from geodacat.network.people import End

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SAFE = frozenset({"GET", "HEAD", "OPTIONS"})
# POST only because they are long, or because a file comes with them.
QUESTIONS = frozenset({
    "/api/search", "/api/search/map", "/api/search/uids", "/api/search/overview",
    "/api/search/days", "/api/lists",
    "/api/areas", "/stac/search", "/api/maps/draw/frame", "/api/maps/draw/page", "/api/maps/fit",
    "/api/maps/draw/location", "/api/maps/qml",
    "/api/maps/check", "/api/maps/export", "/api/maps/template",
})  # fmt: skip
LARGEST_BODY = 64_000_000  # bytes; the files of an area may have 50 million
# Nobody may show the page inside another one, where clicks could be steered. And should foreign
# text ever get into the page, the browser runs no script from it. Backgrounds and their names come
# from servers on the web; frames of maps are made in the page.
POLICY = "; ".join([
    "default-src 'self'", "script-src 'self'", "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https:", "connect-src 'self' https:", "object-src 'none'",
    "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
])  # fmt: skip
HEADERS = {
    b"content-security-policy": POLICY.encode(),
    b"x-frame-options": b"DENY",
    b"x-content-type-options": b"nosniff",
}
SOMEBODY_ELSE = "This GeoDaCat belongs to somebody else who uses this computer."
HOST_ONLY = "Changes are only possible on the computer GeoDaCat runs on."


@dataclass(frozen=True)
class Caller:
    is_host: bool
    may_change: bool


@dataclass
class Rules:
    """Read at every request, so a change in the settings counts at once."""

    names: Callable[[], frozenset[str]] = frozenset  # of this computer, for the network
    changes_from_host_only: Callable[[], bool] = lambda: False
    # Who connects from the address it connects to is this computer itself.
    is_host: Callable[[str, str], bool] = field(
        default=lambda client, server: is_loopback(client) or client == server
    )
    # Address and port of both ends. On Linux others may work on this computer at the same time.
    is_own_user: Callable[[End, End], bool] = field(default=lambda client, server: True)


def host_name(value: str) -> str:
    """`[::1]:8737` and `LocalHost:8737` become `::1` and `localhost`."""
    try:
        return (urlsplit(f"//{value}").hostname or "").lower()
    except ValueError:
        return ""


def is_from(origin: str, host: str) -> bool:
    try:
        return urlsplit(origin).netloc.lower() == host.lower()
    except ValueError:
        return False


def refusal(headers: dict[str, str], path: str, allowed_hosts: frozenset[str]) -> str | None:
    """Why this request must be refused, or None when it is fine."""
    host = headers.get("host", "")
    # A hostile site can point its own name at our address, but it cannot change this header.
    if host_name(host) not in allowed_hosts:
        return "This address is not one GeoDaCat answers to."
    origin = headers.get("origin")
    if origin is not None and not is_from(origin, host):
        return "Requests from other websites are not accepted."
    if path.startswith(("/api/", "/stac")) and headers.get("sec-fetch-site") == "cross-site":
        return "Requests from other websites are not accepted."
    return None


class Guard:
    def __init__(self, app: ASGIApp, rules: Rules) -> None:
        self.app, self.rules = app, rules

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def protected(message: Message) -> None:
            if message["type"] == "http.response.start":
                own = list(message.get("headers", ()))
                there = {name.lower() for name, _ in own}
                more = [(name, value) for name, value in HEADERS.items() if name not in there]
                message = {**message, "headers": [*own, *more]}
            await send(message)

        if reason := self.check(scope):
            await JSONResponse({"detail": reason}, status_code=403)(scope, receive, protected)
            return
        said = dict(scope["headers"]).get(b"content-length", b"0")
        if not said.isdigit() or int(said) > LARGEST_BODY:
            answer = JSONResponse({"detail": "This is too large."}, status_code=413)
            await answer(scope, receive, protected)
            return
        size = 0

        async def limited() -> Message:
            """Also for those who do not say how much they send."""
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            return message if size <= LARGEST_BODY else {"type": "http.disconnect"}

        await self.app(scope, limited, protected)

    def check(self, scope: Scope) -> str | None:
        ends = scope.get("client") or ("", 0), scope.get("server") or ("", 0)
        client, server = (end[0] for end in ends)
        hosts = LOOPBACK_HOSTS | {server}
        if not is_loopback(server):
            hosts |= self.rules.names()
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        if reason := refusal(headers, scope["path"], hosts):
            return reason
        is_host = self.rules.is_host(client, server)
        if is_host and not self.rules.is_own_user(*ends):
            if is_loopback(server):
                return SOMEBODY_ELSE
            is_host = False  # like anybody else in the network
        caller = Caller(is_host, is_host or not self.rules.changes_from_host_only())
        scope.setdefault("state", {})["caller"] = caller
        changes = scope["method"] not in SAFE and scope["path"] not in QUESTIONS
        return HOST_ONLY if changes and not caller.may_change else None


def caller(request: Request) -> Caller:
    found: Caller = request.state.caller
    return found


AnyCaller = Annotated[Caller, Depends(caller)]


def host_only(who: AnyCaller) -> None:
    if not who.is_host:
        raise HTTPException(403, "This is only possible on the computer GeoDaCat runs on.")


def who_may_change(who: AnyCaller) -> None:
    """For requests that change nothing, but are only useful for a change."""
    if not who.may_change:
        raise HTTPException(403, HOST_ONLY)
