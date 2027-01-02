"""`python -m moneyflow serve` (MF-47/T1, spec section 3). uvicorn is patched: no port is opened, no database is read."""

from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi.testclient import TestClient
from pymongo.errors import OperationFailure

from moneyflow import __main__ as cli
from moneyflow.api import web
from moneyflow.core.model import Owner
from moneyflow.storage import store

DB = "mongodb://127.0.0.1:1/unused_test"
AUDIENCE = "/projects/1/locations/x/services/y"
PERSON = "someone@example.com"
SETTINGS = ("MONEYFLOW_AUTH", "MONEYFLOW_IAP_AUDIENCE", "MONEYFLOW_PEOPLE", "MONEYFLOW_DATABASE_URL")
LOCAL = {"MONEYFLOW_AUTH": "local"}
IAP = {"MONEYFLOW_AUTH": "iap", "MONEYFLOW_IAP_AUDIENCE": AUDIENCE, "MONEYFLOW_PEOPLE": PERSON}


@pytest.fixture
def served(monkeypatch):
    """The calls of uvicorn.run; the settings of this computer are out of the way."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append((args, kwargs)))
    return calls


def _serve(monkeypatch, environ, *argv):
    for name, value in environ.items():
        monkeypatch.setenv(name, value)
    try:
        return cli.main(["serve", *argv])
    except SystemExit as stop:
        return stop.code


def _app(served):
    assert len(served) == 1
    args, _ = served[0]
    return args[0]


@pytest.mark.parametrize("environ,text", [
    ({}, "set MONEYFLOW_AUTH to local or iap"),
    ({"MONEYFLOW_AUTH": ""}, "set MONEYFLOW_AUTH to local or iap"),
    ({"MONEYFLOW_AUTH": "none"}, "set MONEYFLOW_AUTH to local or iap"),
    ({"MONEYFLOW_AUTH": "LOCAL"}, "set MONEYFLOW_AUTH to local or iap"),
    ({**IAP, "MONEYFLOW_IAP_AUDIENCE": ""}, "MONEYFLOW_IAP_AUDIENCE is not set"),
    ({**IAP, "MONEYFLOW_IAP_AUDIENCE": "  "}, "MONEYFLOW_IAP_AUDIENCE is not set"),
    ({"MONEYFLOW_AUTH": "iap", "MONEYFLOW_PEOPLE": PERSON}, "MONEYFLOW_IAP_AUDIENCE is not set"),
    ({"MONEYFLOW_AUTH": "iap", "MONEYFLOW_IAP_AUDIENCE": AUDIENCE}, "MONEYFLOW_PEOPLE has no email in it"),
    ({**IAP, "MONEYFLOW_PEOPLE": ""}, "MONEYFLOW_PEOPLE has no email in it"),
    ({**IAP, "MONEYFLOW_PEOPLE": " , "}, "MONEYFLOW_PEOPLE has no email in it"),
], ids=["mode missing", "mode empty", "mode none", "mode in capitals", "audience empty", "audience spaces",
        "audience missing", "people missing", "people empty", "people only a comma"])
def test_an_incomplete_environment_does_not_start(served, monkeypatch, capsys, environ, text):
    assert _serve(monkeypatch, environ, "--db", DB) == 2
    assert capsys.readouterr().err == text + "\n"
    assert served == []


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "", "::"], ids=["all", "lan", "empty", "all v6"])
def test_local_mode_does_not_start_on_another_address(served, monkeypatch, capsys, host):
    assert _serve(monkeypatch, LOCAL, "--db", DB, "--host", host) == 2
    assert capsys.readouterr().err == ("local mode works only on this computer's own address (127.0.0.1), "
                                       f"not {host}. Set MONEYFLOW_AUTH=iap to serve it elsewhere\n")
    assert served == []


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost"])
def test_local_mode_serves_on_this_computers_own_address(served, monkeypatch, host):
    assert _serve(monkeypatch, LOCAL, "--db", DB, "--host", host, "--port", "9001") == 0
    _app(served)
    assert served[0][1] == {"host": host, "port": 9001, "access_log": False}


def test_the_default_address_is_this_computer_on_8765(served, monkeypatch):
    assert _serve(monkeypatch, LOCAL, "--db", DB) == 0
    _app(served)
    assert served[0][1] == {"host": "127.0.0.1", "port": 8765, "access_log": False}


def test_the_database_url_may_come_from_the_environment(served, monkeypatch):
    assert _serve(monkeypatch, {**LOCAL, "MONEYFLOW_DATABASE_URL": DB}) == 0
    _app(served)


def test_the_served_app_has_the_local_gate(served, monkeypatch):
    assert _serve(monkeypatch, LOCAL, "--db", DB) == 0
    client = TestClient(_app(served), base_url="http://127.0.0.1")
    answer = client.get("/api/meta", headers={"host": "example.com"})
    assert (answer.status_code, answer.json()) == (403, {"detail": "wrong host", "code": "wrong_host"})


def test_iap_mode_serves_on_any_address_and_asks_for_a_proof(served, monkeypatch):
    assert _serve(monkeypatch, IAP, "--db", DB, "--host", "0.0.0.0") == 0
    client = TestClient(_app(served), base_url="http://example.com")
    assert served[0][1] == {"host": "0.0.0.0", "port": 8765, "access_log": False}
    answer = client.get("/api/meta")
    assert (answer.status_code, answer.json()) == (401, {"detail": "sign in", "code": "sign_in"})


@pytest.mark.parametrize("command", ["serve", "migrate"])
def test_a_missing_database_is_refused(served, monkeypatch, capsys, command):
    monkeypatch.setenv("MONEYFLOW_AUTH", "local")
    with pytest.raises(SystemExit) as stop:
        cli.main([command])
    assert stop.value.code == 2
    assert "--db or MONEYFLOW_DATABASE_URL is required" in capsys.readouterr().err
    assert served == []


def test_the_date_is_read_at_each_request(served, monkeypatch):
    days = [date(2001, 1, 1)]

    class Clock(date):
        @classmethod
        def today(cls):
            return days[-1]

    seen = []

    def meta(conn, today):
        seen.append(today)
        raise web.screens.NoSuchMonth()

    monkeypatch.setattr(cli, "date", Clock)
    monkeypatch.setattr(web.store, "connect", lambda url: nullcontext())
    monkeypatch.setattr(web.screens, "meta", meta)
    assert _serve(monkeypatch, LOCAL, "--db", DB) == 0
    client = TestClient(_app(served), base_url="http://127.0.0.1")
    for day in (date(2001, 1, 2), date(2001, 1, 3)):
        days.append(day)
        client.get("/api/meta")
    assert seen == [date(2001, 1, 2), date(2001, 1, 3)]


def test_migrate_with_demo_loads_an_empty_store(served, store_conn, store_url, capsys):
    assert cli.main(["migrate", "--demo", "--db", store_url]) == 0
    assert capsys.readouterr().out == "migrated\nmade-up data loaded\n"
    assert store.counts(store_conn)["transactions"] > 0


def test_migrate_with_demo_leaves_a_store_with_data_alone(served, store_conn, store_url, capsys):
    owner = Owner(id="o1", display="Kim", counterparty_strings=(), budget=True)
    store.replace_imported(store_conn, owners=[owner], accounts=[], transactions=[], rules=[], rulings=[],
                           categories=[], fx_rates=[], category_colours={})
    before = store.counts(store_conn)
    assert cli.main(["migrate", "--demo", "--db", store_url]) == 0
    assert capsys.readouterr().out == "migrated\nthe store has data, no made-up data loaded\n"
    assert store.counts(store_conn) == before


def test_plain_migrate_loads_nothing(served, store_conn, store_url, capsys):
    assert cli.main(["migrate", "--db", store_url]) == 0
    assert capsys.readouterr().out == "migrated\n"
    found = store.counts(store_conn)
    assert (found["owners"], found["accounts"], found["transactions"]) == (0, 0, 0)


@pytest.fixture
def slept(monkeypatch):
    """The waits of the command. Only its own `time` is replaced: pymongo's threads sleep with time.sleep too."""
    waits = []
    monkeypatch.setattr(cli, "time", SimpleNamespace(sleep=waits.append))
    return waits


def _refusing(monkeypatch, message, times):
    calls = []

    def migrate(url):
        calls.append(url)
        if len(calls) <= times:
            raise OperationFailure(message)

    monkeypatch.setattr(cli.store, "migrate", migrate)
    return calls


def test_migrate_waits_for_rights_given_a_moment_ago(served, monkeypatch, slept, capsys):
    calls = _refusing(monkeypatch, "Missing or insufficient permissions.", 2)
    assert cli.main(["migrate", "--db", DB]) == 0
    assert (len(calls), slept) == (3, [15, 15])
    assert capsys.readouterr().out == "migrated\n"


def test_migrate_gives_up_on_missing_rights_after_5_minutes(served, monkeypatch, slept):
    _refusing(monkeypatch, "Missing or insufficient permissions.", 1000)
    with pytest.raises(OperationFailure):
        cli.main(["migrate", "--db", DB])
    assert sum(slept) == 300


def test_migrate_does_not_wait_on_another_refusal(served, monkeypatch, slept):
    calls = _refusing(monkeypatch, "Index with name already exists with different options", 1)
    with pytest.raises(OperationFailure):
        cli.main(["migrate", "--db", DB])
    assert (len(calls), slept) == (1, [])
