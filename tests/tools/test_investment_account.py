"""MF-40/T1: tools.investment_account creates and updates an investment account. Mock names only."""

import re
from datetime import datetime
from decimal import Decimal

import pytest

from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import account, debt_account, owner, tx
from tests.seed_ledger import seed_ledger
from tests.storage.test_mongo_ledger import declare, entry
from tests.store_rows import insert_row
from tools.investment_account.__main__ import main


@pytest.fixture
def conn(store_conn):
    store_conn.db.subcategories.delete_many({})
    store.replace_imported(
        store_conn, owners=(owner("p", budget=False), owner("o")), accounts=(account(), debt_account("alice", "Alice", "1.00")),
        transactions=(tx("t1"),), rules=(), rulings=(), categories=("Investments", "Food"), fx_rates=(), category_colours={},
    )
    yield store_conn
    store_conn.db.subcategories.delete_many({})


def _plant(conn, id: str = "fund", name: str = "Fund") -> None:
    insert_row(conn, "accounts", {
        "id": id, "name": name, "currency": "UAH", "owner": "o", "role": "investment", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal("1.00"), "cash_opening": None, "kind": "investment",
        "opening_balance": Decimal("100.00"), "note": "old note",
    })


def _run(url: str, *extra: str, id: str = "fund", name: str = "Fund", opening: str = "200.00") -> None:
    main(["--db", url, "--id", id, "--name", name, f"--opening={opening}", *extra])


def _doc(conn, id: str = "fund") -> dict | None:
    return conn.db.accounts.find_one({"_id": id})


def test_t1_first_run_stores_every_field_and_declares_the_subcategory(conn, store_url):
    _run(store_url, "--note", "first", opening="12.50")
    doc = _doc(conn)
    assert doc is not None, "no account after the run"
    assert (doc["id"], doc["name"], doc["currency"], doc["owner"], doc["role"], doc["include"], doc["kind"]) == (
        "fund", "Fund", "UAH", "o", "investment", False, "investment",
    )
    assert (doc["cash_from"], doc["cash_opening"], doc["note"]) == (None, None, "first")
    assert doc["fx_income_floor_step"].to_decimal() == Decimal("1")
    assert doc["opening_balance"].to_decimal() == Decimal("12.50")
    assert [(c, n) for c, n, _ in store.load_subcategories(conn)] == [("Investments", "Fund")]


def test_t1_the_subcategory_is_not_declared_when_the_ledger_has_it(conn, store_url):
    seed_ledger(conn, (entry("t1", category="Investments", subcategory="Fund"),), summaries=(), built_for=tx().date)
    _run(store_url)
    assert _doc(conn) is not None, "no account after the run"
    assert store.load_subcategories(conn) == ()


def test_t1_the_subcategory_is_not_declared_again(conn, store_url):
    declare(conn, "Investments", "Fund")
    before = store.load_subcategories(conn)
    _run(store_url)
    assert _doc(conn) is not None, "no account after the run"
    assert store.load_subcategories(conn) == before


def test_t1_second_run_changes_the_opening_balance_and_the_note_only(conn, store_url, capsys):
    _plant(conn)
    before = _doc(conn)
    _run(store_url, "--note", "new note")
    after = _doc(conn)
    assert (after["opening_balance"].to_decimal(), after["note"]) == (Decimal("200.00"), "new note")
    same = set(before) - {"opening_balance", "note"}
    assert set(after) == set(before) and {k: after[k] for k in same} == {k: before[k] for k in same}
    out = capsys.readouterr().out
    assert re.search(r"100\.00.*->.*200\.00", out, re.S), f"no before -> after in {out!r}"


def test_t1_a_run_without_note_keeps_the_stored_note(conn, store_url):
    _plant(conn)
    _run(store_url)
    doc = _doc(conn)
    assert (doc["opening_balance"].to_decimal(), doc["note"]) == (Decimal("200.00"), "old note")


@pytest.mark.parametrize("changed", [
    pytest.param({"name": "Bonds"}, id="other-name-for-the-id"),
    pytest.param({"id": "alice", "name": "Alice"}, id="id-of-another-kind"),
    pytest.param({"id": "fund2"}, id="second-account-with-the-name"),
    pytest.param({"opening": "-1.00"}, id="negative-amount"),
    pytest.param({"opening": "1.005"}, id="three-decimals"),
])
def test_t1_a_refused_run_exits_2_and_writes_nothing(conn, store_url, capsys, changed):
    _plant(conn)

    def state():
        return (sorted(conn.db.accounts.find(), key=lambda d: d["_id"]), store.load_subcategories(conn))

    before = state()
    with pytest.raises(SystemExit) as refusal:
        _run(store_url, **changed)
    assert refusal.value.code == 2
    assert capsys.readouterr().err.strip() != ""
    assert state() == before


def test_t1_a_run_the_stored_checks_refuse_writes_nothing(conn, store_url, monkeypatch):
    def refuse(*args):
        raise StoreRefused("accounts_kind_check")

    monkeypatch.setattr(mongo, "check_stored_inputs", refuse)
    with pytest.raises(SystemExit) as refusal:
        _run(store_url)
    assert refusal.value.code == 2
    assert _doc(conn) is None
    assert store.load_subcategories(conn) == ()


def _stale_ledger(conn) -> None:
    """A stored ledger that no build of the inputs would give."""
    seed_ledger(conn, (entry("t1", amount="-1.23", category="Food"),), summaries=(), built_for=tx().date)


def test_a_run_rebuilds_the_ledger(conn, store_url):
    _stale_ledger(conn)
    _run(store_url)
    assert [str(e.amount) for e in store.load_ledger(conn)] != ["-1.23"], "the ledger was not rebuilt"


def test_a_run_whose_build_is_refused_exits_1_with_the_reason(conn, store_url, capsys):
    _stale_ledger(conn)
    insert_row(conn, "rulings", {
        "id": "attribute:t1", "transaction_id": "t1", "kind": "attribute",
        "payload": {"budget_month": "2026-01"},
        "created_by": "operator", "created_at": datetime(2026, 1, 1),
    })
    with pytest.raises(SystemExit) as stop:
        _run(store_url)
    assert stop.value.code == 1
    said = capsys.readouterr()
    assert "is not on an income-account income row" in said.out + said.err
    assert _doc(conn) is not None, "the write itself stays"
