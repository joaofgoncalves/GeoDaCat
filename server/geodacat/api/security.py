"""Keeps websites open in the user's browser from driving the local server (ADR 5)."""

from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def host_name(value: str) -> str:
    """`[::1]:8737` and `LocalHost:8737` become `::1` and `localhost`."""
    try:
        return (urlsplit(f"//{value}").hostname or "").lower()
    except ValueError:
        return ""


def refusal(headers: dict[str, str], path: str, allowed_hosts: frozenset[str]) -> str | None:
    """Why this request must be refused, or None when it is fine."""
    host = headers.get("host", "")
    # A hostile site can point its own name at 127.0.0.1, but it cannot change this header.
    if host_name(host) not in allowed_hosts:
        return "This address is not one GeoDaCat answers to."
    origin = headers.get("origin")
    if origin is not None and urlsplit(origin).netloc.lower() != host.lower():
        return "Requests from other websites are not accepted."
    if path.startswith("/api/") and headers.get("sec-fetch-site") == "cross-site":
        return "Requests from other websites are not accepted."
    return None


class LocalRequestsOnly:
    def __init__(self, app: ASGIApp, allowed_hosts: Iterable[str] = LOOPBACK_HOSTS) -> None:
        self.app = app
        self.allowed_hosts = frozenset(h.lower() for h in allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] == "http":
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            reason = refusal(headers, scope["path"], self.allowed_hosts)
            if reason:
                await JSONResponse({"detail": reason}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
