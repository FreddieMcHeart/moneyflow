"""The `setup` and `bank-accounts` commands (MF-50/T4). The bank is a fake; every name and amount is made up."""

import json
import shutil
import urllib.request
from decimal import Decimal
from pathlib import Path

import pytest

from moneyflow import __main__ as cli
from moneyflow import setup_cli
from moneyflow.adapters import rates
from moneyflow.core.model import Settings
from moneyflow.storage import store
from tests.bank_load_fakes import ok, status
from tests.copy_helpers import whole_store
from tests.services.test_bank_import import Pages

DOCS = Path(__file__).parents[1] / "docs"
TOKEN = "made-up-token-of-kim"
HIDDEN = ("Made-up Person", "537541******0000", "UA00MADEUP", "987654321", "123123", "Made-up jar", TOKEN)
LISTED = {
    "name": "Made-up Person",
    "accounts": [
        {"id": "acc-made-up-1", "type": "black", "currencyCode": 980, "balance": 987654321, "creditLimit": 123123,
         "maskedPan": ["537541******0000"], "iban": "UA00MADEUP"},
        {"id": "acc-made-up-2", "type": "fop", "currencyCode": 392, "balance": 0, "creditLimit": 0, "maskedPan": []},
    ],
    "jars": [{"id": "jar-made-up", "title": "Made-up jar", "currencyCode": 980, "balance": 1}],
}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)
    monkeypatch.setattr(rates, "fetch_url", Pages())
    for name in ("K_SERVICE", "CLOUD_RUN_JOB", "MONEYFLOW_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


def run(*argv: str) -> int:
    try:
        return cli.main(list(argv))
    except SystemExit as stop:
        return stop.code


@pytest.fixture
def example(tmp_path) -> Path:
    return Path(shutil.copy(DOCS / "setup.example.json", tmp_path / "setup.json"))


def test_setup_writes_the_file_and_check_finds_no_difference(store_conn, store_url, example, capsys):
    assert run("setup", str(example), "--db", store_url) == 0
    assert store.load_settings(store_conn) == Settings("EUR", "calendar", "2026-03", Decimal("0.01"))
    assert sorted(d["_id"] for d in store_conn.db.accounts.find()) == ["main-card", "wallet"]
    assert sorted(d["_id"] for d in store_conn.db.owners.find()) == ["kim", "lee"]
    capsys.readouterr()
    assert run("check", "--db", store_url) == 0
    assert "different 0" in capsys.readouterr().out


def test_the_example_file_takes_the_example_rows(store_conn, store_url, example, tmp_path, capsys):
    files = tmp_path / "files"
    files.mkdir()
    shutil.copy(DOCS / "example.csv", files / "main-card.csv")
    rows = len((DOCS / "example.csv").read_text(encoding="utf-8").strip().splitlines()) - 1

    assert run("setup", str(example), "--db", store_url) == 0
    assert run("bank-import", "--db", store_url, "--files", str(files)) == 0
    assert store_conn.db.transactions.count_documents({"account_id": "main-card"}) == rows
    capsys.readouterr()
    assert run("check", "--db", store_url) == 0


def test_a_dry_run_prints_the_lines_of_the_write_and_writes_nothing(store_conn, store_url, example, capsys):
    before = whole_store(store_conn)
    assert run("setup", str(example), "--db", store_url, "--dry-run") == 0
    shown = capsys.readouterr().out
    assert whole_store(store_conn) == before
    for word in ("EUR", "2026-03", "Kim", "Lee", "main-card", "wallet", "Groceries", "Transport", "Investments"):
        assert word in shown

    assert run("setup", str(example), "--db", store_url) == 0
    assert capsys.readouterr().out == shown


@pytest.mark.parametrize("options", [[], ["--dry-run"]], ids=["write", "dry-run"])
def test_setup_of_a_filled_database_exits_1(store_conn, store_url, example, options, capsys):
    store_conn.db.owners.insert_one(
        {"_id": "sam", "id": "sam", "display": "Sam", "counterparty_strings": [], "budget": True})
    before = whole_store(store_conn)
    assert run("setup", str(example), "--db", store_url, *options) == 1
    assert capsys.readouterr().err == "the database is not empty, setup fills only an empty one\n"
    assert whole_store(store_conn) == before


@pytest.mark.parametrize("content, message", [
    (b'{"currency": "\xff"}', "the file is not UTF-8 text"),
    (json.dumps({"colour": "red"}).encode(), "unknown field: colour"),
], ids=["not-utf-8", "unknown-key"])
def test_setup_of_a_wrong_file_exits_1(store_conn, store_url, tmp_path, content, message, capsys):
    path = tmp_path / "setup.json"
    path.write_bytes(content)
    before = whole_store(store_conn)
    assert run("setup", str(path), "--db", store_url) == 1
    assert capsys.readouterr().err == message + "\n"
    assert whole_store(store_conn) == before


def test_setup_of_a_file_that_is_not_there_exits_2(store_conn, store_url, tmp_path, capsys):
    assert run("setup", str(tmp_path / "nothing.json"), "--db", store_url) == 2
    assert "nothing.json" in capsys.readouterr().err


class Bank:
    """`ask` of the adapter: one answer to every request."""

    def __init__(self) -> None:
        self.answer, self.asked = ok(LISTED), []

    def __call__(self, path: str, token: str, timeout: float):
        self.asked.append((path, token))
        return self.answer


@pytest.fixture
def bank(monkeypatch) -> Bank:
    fake = Bank()
    monkeypatch.setattr(setup_cli, "ask_bank", fake)
    monkeypatch.setattr(setup_cli, "SLEEP", lambda seconds: None)
    monkeypatch.setenv("TOKEN_KIM", TOKEN)
    return fake


def test_bank_accounts_prints_id_type_and_currency_without_a_database(bank, capsys):
    assert run("bank-accounts", "--token-env", "TOKEN_KIM") == 0
    out, err = capsys.readouterr()
    for words in (("acc-made-up-1", "black", "UAH"), ("acc-made-up-2", "fop", "392")):
        assert [line for line in out.splitlines() if all(word in line for word in words)], words
    assert not [secret for secret in HIDDEN if secret in out + err]
    assert bank.asked == [("/personal/client-info", TOKEN)]


@pytest.mark.parametrize("answer, message", [
    (status(401), "the bank refused the token"),
    (status(500), "the bank didn't answer"),
], ids=["refused-token", "bank-down"])
def test_bank_accounts_exits_1_when_the_bank_gives_nothing(bank, answer, message, capsys):
    bank.answer = answer
    assert run("bank-accounts", "--token-env", "TOKEN_KIM") == 1
    out, err = capsys.readouterr()
    assert message in err
    assert TOKEN not in out + err


@pytest.mark.parametrize("value", [None, " \n"], ids=["unset", "blank"])
def test_bank_accounts_without_the_setting_exits_2(bank, monkeypatch, value, capsys):
    if value is None:
        monkeypatch.delenv("TOKEN_KIM")
    else:
        monkeypatch.setenv("TOKEN_KIM", value)
    assert run("bank-accounts", "--token-env", "TOKEN_KIM") == 2
    assert "TOKEN_KIM" in capsys.readouterr().err
    assert bank.asked == []


def test_a_token_pasted_as_the_setting_s_name_exits_2_and_is_not_repeated(bank, capsys):
    pasted = "uMadeUp-pasted_token123"
    assert run("bank-accounts", "--token-env", pasted) == 2
    out, err = capsys.readouterr()
    assert err and pasted not in out + err
    assert bank.asked == []
