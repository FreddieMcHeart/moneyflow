"""One line for a request, with no address and no value in it (MF-53/T4, spec section 5). Made-up data only."""

import asyncio
import json
import logging
from contextlib import nullcontext

import pymongo.errors
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from moneyflow.api import web
from moneyflow.api.gate import Local
from moneyflow.api.log import RequestLog
from tests.services.test_screens import TODAY, seed

WORD = "zebraquill"
DB = "mongodb://127.0.0.1:1/unused_test"
REFERRER = {"referer": f"http://127.0.0.1/?q={WORD}"}


@pytest.fixture
def lines(capsys, caplog):
    """The JSON lines written so far; the made-up word is in no output and no log record."""
    caplog.set_level(logging.INFO)

    def read():
        written = capsys.readouterr()
        # httpx is the test's own client: it logs the address it asks for
        records = [logging.Formatter().format(r) for r in caplog.records if r.name != "httpx"]
        for text in (written.out, written.err, *records):
            assert WORD not in text.lower()
        return [json.loads(text) for text in written.out.splitlines()]

    return read


@pytest.fixture
def dist(tmp_path, monkeypatch):
    """A made-up built UI."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("//")
    (tmp_path / "index.html").write_text("<title>mock page</title>")
    monkeypatch.setenv("MONEYFLOW_WEB_DIST", str(tmp_path))


@pytest.fixture
def no_ui(tmp_path, monkeypatch):
    monkeypatch.setenv("MONEYFLOW_WEB_DIST", str(tmp_path))


def _client(url=DB):
    return TestClient(create(url), base_url="http://127.0.0.1", raise_server_exceptions=False)


def create(url):
    return web.create_app(url, today=lambda: TODAY, gate=Local())


def _only(found, status, route, method="GET"):
    assert len(found) == 1, found
    line = found[0]
    assert set(line) == {"severity", "method", "route", "status", "ms"}, line
    assert (line["method"], line["route"], line["status"]) == (method, route, status)
    assert line["severity"] == ("ERROR" if status >= 500 else "INFO")
    assert isinstance(line["ms"], int | float) and line["ms"] >= 0


# ---------------------------------------------------------------- the line of a request


def test_the_line_of_a_page(mongo_db_url, mongo_conn, lines):
    seed(mongo_conn)
    client = _client(mongo_db_url)
    answer = client.get("/api/transactions", params={"text": WORD, "category": WORD}, headers=REFERRER)
    assert answer.status_code == 200
    _only(lines(), 200, "/api/transactions")


def test_the_line_of_a_route_with_an_id_in_it(mongo_db_url, mongo_conn, lines):
    seed(mongo_conn)
    answer = _client(mongo_db_url).get(f"/api/transactions/{WORD}/history", headers=REFERRER)
    assert answer.status_code == 404
    _only(lines(), 404, "/api/transactions/{transaction_id}/history")


def test_the_line_of_a_write_has_its_method_and_no_body(mongo_db_url, mongo_conn, lines):
    seed(mongo_conn)
    answer = _client(mongo_db_url).put(f"/api/categories/{WORD}/colour", json={"colour": WORD})
    assert answer.status_code == 400
    _only(lines(), 400, "/api/categories/{name}/colour", method="PUT")


@pytest.mark.parametrize("path,status", [("/assets/app.js", 200), (f"/assets/{WORD}.js", 404)],
                         ids=["found", "not found"])
def test_the_line_of_an_asset(dist, lines, path, status):
    assert _client().get(path, headers=REFERRER).status_code == status
    _only(lines(), status, "/assets")


def test_the_line_of_the_ui(dist, lines):
    assert _client().get(f"/{WORD}?q={WORD}", headers=REFERRER).status_code == 200
    _only(lines(), 200, "/{path:path}")


def test_the_line_of_an_unknown_address(no_ui, lines):
    assert _client().get(f"/{WORD}?q={WORD}", headers=REFERRER).status_code == 404
    _only(lines(), 404, "none")


@pytest.mark.parametrize("method,headers", [
    ("GET", {"host": f"{WORD}.example.com"}),
    ("PUT", {"origin": f"https://{WORD}.example.com"}),
], ids=["wrong host", "another site"])
def test_the_line_of_a_refused_request(no_ui, lines, method, headers):
    answer = _client().request(method, f"/api/categories/{WORD}/colour", headers=headers)
    assert answer.status_code == 403
    _only(lines(), 403, "gate", method=method)


def test_a_made_up_method_is_other(no_ui, lines):
    _client().request(WORD, "/api/meta")
    found = lines()
    assert [line.get("method") for line in found] == ["other"], found


# ---------------------------------------------------------------- errors


def _break_meta(monkeypatch, run):
    monkeypatch.setattr(web.store, "connect", lambda url: nullcontext())
    monkeypatch.setattr(web.screens, "meta", run)


def _fail(conn, today):
    raise ValueError(WORD)


def _fail_with_cause(conn, today):
    try:
        {}[WORD]
    except KeyError as cause:
        raise RuntimeError(WORD) from cause


@pytest.mark.parametrize("run,name", [(_fail, "ValueError"), (_fail_with_cause, "RuntimeError")],
                         ids=["plain", "with a cause"])
def test_an_error_in_the_code_is_500_with_the_class_and_the_place(no_ui, monkeypatch, lines, run, name):
    _break_meta(monkeypatch, run)
    answer = _client().get("/api/meta", params={"q": WORD}, headers=REFERRER)
    assert (answer.status_code, answer.json()) == (500, {"detail": "internal error", "code": "internal"})
    found = lines()
    requests = [line for line in found if "status" in line]
    assert [(r["route"], r["status"], r["severity"]) for r in requests] == [("/api/meta", 500, "ERROR")], found
    errors = [line for line in found if "error" in line]
    assert [(e["error"], e["severity"]) for e in errors] == [(name, "ERROR")], found
    steps = errors[0]["at"]
    assert any(step.startswith("moneyflow/api/web.py:") for step in steps), steps
    assert any("test_request_log.py:" in step for step in steps), steps


@pytest.mark.parametrize("error,name,code", [
    (pymongo.errors.OperationFailure(WORD, code=11600), "OperationFailure", 11600),
    (pymongo.errors.ServerSelectionTimeoutError(WORD), "ServerSelectionTimeoutError", None),
], ids=["with a code", "without a code"])
def test_a_database_error_is_503_with_the_class_and_the_code(no_ui, monkeypatch, lines, error, name, code):
    def fail(url):
        raise error

    monkeypatch.setattr(web.store, "connect", fail)
    answer = _client().get("/api/meta")
    assert (answer.status_code, answer.json()) == (503, {"detail": "store unavailable", "code": "store_unavailable"})
    found = lines()
    errors = [line for line in found if "error" in line]
    assert [(e["error"], e.get("code"), e["severity"]) for e in errors] == [(name, code, "ERROR")], found
    requests = [line for line in found if "status" in line]
    assert [(r["route"], r["status"], r["severity"]) for r in requests] == [("/api/meta", 503, "ERROR")], found


def _drive(app, incoming=None):
    """One request through RequestLog around `app`: what was sent, and the error that came out."""
    sent = []

    async def receive():
        return incoming or {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "GET", "scheme": "http", "path": f"/{WORD}", "raw_path": f"/{WORD}".encode(),
             "root_path": "", "query_string": f"q={WORD}".encode(), "headers": []}
    try:
        asyncio.run(RequestLog(app)(scope, receive, send))
    except Exception as error:
        return sent, type(error).__name__
    return sent, None


def test_an_error_before_the_answer_is_not_raised_again(lines):
    async def app(scope, receive, send):
        raise ValueError(WORD)

    sent, raised = _drive(app)
    assert raised is None
    assert [m.get("status") for m in sent if m["type"] == "http.response.start"] == [500]
    assert json.loads(b"".join(m.get("body", b"") for m in sent)) == {"detail": "internal error", "code": "internal"}
    found = lines()
    assert [line["error"] for line in found if "error" in line] == ["ValueError"], found
    _only([line for line in found if "error" not in line], 500, "none")


def test_an_error_after_the_answer_began_sends_nothing_twice(lines):
    begun = [{"type": "http.response.start", "status": 200, "headers": []},
             {"type": "http.response.body", "body": b"part", "more_body": True}]

    async def app(scope, receive, send):
        for message in begun:
            await send(message)
        raise ValueError(WORD)

    sent, raised = _drive(app)
    assert raised is None
    assert sent == begun
    found = lines()
    assert [line["error"] for line in found if "error" in line] == ["ValueError"], found
    _only([line for line in found if "error" not in line], 200, "none")


def test_a_client_that_goes_away_is_not_an_error(lines):
    async def app(scope, receive, send):
        await Request(scope, receive).body()

    sent, raised = _drive(app, {"type": "http.disconnect"})
    assert (sent, raised) == ([], None)
    found = lines()
    assert [(line["severity"], line["status"], "error" in line) for line in found] == [("INFO", None, False)], found
