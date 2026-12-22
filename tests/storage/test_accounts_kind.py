"""MF-36/T1: accounts carry a kind and debt accounts an opening balance; the people collection is gone."""

import copy
from datetime import date
from decimal import Decimal

import pytest

from moneyflow.storage import mongo, mongo_checks, store
from moneyflow.storage.mongo_checks import INPUT_COLLECTIONS, StoreRefused, check_inputs
from tests.core._builders import TODAY, account, debt_account, owner
from tests.storage.test_mongo_refusals import good


def _import(conn, **incoming):
    base = dict(
        owners=(owner(),), accounts=(account(),), transactions=(), rules=(), rulings=(), categories=("food",),
        fx_rates=(), category_colours={},
    )
    if "people" in INPUT_COLLECTIONS:  # the collection leaves in green
        base["people"] = ()
    return store.replace_imported(conn, **(base | incoming))


def test_t1_kind_and_opening_balance_round_trip(store_conn):
    accounts = (
        account("bank1", kind="bank"),
        account("cash1", kind="cash", cash_from=date(2026, 1, 1)),
        debt_account("alice", "Alice", "12.50"),
    )
    _import(store_conn, accounts=accounts)
    got = store.load_inputs(store_conn, today=TODAY).accounts
    assert [(a.id, a.kind, a.opening_balance) for a in got] == [
        ("alice", "debt", Decimal("12.50")), ("bank1", "bank", None), ("cash1", "cash", None),
    ]


def _docs() -> dict:
    docs = copy.deepcopy(good())
    docs.pop("people", None)
    docs["accounts"][0] |= {"kind": "bank", "opening_balance": None}
    return docs


def _refused(docs: dict, constraint: str) -> None:
    with pytest.raises(StoreRefused) as refusal:
        check_inputs(docs)
    assert refusal.value.constraint == constraint


def _constraint(docs: dict) -> str | None:
    """The constraint that refuses the documents, or None when they are accepted."""
    try:
        check_inputs(docs)
    except StoreRefused as refusal:
        return refusal.constraint
    return None


def test_t1_accounts_kind_check_names_the_four_values():
    for kind in ("savings", ""):
        docs = _docs()
        docs["accounts"][0]["kind"] = kind
        _refused(docs, "accounts_kind_check")
    docs = _docs()
    docs["accounts"][0] |= {"kind": "investment", "opening_balance": Decimal("0.00")}
    assert _constraint(docs) is None
    docs["accounts"][0] |= {"kind": "cash", "cash_from": date(2026, 1, 1), "opening_balance": None}
    check_inputs(docs)


def test_t1_accounts_kind_is_not_null():
    docs = _docs()
    docs["accounts"][0]["kind"] = None
    _refused(docs, "accounts_kind_not_null")


@pytest.mark.parametrize("kind, cash_from", [("cash", None), ("bank", date(2026, 1, 1)), ("debt", date(2026, 1, 1))])
def test_t1_cash_from_is_set_if_and_only_if_cash(kind, cash_from):
    docs = _docs()
    docs["accounts"][0] |= {"kind": kind, "cash_from": cash_from, "opening_balance": Decimal("0.00") if kind == "debt" else None}
    _refused(docs, "accounts_cash_from_check")


@pytest.mark.parametrize("kind, opening", [("debt", None), ("bank", Decimal("1.00")), ("debt", Decimal("-0.01"))])
def test_t1_opening_balance_is_set_if_and_only_if_debt_and_not_negative(kind, opening):
    docs = _docs()
    docs["accounts"][0] |= {"kind": kind, "opening_balance": opening}
    _refused(docs, "accounts_opening_balance_check")


def test_t1_a_debt_account_with_a_zero_opening_balance_is_accepted():
    docs = _docs()
    docs["accounts"][0] |= {"kind": "debt", "opening_balance": Decimal("0.00")}
    check_inputs(docs)
    assert mongo_checks.REQUIRED_INPUTS["accounts"].count("kind") == 1


@pytest.mark.parametrize("opening", [None, Decimal("-0.01")])
def test_t1_an_investment_account_needs_an_opening_balance_that_is_not_negative(opening):
    docs = _docs()
    docs["accounts"][0] |= {"kind": "investment", "opening_balance": opening}
    _refused(docs, "accounts_opening_balance_check")


@pytest.mark.parametrize("opening", [Decimal("0.00"), Decimal("12.50")])
def test_t1_an_investment_account_with_an_opening_balance_is_accepted(opening):
    docs = _docs()
    docs["accounts"][0] |= {"kind": "investment", "opening_balance": opening}
    assert _constraint(docs) is None


def test_t1_people_collection_is_gone_from_the_store_constants():
    assert "people" not in mongo.COLLECTIONS
    assert "people" not in INPUT_COLLECTIONS
    assert "people" not in mongo_checks.REQUIRED_INPUTS
    assert "people" not in mongo._INPUT_COLUMNS


def test_t1_load_inputs_has_no_people(store_conn):
    _import(store_conn)
    assert not hasattr(store.load_inputs(store_conn, today=TODAY), "people")


def test_t1_note_round_trips_on_a_debt_account(store_conn):
    from dataclasses import replace

    _import(store_conn, accounts=(replace(debt_account("alice", "Alice", "1.00"), note="a note"), account()))
    got = {a.id: a.note for a in store.load_inputs(store_conn, today=TODAY).accounts}
    assert got == {"acc1": None, "alice": "a note"}


def test_t1_load_inputs_refuses_an_account_without_a_kind_and_names_the_move(store_conn):
    from moneyflow.core.model import BuildRefused
    from tests.store_rows import insert_row

    insert_row(store_conn, "owners", {"id": "o", "display": "o", "counterparty_strings": [], "budget": True})
    insert_row(store_conn, "accounts", {
        "id": "old1", "name": "old1", "currency": "UAH", "owner": "o", "role": "main", "include": True,
        "cash_from": None, "fx_income_floor_step": Decimal("5.00"), "cash_opening": None,
    })
    with pytest.raises(BuildRefused) as refusal:
        store.load_inputs(store_conn, today=TODAY)
    assert "old1" in refusal.value.reason and "tools.accounts_kind" in refusal.value.reason
