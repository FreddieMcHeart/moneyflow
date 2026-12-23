"""The gate in front of /api: who is asking, and from where."""

import re
from typing import Protocol

from starlette._utils import get_route_path
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_THIS_COMPUTER = re.compile(r"(127\.0\.0\.1|localhost|\[::1\])(:[0-9]+)?", re.IGNORECASE | re.ASCII)


class Refused(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class Gate(Protocol):
    def who(self, headers: Headers) -> str: ...

    def host_ok(self, host: str | None) -> bool: ...


class Local:
    def who(self, headers: Headers) -> str:
        return "local"

    def host_ok(self, host: str | None) -> bool:
        return host is not None and _THIS_COMPUTER.fullmatch(host) is not None


class GateMiddleware:
    def __init__(self, app: ASGIApp, gate: Gate) -> None:
        self.app = app
        self.gate = gate

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close"})
            return
        if scope["type"] == "http":
            try:
                self._check(scope)
            except Refused as refused:
                await JSONResponse({"detail": refused.detail}, refused.status)(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _check(self, scope: Scope) -> None:
        headers = Headers(scope=scope)
        hosts = set(headers.getlist("host"))
        host = hosts.pop() if len(hosts) == 1 else None
        # two different Host headers are refused even by a gate that takes any host
        if hosts or not self.gate.host_ok(host):
            raise Refused(403, "wrong host")
        path = get_route_path(scope)
        if path != "/api" and not path.startswith("/api/"):
            return
        if scope["method"] not in ("GET", "HEAD"):
            for origin in headers.getlist("origin"):
                # "null" has no host, so it never equals Host
                there = origin.partition("://")[2]
                if not there or there.lower() != (host or "").lower():
                    raise Refused(403, "request from another site")
        Request(scope).state.who = self.gate.who(headers)
