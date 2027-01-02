"""One log line for each request. It has no address and no value of the request."""

import time
from http import HTTPMethod

from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from moneyflow import log
from moneyflow.api import codes
from moneyflow.api.gate import REFUSED


def _route(scope: Scope) -> str:
    if REFUSED in scope:
        return "gate"
    if isinstance(scope.get("endpoint"), StaticFiles):
        return "/assets"
    route = scope.get("route")
    return route.path if route else "none"


def _request_line(scope: Scope, status: int | None, started: float) -> None:
    """`status` is None when the client went away before an answer began."""
    method = scope["method"]
    log.line(
        "ERROR" if status and status >= 500 else "INFO",
        method=method if method in HTTPMethod.__members__ else "other",
        route=_route(scope),
        status=status,
        ms=round((time.monotonic() - started) * 1000, 1),
    )


class RequestLog:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.monotonic()
        status = None

        async def watched(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, watched)
        except ClientDisconnect:
            pass  # nobody is left to answer, and it is not our error
        except Exception as error:
            # not raised again: the server would print the message of the error
            log.line("ERROR", **log.error_fields(error))
            if status is None:
                await JSONResponse(codes.body("internal", "internal error"), 500)(scope, receive, watched)
        finally:
            _request_line(scope, status, started)
