"""The gate in front of /api: who is asking, and from where."""

import json
import logging
import re
import time
import urllib.request
from collections.abc import Callable, Mapping
from typing import NoReturn, Protocol

import jwt
from starlette._utils import get_route_path
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from moneyflow.api import codes

_THIS_COMPUTER = re.compile(r"(127\.0\.0\.1|localhost|\[::1\])(:[0-9]+)?", re.IGNORECASE | re.ASCII)
_KEYS_URL = "https://www.gstatic.com/iap/verify/public_key-jwk"
_DAY = 86_400
# set in the scope of a refused request, for its log line
REFUSED = "moneyflow.refused"
_log = logging.getLogger("moneyflow.api.gate")


class Refused(Exception):
    def __init__(self, status: int, detail: str, code: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.code = code


class Gate(Protocol):
    people: tuple[str, ...] | None

    def who(self, headers: Headers) -> str: ...

    def host_ok(self, host: str | None) -> bool: ...


class Local:
    people: tuple[str, ...] | None = None

    def who(self, headers: Headers) -> str:
        return "local"

    def host_ok(self, host: str | None) -> bool:
        return host is not None and _THIS_COMPUTER.fullmatch(host) is not None


def google_keys() -> dict[str, object]:
    with urllib.request.urlopen(_KEYS_URL, timeout=5) as answer:
        body = answer.read()
    try:
        keys = jwt.PyJWKSet.from_dict(json.loads(body)).keys
        found = {key.key_id: key.key for key in keys if key.key_type == "EC" and key.key_id}
    except Exception:
        found = {}
    if not found:
        raise ValueError("not a key set")
    return found


class Keys:
    def __init__(self, load: Callable[[], dict[str, object]], now: Callable[[], float]) -> None:
        self.load = load
        self.now = now
        self.keys: dict[str, object] = {}
        self.loaded = self.tried = float("-inf")

    def get(self, kid: str) -> object:
        # no lock: who() runs on the event loop, so only one request at a time is here
        now = self.now()
        if (kid not in self.keys or now - self.loaded > _DAY) and now - self.tried >= 60:
            self.tried = now
            try:
                self.keys, self.loaded = self.load(), now
            except Exception:
                _log.warning("Google's keys could not be loaded")
        if not self.keys:
            raise Refused(503, "sign-in can't be checked now", "sign_in_unchecked")
        return self.keys[kid]


def _sign_in(reason: str) -> NoReturn:
    _log.warning("sign-in refused: %s", reason)
    raise Refused(401, "sign in", "sign_in")


class Iap:
    def __init__(self, audience: str, people: tuple[str, ...], keys: Keys) -> None:
        self.audience = audience
        self.people = people
        self.keys = keys

    def who(self, headers: Headers) -> str:
        email = self._proven_email(headers)
        if email not in self.people:
            raise Refused(403, "no access", "no_access")
        return email

    def host_ok(self, host: str | None) -> bool:
        # the proxy owns the host
        return True

    def _proven_email(self, headers: Headers) -> str:
        proofs = headers.getlist("x-goog-iap-jwt-assertion")
        if len(proofs) != 1:
            _sign_in("not exactly one proof header")
        try:
            claims = jwt.decode(
                proofs[0],
                self.keys.get(jwt.get_unverified_header(proofs[0])["kid"]),
                algorithms=["ES256"],
                audience=self.audience,
                issuer="https://cloud.google.com/iap",
                leeway=30,
                options={"require": ["exp", "iat", "aud", "iss", "email"]},
            )
        except Refused:
            raise
        except Exception as error:
            # the class name only: the text of an error may hold the proof or the email
            _sign_in(f"the proof did not pass the check ({type(error).__name__})")
        email = claims["email"]
        if not isinstance(email, str) or not email or claims.get("email_verified") is False:
            _sign_in("no verified email in the proof")
        return email.lower()


def gate_from_env(environ: Mapping[str, str]) -> Gate:
    """The gate the settings ask for. A ValueError holds the line to print; there is no default mode."""
    mode = environ.get("MONEYFLOW_AUTH")
    if mode == "local":
        return Local()
    if mode != "iap":
        raise ValueError("set MONEYFLOW_AUTH to local or iap")
    audience = environ.get("MONEYFLOW_IAP_AUDIENCE", "").strip()
    if not audience:
        raise ValueError("MONEYFLOW_IAP_AUDIENCE is not set")
    listed = environ.get("MONEYFLOW_PEOPLE", "").split(",")
    people = tuple(dict.fromkeys(email.strip().lower() for email in listed if email.strip()))
    if not people:
        raise ValueError("MONEYFLOW_PEOPLE has no email in it")
    return Iap(audience, people, Keys(google_keys, time.monotonic))


def _refuse_other_sites(origins: list[str], host: str) -> None:
    for origin in origins:
        # "null" has no host, so it never equals Host
        there = origin.partition("://")[2]
        if not there or there.lower() != host.lower():
            raise Refused(403, "request from another site", "other_site")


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
                scope[REFUSED] = True
                answer = JSONResponse(codes.body(refused.code, refused.detail), refused.status)
                await answer(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _check(self, scope: Scope) -> None:
        headers = Headers(scope=scope)
        hosts = set(headers.getlist("host"))
        host = hosts.pop() if len(hosts) == 1 else None
        # two different Host headers are refused even by a gate that takes any host
        if hosts or not self.gate.host_ok(host):
            raise Refused(403, "wrong host", "wrong_host")
        path = get_route_path(scope)
        if path != "/api" and not path.startswith("/api/"):
            return
        if scope["method"] not in ("GET", "HEAD"):
            _refuse_other_sites(headers.getlist("origin"), host or "")
        Request(scope).state.who = self.gate.who(headers)
