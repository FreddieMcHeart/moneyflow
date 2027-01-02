"""The gate in front of /api (MF-47/T1, spec section 2): paths, hosts, other sites and who is asking. Mock data only."""

import asyncio
import inspect
import json
import re
import time

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from moneyflow.api.gate import GateMiddleware, Local, Refused
from moneyflow.api.web import create_app
from tests.api.test_gate_iap import HEADER, STRANGER, Google, _gate, _proof
from tests.services.test_screens import TODAY, seed

SIGN_IN = {"detail": "sign in", "code": "sign_in"}
OTHER_SITE = {"detail": "request from another site", "code": "other_site"}
WRONG_HOST = {"detail": "wrong host", "code": "wrong_host"}
PAGE = "<!doctype html><title>mock page</title>"
HOST = "127.0.0.1:8765"
WHO = "someone@example.com"


class _Gate:
    """A gate that is not local: any host is fine; `who` answers or refuses as told."""

    people = None  # no list, so no role is read

    def __init__(self, refused=None, host_ok=True):
        self.refused, self.ok, self.calls = refused, host_ok, []

    def who(self, headers):
        self.calls.append("who")
        if self.refused:
            raise self.refused
        return headers.get("x-test-who", WHO)

    def host_ok(self, host):
        self.calls.append("host_ok")
        return self.ok


def _refusing():
    return _Gate(Refused(401, "sign in", "sign_in"))


