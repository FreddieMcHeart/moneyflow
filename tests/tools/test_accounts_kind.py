"""tools.accounts_kind: the one-off move from people to debt accounts. Mock names only."""

import re
from datetime import date
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.storage import mongo, mongo_checks
from tests.store_rows import insert_row
from tools.accounts_kind.__main__ import main


def _owner(conn, id: str = "o", budget: bool = True) -> None:
    insert_row(conn, "owners", {"id": id, "display": id, "counterparty_strings": [], "budget": budget})


def _account(conn, id: str, cash_from: date | None = None) -> None:
    insert_row(conn, "accounts", {
        "id": id, "name": id, "currency": "UAH", "owner": "o", "role": "main", "include": True,
        "cash_from": cash_from, "fx_income_floor_step": Decimal("5.00"), "cash_opening": None,
    })


def _person(conn, id: str, display: str, opening: str, note: str | None = None) -> None:
    conn.db.people.insert_one({"_id": id, "id": id, "display": display, "opening_balance": Decimal128(opening), "note": note})


def _unmoved(conn) -> None:
    _owner(conn)
    _account(conn, "card")
    _account(conn, "cash1", date(2026, 1, 1))
    _person(conn, "alice", "Alice", "37.50", "a note")
    _person(conn, "bob", "Bob", "0.00")


def _snapshot(conn) -> dict:
    return {c: sorted(conn.db[c].find(), key=lambda d: d["_id"]) for c in ("owners", "accounts", "people")}


def test_t1_move_sets_kinds_turns_people_into_debt_accounts_and_empties_people(store_conn, store_url):
    _unmoved(store_conn)
    main(["--db", store_url])
    accounts = {d["_id"]: d for d in store_conn.db.accounts.find()}
    assert {i: d.get("kind") for i, d in accounts.items()} == {"card": "bank", "cash1": "cash", "alice": "debt", "bob": "debt"}
    alice = accounts["alice"]
    assert (alice["name"], alice["currency"], alice["owner"], alice["role"], alice["include"]) == ("Alice", "UAH", "o", "debt", False)
    assert (alice["cash_from"], alice["cash_opening"], alice["fx_income_floor_step"].to_decimal()) == (None, None, Decimal("1"))
    assert alice["opening_balance"].to_decimal() == Decimal("37.50")
    assert accounts["card"].get("opening_balance") is None
    assert store_conn.db.people.count_documents({}) == 0


def test_t1_moved_store_passes_check_inputs(store_conn, store_url):
    _unmoved(store_conn)
    main(["--db", store_url])
    docs = {c: [mongo._from_document(c, d) | {"_id": d["_id"]} for d in store_conn.db[c].find()] for c in mongo_checks.INPUT_COLLECTIONS}
    assert {a["id"]: a["kind"] for a in docs["accounts"]} == {"card": "bank", "cash1": "cash", "alice": "debt", "bob": "debt"}
    mongo_checks.check_inputs(docs)


def test_t1_second_run_changes_nothing_and_prints_zeros(store_conn, store_url, capsys):
    _unmoved(store_conn)
    main(["--db", store_url])
    first = capsys.readouterr().out
    after_first = _snapshot(store_conn)
    main(["--db", store_url])
    second = capsys.readouterr().out
    assert first.strip() != ""
    assert second.strip() != "" and set(re.findall(r"\d+", second)) == {"0"}
    assert _snapshot(store_conn) == after_first


def _refuses_and_writes_nothing(conn, url) -> None:
    before = _snapshot(conn)
    with pytest.raises(SystemExit) as refusal:
        main(["--db", url])
    assert refusal.value.code == 2
    assert _snapshot(conn) == before


def test_t1_move_refuses_a_person_id_that_is_an_account_id(store_conn, store_url):
    _unmoved(store_conn)
    _person(store_conn, "card", "Card Person", "1.00")
    _refuses_and_writes_nothing(store_conn, store_url)


def test_t1_move_refuses_two_cash_accounts(store_conn, store_url):
    _unmoved(store_conn)
    _account(store_conn, "cash2", date(2026, 2, 1))
    _refuses_and_writes_nothing(store_conn, store_url)


def test_t1_move_refuses_a_store_without_exactly_one_budget_owner(store_conn, store_url):
    # two budget owners cannot be planted: the store's unique index refuses them; zero is the reachable case
    _owner(store_conn, "o", budget=False)
    _owner(store_conn, "p", budget=False)
    _account(store_conn, "card")
    _person(store_conn, "alice", "Alice", "1.00")
    _refuses_and_writes_nothing(store_conn, store_url)


def test_t1_move_keeps_the_persons_note_on_the_debt_account(store_conn, store_url):
    _unmoved(store_conn)
    main(["--db", store_url])
    accounts = {d["_id"]: d for d in store_conn.db.accounts.find()}
    assert accounts["alice"].get("note") == "a note"
    assert accounts["bob"].get("note") is None
