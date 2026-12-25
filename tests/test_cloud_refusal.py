"""The local app and a cloud database, and a failed sign-in (MF-53/T1, spec section 2). Nothing connects."""

import importlib

import pytest
import uvicorn

from moneyflow import __main__ as cli
from moneyflow.api import mcp_server
from moneyflow.storage import mongo

CLOUD = "mongodb://x.firestore.goog:443/moneyflow?authMechanism=MONGODB-OIDC&tls=true"
UNUSED = "mongodb://127.0.0.1:1/unused_test"
REFUSED = "the local app doesn't open a cloud database, use its address\n"
SIGNED_OUT = "gcloud isn't signed in, run: gcloud auth login"
IAP = {"MONEYFLOW_AUTH": "iap", "MONEYFLOW_IAP_AUDIENCE": "/projects/1/locations/x/services/y",
       "MONEYFLOW_PEOPLE": "kim@example.com"}


@pytest.fixture
def clients(monkeypatch):
    """The URLs a database client was asked for; every one fails to open."""
    asked = []

    def opened(url, **kwargs):
        asked.append(url)
        raise AssertionError("a test opened a database client")

    monkeypatch.setattr(mongo, "MongoClient", opened)
    for name in ("MONEYFLOW_AUTH", "MONEYFLOW_IAP_AUDIENCE", "MONEYFLOW_PEOPLE", "MONEYFLOW_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    return asked


@pytest.fixture
def served(monkeypatch):
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append(args))
    return calls


def test_local_serve_refuses_a_cloud_url(monkeypatch, capsys, clients, served):
    monkeypatch.setenv("MONEYFLOW_AUTH", "local")
    assert cli.main(["serve", "--db", CLOUD]) == 2
    assert capsys.readouterr().err == REFUSED
    assert (served, clients) == ([], [])


def test_iap_serve_still_takes_a_cloud_url(monkeypatch, clients, served):
    for name, value in IAP.items():
        monkeypatch.setenv(name, value)
    assert cli.main(["serve", "--db", CLOUD]) == 0
    assert len(served) == 1


def test_mcp_refuses_a_cloud_url(monkeypatch, capsys, clients):
    started = []

    class Server:
        def run(self, **kwargs):
            started.append(kwargs)

    monkeypatch.setattr(mcp_server, "create_server", lambda url: Server())
    assert cli.main(["mcp", "--db", CLOUD]) == 2
    assert capsys.readouterr().err == REFUSED
    assert (started, clients) == ([], [])


@pytest.mark.parametrize("argv", [
    ["rebuild"], ["check"], ["migrate"], ["to-review"], ["pull-list"], ["entries", "log"], ["bank-import", "--files", "."],
], ids=lambda argv: argv[0])
def test_a_failed_sign_in_is_one_line_and_exit_2(monkeypatch, capsys, argv):
    def signed_out(url):
        raise mongo.SignInFailed(SIGNED_OUT)

    monkeypatch.setattr(mongo, "_client", signed_out)
    try:
        code = cli.main([*argv, "--db", UNUSED])
    except mongo.SignInFailed:
        code = "SignInFailed escaped with a traceback"
    assert code == 2
    assert capsys.readouterr() == ("", SIGNED_OUT + "\n")


@pytest.mark.parametrize("tool, argv", [
    ("accounts_kind", []), ("month_totals", ["compare", "FILE"]), ("recolour", ["check", "FILE"]),
    ("investment_account", ["--id", "demo", "--name", "Kim", "--opening", "1"]),
], ids=lambda value: value if isinstance(value, str) else "")
def test_a_failed_sign_in_of_a_tool_is_one_line_and_exit_2(monkeypatch, capsys, tmp_path, tool, argv):
    def signed_out(url):
        raise mongo.SignInFailed(SIGNED_OUT)

    monkeypatch.setattr(mongo, "_client", signed_out)
    file = tmp_path / "file.json"
    file.write_text("{}")
    main = importlib.import_module(f"tools.{tool}.__main__").main
    with pytest.raises(SystemExit) as stop:
        main([str(file) if arg == "FILE" else arg for arg in argv] + ["--db", UNUSED])
    assert stop.value.code == 2
    assert capsys.readouterr() == ("", SIGNED_OUT + "\n")