def _send(gate, path="/api/meta", method="GET", headers=None, kind="http", root_path=""):
    """One ASGI call to the middleware: what reached the app (`request.state.who` each time) and what was sent."""
    reached, sent = [], []

    async def app(scope, receive, send):
        reached.append(getattr(Request(scope).state, "who", None) if scope["type"] == "http" else None)
        if scope["type"] == "http":
            await PlainTextResponse("ran")(scope, receive, send)

    async def receive():
        return {"type": "websocket.connect"} if kind == "websocket" else {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    headers = {"host": HOST} if headers is None else headers
    scope = {"type": kind, "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
             "root_path": root_path, "query_string": b"",
             "headers": [(k.encode(), v.encode()) for k, v in (headers.items() if isinstance(headers, dict) else headers)]}
    asyncio.run(GateMiddleware(app, gate)(scope, receive, send))
    return reached, sent


def _status(sent):
    return sent[0]["status"]


def _json(sent):
    body = b"".join(m.get("body", b"") for m in sent[1:])
    return json.loads(body) if body.startswith(b"{") else body.decode()


# ---------------------------------------------------------------- the local gate


@pytest.mark.parametrize("host", [
    "127.0.0.1", "127.0.0.1:8765", "localhost", "localhost:5173", "LOCALHOST", "LocalHost:8765", "[::1]", "[::1]:8765",
])
def test_local_accepts_this_computer(host):
    assert Local().host_ok(host) is True


@pytest.mark.parametrize("host", [
    None, "", "evil.example", "evil.example:8765", "testserver", "127.0.0.1.evil.example", "localhost.evil.example",
    "evillocalhost", "localhost@evil.example", "evil.example:localhost", "[::1].evil.example", "127.0.0.2", "0.0.0.0",
    "[::2]:8765",
])
def test_local_refuses_any_other_host(host):
    assert Local().host_ok(host) is False


def test_local_says_local():
    assert Local().who({}) == "local"


@pytest.mark.parametrize("path", ["/api/meta", "/", "/assets/a.js"])
@pytest.mark.parametrize("headers", [{}, {"host": "evil.example"}], ids=["missing", "foreign"])
def test_local_mode_refuses_a_missing_or_foreign_host_on_every_path(path, headers):
    reached, sent = _send(Local(), path=path, headers=headers)
    assert (reached, _status(sent), _json(sent)) == ([], 403, WRONG_HOST)


def test_local_mode_lets_this_computer_in_as_local():
    reached, sent = _send(Local())
    assert (reached, _status(sent)) == (["local"], 200)


# ---------------------------------------------------------------- the middleware


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/meta", "/api/nope"])
def test_a_path_under_api_is_checked(path):
    reached, sent = _send(_refusing(), path=path)
    assert (reached, _status(sent), _json(sent)) == ([], 401, SIGN_IN)


@pytest.mark.parametrize("path", ["/", "/plan", "/assets/a.js", "/apix"])
def test_a_path_outside_api_passes_with_a_gate_that_is_not_local(path):
    reached, sent = _send(_refusing(), path=path, headers={"host": "app.example"})
    assert (len(reached), _status(sent)) == (1, 200)


@pytest.mark.parametrize("status, detail, code", [
    (403, "no access", "no_access"), (503, "sign-in can't be checked now", "sign_in_unchecked")])
def test_the_answer_is_the_one_the_gate_refused_with(status, detail, code):
    reached, sent = _send(_Gate(Refused(status, detail, code)))
    assert (reached, _status(sent), _json(sent)) == ([], status, {"detail": detail, "code": code})


def test_who_is_read_from_the_headers_and_reaches_the_request_state():
    reached, _ = _send(_Gate(), headers={"host": HOST, "x-test-who": "other@example.com"})
    assert reached == ["other@example.com"]


@pytest.mark.parametrize("path", ["/api/meta", "/"])
def test_a_websocket_is_refused(path):
    reached, sent = _send(_Gate(), path=path, kind="websocket")
    assert (reached, [m["type"] for m in sent]) == ([], ["websocket.close"])


def test_the_lifespan_reaches_the_app():
    reached, _ = _send(_refusing(), kind="lifespan")
    assert len(reached) == 1


# ---------------------------------------------------------------- another site


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_a_request_from_another_site_is_refused(method):
    reached, sent = _send(_Gate(), method=method, headers={"host": HOST, "origin": "http://evil.example"})
    assert (reached, _status(sent), _json(sent)) == ([], 403, OTHER_SITE)


@pytest.mark.parametrize("origin", [
    "http://evil.example:8765", "http://127.0.0.1:5173", "http://127.0.0.1", "http://localhost:8765", "null",
], ids=["other-host", "other-port", "no-port", "other-name", "null"])
def test_an_origin_that_differs_from_the_host_is_refused(origin):
    reached, sent = _send(_Gate(), method="POST", headers={"host": HOST, "origin": origin})
    assert (reached, _status(sent), _json(sent)) == ([], 403, OTHER_SITE)


@pytest.mark.parametrize("headers", [
    {"host": HOST, "origin": f"http://{HOST}"},
    {"host": "app.example", "origin": "https://app.example"},
    {"host": HOST},
], ids=["same", "same-behind-https", "no-origin"])
def test_our_own_page_and_a_script_may_write(headers):
    reached, sent = _send(_Gate(), method="POST", headers=headers)
    assert (reached, _status(sent)) == ([WHO], 200)


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_reading_with_another_origin_passes(method):
    reached, sent = _send(_Gate(), method=method, headers={"host": HOST, "origin": "http://evil.example"})
    assert (reached, _status(sent)) == ([WHO], 200)


def test_two_different_hosts_are_refused_even_by_a_gate_that_takes_any_host():
    reached, sent = _send(_Gate(), headers=[("host", HOST), ("host", "app.example")])
    assert (reached, _status(sent), _json(sent)) == ([], 403, WRONG_HOST)


@pytest.mark.parametrize("origins", [[f"http://{HOST}", "http://evil.example"], [""]],
                         ids=["ours-then-foreign", "empty"])
def test_every_origin_of_a_write_must_be_ours(origins):
    headers = [("host", HOST), *(("origin", origin) for origin in origins)]
    reached, sent = _send(_Gate(), method="POST", headers=headers)
    assert (reached, _status(sent), _json(sent)) == ([], 403, OTHER_SITE)


def test_an_api_path_under_a_root_path_is_checked():
    reached, sent = _send(_refusing(), path="/x/api/meta", root_path="/x")
    assert (reached, _status(sent), _json(sent)) == ([], 401, SIGN_IN)


# ---------------------------------------------------------------- the order of the checks


def test_a_wrong_host_is_answered_before_another_site_and_who():
    gate = _Gate(Refused(401, "sign in", "sign_in"), host_ok=False)
    reached, sent = _send(gate, method="POST", headers={"host": "evil.example", "origin": "http://other.example"})
    assert (reached, _status(sent), _json(sent), gate.calls) == ([], 403, WRONG_HOST, ["host_ok"])


def test_another_site_is_answered_before_who():
    gate = _refusing()
    reached, sent = _send(gate, method="POST", headers={"host": HOST, "origin": "http://evil.example"})
    assert (reached, _status(sent), _json(sent), gate.calls) == ([], 403, OTHER_SITE, ["host_ok"])


def test_who_is_asked_after_the_host():
    gate = _refusing()
    _, sent = _send(gate, method="POST")
    assert (_status(sent), gate.calls) == (401, ["host_ok", "who"])


# ---------------------------------------------------------------- the app


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.js").write_text("//")
    (tmp_path / "index.html").write_text(PAGE)
    monkeypatch.setenv("MONEYFLOW_WEB_DIST", str(tmp_path))


@pytest.fixture
def app_of(dist, mongo_db_url, mongo_conn):
    seed(mongo_conn)

    def build(gate, base_url="http://127.0.0.1"):
        return TestClient(create_app(mongo_db_url, today=lambda: TODAY, gate=gate), base_url=base_url)

    return build


def test_create_app_has_no_defaults():
    parameters = inspect.signature(create_app).parameters
    assert list(parameters) == ["db_url", "today", "gate"]
    assert [p.default for p in parameters.values()] == [inspect.Parameter.empty] * 3


def test_every_route_is_under_api_or_is_the_page_or_the_assets(app_of):
    routes = app_of(Local()).app.routes
    assert sorted(r.path for r in routes if not r.path.startswith("/api/")) == ["/assets", "/{path:path}"]


def test_every_api_route_and_an_unknown_path_give_the_same_401(app_of):
    client = app_of(_refusing())
    calls = [(method, re.sub(r"\{[^}]*\}", "x", route.path))
             for route in client.app.routes if route.path.startswith("/api/") for method in sorted(route.methods)]
    assert len(calls) > len(("meta", "cycle", "months", "transactions", "plan", "categories"))
    calls += [(method, path) for path in ("/api", "/api/", "/api/nope") for method in ("GET", "POST", "DELETE")]
    answers = {}
    for method, path in calls:
        response = client.request(method, path)
        answers[method, path] = (response.status_code, response.text)
    assert answers == dict.fromkeys(calls, (401, '{"detail":"sign in","code":"sign_in"}'))


@pytest.mark.parametrize("path", ["/api", "/api%2Fmeta", "/api%2fmeta", "/%61pi/meta"])
def test_an_encoded_or_bare_api_path_needs_a_proof(app_of, path):
    response = app_of(_refusing()).get(path)
    assert (response.status_code, response.json()) == (401, SIGN_IN)


@pytest.mark.parametrize("path", ["//api/meta", "/API/meta"])
def test_a_look_alike_path_never_gives_data(app_of, path):
    # a full address, because a path that starts with // would be read as a host name
    response = app_of(_refusing()).get("http://127.0.0.1" + path)
    assert response.text == PAGE or (response.status_code, response.json()) == (401, SIGN_IN)


@pytest.mark.parametrize("path", ["/", "/assets/a.js", "/api/meta"])
def test_the_local_app_refuses_a_foreign_host(app_of, path):
    response = app_of(Local(), base_url="http://evil.example").get(path)
    assert (response.status_code, response.json()) == (403, WRONG_HOST)


def test_an_app_with_a_gate_that_is_not_local_serves_the_page_to_anyone(app_of):
    response = app_of(_refusing(), base_url="http://app.example").get("/")
    assert (response.status_code, response.text) == (200, PAGE)


# ---------------------------------------------------------------- the app with the proxy's gate


def _signed(**changed):
    now = int(time.time())
    return {HEADER: _proof(iat=now - 10, exp=now + 600, **changed)}


def test_the_app_behind_the_proxy_lets_in_only_a_listed_person_with_a_proof(app_of):
    client = app_of(_gate(Google()), base_url="http://app.example")
    calls = [(method, re.sub(r"\{[^}]*\}", "x", route.path))
             for route in client.app.routes if route.path.startswith("/api/") for method in sorted(route.methods)]
    answers = {call: client.request(*call) for call in calls}
    assert {call: (r.status_code, r.text) for call, r in answers.items()} == dict.fromkeys(calls, (401, '{"detail":"sign in","code":"sign_in"}'))

    assert client.get("/api/meta", headers=_signed()).status_code == 200
    stranger = client.get("/api/meta", headers=_signed(email=STRANGER))
    assert (stranger.status_code, stranger.json()) == (403, {"detail": "no access", "code": "no_access"})


def _stored(conn):
    return {name: list(conn.db[name].find().sort("_id")) for name in sorted(conn.db.list_collection_names())}


@pytest.mark.parametrize("method, path, body, ok", [
    ("PUT", "/api/categories/Food/colour", {"colour": "#123456"}, 200),
    ("POST", "/api/categories", {"name": "Mock new"}, 201),
], ids=["put", "post"])
def test_a_write_from_another_site_changes_nothing(app_of, mongo_conn, method, path, body, ok):
    client = app_of(Local())
    before = _stored(mongo_conn)
    plain = {"content-type": "text/plain"}
    foreign = client.request(method, path, content=json.dumps(body), headers=plain | {"origin": "http://evil.example"})
    assert (foreign.status_code, foreign.json()) == (403, OTHER_SITE)
    assert _stored(mongo_conn) == before

    # the same request without the foreign page does change the store, so the comparison can see a change
    assert client.request(method, path, content=json.dumps(body), headers=plain).status_code == ok
    assert _stored(mongo_conn) != before
