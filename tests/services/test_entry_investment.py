"""Entries of kind investment (MF-50). Made-up names and amounts only; the seed is the one of test_entry_inputs.

The expected documents are literals: they are what the retired investment account tool stored.
"""

from datetime import datetime
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.services import entries
from moneyflow.storage import store
from tests.services.test_change import assert_results_are_a_fresh_build
from tests.services.test_entry_inputs import (  # noqa: F401  (conn is a fixture)
    an_account, conn, do_set, everything, remove, undo,
)
from tests.store_rows import insert_row

KIND = "investment"


def an_investment(id="bonds", name="Bonds", opening="12.50", **more):
    return {"id": id, "name": name, "opening": opening, **more}


def a_document(id, name, opening, note):
    return {
        "_id": id, "id": id, "name": name, "currency": "UAH", "owner": "o", "role": "investment", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal128("1.00"), "cash_opening": None, "kind": "investment",
        "opening_balance": Decimal128(opening), "note": note, "pull": "never", "token_env": None,
    }


def accepted(call, *args):
    """The call, with a refusal reported as the failure it is."""
    try:
        return call(*args)
    except entries.EntryRefused as refusal:
        raise AssertionError(f"refused: {refusal}") from refusal


def set_(conn, raw):
    return accepted(do_set, conn, KIND, raw)


def account(conn, id):
    return conn.db.accounts.find_one({"_id": id})


def pairs(conn, name):
    found = conn.db.subcategories.find({"category": "Investments", "name": name})
    return [{k: v for k, v in d.items() if k != "created_at"} for d in found]


def listed(conn):
    return accepted(entries.listing, conn, KIND)


def assert_refused(conn, raw, words):
    before = everything(conn)
    with pytest.raises(entries.EntryRefused) as refused:
        do_set(conn, KIND, raw)
    for word in words:
        assert word in str(refused.value), f"{word!r} is not in: {refused.value}"
    assert everything(conn) == before


def test_set_stores_a_new_investment_account_and_its_subcategory(conn):
    set_(conn, an_investment(note="first"))

    assert account(conn, "bonds") == a_document("bonds", "Bonds", "12.50", "first")
    assert pairs(conn, "Bonds") == [{"_id": "Investments|Bonds", "category": "Investments", "name": "Bonds"}]
    assert_results_are_a_fresh_build(conn)


def test_a_new_investment_account_without_a_note_has_none(conn):
    set_(conn, an_investment())

    assert account(conn, "bonds") == a_document("bonds", "Bonds", "12.50", None)


def test_a_declared_subcategory_is_not_made_again(conn):
    conn.db.subcategories.insert_one(
        {"_id": "Investments|Bonds", "category": "Investments", "name": "Bonds", "created_at": None, "mine": 1})

    set_(conn, an_investment())

    assert account(conn, "bonds") is not None
    assert pairs(conn, "Bonds") == [
        {"_id": "Investments|Bonds", "category": "Investments", "name": "Bonds", "mine": 1}]


def test_a_subcategory_the_ledger_has_is_not_made(conn):
    # a stored ledger row with the pair; the rebuild that follows the change writes its own rows over it
    conn.db.ledger_entries.update_one(
        {"transaction_id": "e1"}, {"$set": {"category": "Investments", "subcategory": "Bonds"}})

    set_(conn, an_investment())

    assert account(conn, "bonds") is not None
    assert pairs(conn, "Bonds") == []


def test_a_change_of_opening_keeps_the_note_and_makes_no_subcategory(conn):
    set_(conn, an_investment(note="first"))
    conn.db.subcategories.delete_many({"category": "Investments"})

    set_(conn, an_investment(opening="30.00"))

    assert account(conn, "bonds") == a_document("bonds", "Bonds", "30.00", "first")
    assert pairs(conn, "Bonds") == []
    assert_results_are_a_fresh_build(conn)


def test_a_new_note_replaces_the_stored_one(conn):
    set_(conn, an_investment(note="first"))

    set_(conn, an_investment(note="second"))

    assert account(conn, "bonds") == a_document("bonds", "Bonds", "12.50", "second")


def test_an_opening_of_zero_is_accepted(conn):
    set_(conn, an_investment(opening="0"))

    assert account(conn, "bonds")["opening_balance"].to_decimal() == 0


def test_the_name_is_trimmed(conn):
    set_(conn, an_investment(name="  Bonds "))

    assert account(conn, "bonds")["name"] == "Bonds"
    assert [d["_id"] for d in pairs(conn, "Bonds")] == ["Investments|Bonds"]


@pytest.mark.parametrize("name", ["a|b", "a/b", " "])
def test_a_bad_name_is_refused(conn, name):
    assert_refused(conn, an_investment(name=name), ["name"])


@pytest.mark.parametrize("opening", ["-1", "1.234", "abc"])
def test_a_bad_opening_is_refused(conn, opening):
    assert_refused(conn, an_investment(opening=opening), ["opening"])


@pytest.mark.parametrize("field", ["id", "name", "opening"])
def test_a_missing_field_is_refused(conn, field):
    assert_refused(conn, {k: v for k, v in an_investment().items() if k != field}, ["missing field", field])


def test_a_second_investment_account_with_the_same_name_is_refused(conn):
    assert_refused(conn, an_investment(id="fund2", name="Fund"), ["named Fund"])


def test_another_name_for_a_stored_id_is_refused(conn):
    assert_refused(conn, an_investment(id="fund", name="Other"), ["named Fund"])


@pytest.mark.parametrize("id", ["acc1", "alice"])
def test_the_id_of_another_sort_of_account_is_refused(conn, id):
    assert_refused(conn, an_investment(id=id), ["id", "account"] if id == "acc1" else ["account"])


@pytest.mark.parametrize("budget_owners", [0, 2])
def test_a_new_account_needs_exactly_one_budget_owner(conn, budget_owners):
    conn.db.owners.update_many({}, {"$set": {"budget": budget_owners == 2}})

    assert_refused(conn, an_investment(), ["budget owner"])


def test_list_shows_the_investment_accounts(conn):
    assert listed(conn) == [{"id": "fund", "name": "Fund", "opening": "10.00", "note": None}]


def test_remove_and_its_undo(conn):
    set_(conn, an_investment())
    doc = account(conn, "bonds")

    accepted(remove, conn, KIND, "bonds")
    assert account(conn, "bonds") is None
    assert_results_are_a_fresh_build(conn)

    undo(conn, 2)
    assert account(conn, "bonds") == doc


def assert_undo_of_the_new_account_is_refused(conn, *words):
    before = everything(conn), list(conn.db.plan_lines.find())

    with pytest.raises(entries.EntryRefused) as refused:
        undo(conn, 1)

    for word in ("Investments", "Bonds", "used by", *words):
        assert word in str(refused.value), f"{word!r} is not in: {refused.value}"
    assert (everything(conn), list(conn.db.plan_lines.find())) == before


def with_the_new_account_and_its_category(conn):
    set_(conn, an_investment())
    insert_row(conn, "categories", {"name": "Investments", "created_by": "operator", "created_at": datetime(2026, 1, 1)})


def test_the_undo_of_a_new_account_is_refused_while_a_plan_line_names_its_subcategory(conn):
    with_the_new_account_and_its_category(conn)
    store.set_plan_amount(conn, "2026-02", "Investments", "Bonds", "UAH", Decimal("5.00"))

    assert_undo_of_the_new_account_is_refused(conn, "1 plan lines")


def test_the_undo_of_a_new_account_is_refused_while_a_ruling_names_its_subcategory(conn):
    with_the_new_account_and_its_category(conn)
    part = {"category": "Investments", "subcategory": "Bonds"}
    accepted(do_set, conn, "split", {
        "transaction": "e1", "parts": [{"amount": "40.00", **part}, {"amount": "25.50", "category": "misc"}]})

    assert_undo_of_the_new_account_is_refused(conn, "1 rulings")


def test_the_undo_of_a_removal_is_refused_when_the_name_is_taken_meanwhile(conn):
    set_(conn, an_investment())
    accepted(remove, conn, KIND, "bonds")
    set_(conn, an_investment(id="bonds2"))
    before = everything(conn)

    with pytest.raises(entries.EntryRefused) as refused:
        undo(conn, 2)

    assert "another investment account is named Bonds" in str(refused.value), str(refused.value)
    assert everything(conn) == before


def test_the_undo_of_an_undo_is_refused_when_the_subcategory_was_added_again(conn):
    with_the_new_account_and_its_category(conn)
    undo(conn, 1)
    store.add_subcategory(conn, "Investments", "Bonds")
    before = everything(conn)

    with pytest.raises(entries.EntryRefused) as refused:
        undo(conn, 2)

    assert "Investments|Bonds" in str(refused.value), str(refused.value)
    assert everything(conn) == before


def test_an_account_with_transactions_is_not_removed(conn):
    conn.db.transactions.update_one({"_id": "x1"}, {"$set": {"account_id": "fund"}})
    before = everything(conn)

    with pytest.raises(entries.EntryRefused) as refused:
        remove(conn, KIND, "fund")

    assert "has transactions" in str(refused.value), str(refused.value)
    assert everything(conn) == before
