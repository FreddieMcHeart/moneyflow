"""A rebuild stores the month and account totals, and nothing it stores depends on the day it runs."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import bson
import pytest
from bson.decimal128 import Decimal128

from moneyflow.core.model import BuildRefused
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from tests.conftest import wait_for_indexes
from tests.core._builders import account, attribute_ruling, debt_account, investment_account, owner, rule, split_ruling, tx
from tests.store_rows import insert_row

_DAY = date(2026, 1, 20)
_LATER = date(2026, 3, 9)
_RESULTS = ("ledger_entries", "month_summaries", "month_totals", "account_totals")
_NEW_ENTRY_FIELDS = ("description", "comment", "time", "mcc", "whole_row", "ruling_owner")


def _seed(conn) -> None:
    """One cycle with a bank row, a split row, a transfer to a debt account and a cash spending."""
    store.replace_imported(
        conn,
        owners=(owner(),),
        accounts=(
            account(), account("inc", role="income"),
            replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=Decimal("1000.00")),
            debt_account(), investment_account(),
        ),
        transactions=(
            tx("pay", account_id="inc", amount="1000.00", direction="income"),
            replace(tx("t1", description="bus", comment="ride", day=5), mcc=4111),
            tx("t2", description="market", day=6),
        ),
        rules=(replace(rule("r1", 10, 0, "food", None, description_contains="bus"), created_by="import"),),
        rulings=(
            attribute_ruling("pay", "2026-01"),
            split_ruling("t2", 1, "6.00", "food"), split_ruling("t2", 2, "4.00", "food", "cafe"),
        ),
        categories=("food", "Income", "Debts"), fx_rates=(), category_colours={})
    zone = timezone(timedelta(hours=2))
    insert_row(conn, "transfers", {
        "id": "tr1", "date": date(2026, 1, 12), "time": datetime(2026, 1, 12, 15, 30, 45, 123456, tzinfo=zone),
        "from_account": "cash", "to_account": "alice", "amount": Decimal("200.00"), "currency": "UAH", "note": "loan",
        "created_by": "operator", "created_at": datetime(2026, 1, 12, 16, 0),
    })
    insert_row(conn, "cash_edits", {
        "id": "c1", "date": date(2026, 1, 13), "time": datetime(2026, 1, 13, 9, 15, 0, 987654), "kind": "spending",
        "difference": Decimal("-25.00"), "counted": Decimal("775.00"), "category": "food", "subcategory": None,
        "created_by": "operator", "created_at": datetime(2026, 1, 13, 9, 15),
    })


def _dump(conn, *collections: str) -> dict[str, dict]:
    return {c: {d["_id"]: d for d in conn.db[c].find()} for c in collections}


def _state(conn) -> dict:
    return conn.db.build_state.find_one({"_id": "ledger"})


def _make_old(conn) -> None:
    """The stored results as the version before the totals left them."""
    conn.db.ledger_entries.update_many({}, {"$unset": dict.fromkeys(_NEW_ENTRY_FIELDS, "")})
    conn.db.month_summaries.update_many({}, {"$set": {
        "days_left": 3, "days_total": 31, "cycle_open": True, "cash_in_hand": Decimal128("1.00"),
        "built_for": datetime(2026, 1, 20),
    }})
    conn.db.month_totals.delete_many({})
    conn.db.account_totals.delete_many({})
    conn.db.build_state.update_one({"_id": "ledger"}, {"$unset": {"shape": "", "saved_at": ""}})


def test_a_rebuild_saves_the_shape_and_the_time(store_conn):
    _seed(store_conn)
    rebuild(store_conn, today=_DAY)
    state = _state(store_conn)
    assert state.get("shape") == 2
    assert isinstance(state.get("saved_at"), datetime)


def test_a_rebuild_on_another_day_writes_nothing(store_conn):
    _seed(store_conn)
    rebuild(store_conn, today=_DAY)
    before, state = _dump(store_conn, *_RESULTS), _state(store_conn)
    rebuild(store_conn, today=_LATER)
    assert _state(store_conn)["version"] == state["version"]
    assert _dump(store_conn, *_RESULTS) == before
    assert isinstance(state.get("saved_at"), datetime)
    assert _state(store_conn).get("saved_at") == state["saved_at"]


def test_a_transfer_and_a_cash_edit_are_written_once(store_conn):
    """Their times come with microseconds or a time zone; the stored ones must still compare equal."""
    _seed(store_conn)
    rebuild(store_conn, today=_DAY)
    before, state = _dump(store_conn, *_RESULTS), _state(store_conn)
    entries = before["ledger_entries"]
    assert {i: entries[i].get("time") for i in ("transfer:tr1|0", "cash-edit:c1|0")} == {
        "transfer:tr1|0": datetime(2026, 1, 12, 13, 30, 45, 123000),
        "cash-edit:c1|0": datetime(2026, 1, 13, 9, 15, 0, 987000),
    }
    rebuild(store_conn, today=_DAY)
    assert _state(store_conn) == state
    assert _dump(store_conn, *_RESULTS) == before


def test_an_old_database_is_brought_to_the_new_shape_and_the_sources_stay(store_conn):
    _seed(store_conn)
    rebuild(store_conn, today=_DAY)
    fresh, version = _dump(store_conn, *_RESULTS), _state(store_conn)["version"]
    _make_old(store_conn)
    sources = [c for c in mongo.COLLECTIONS if c not in (*_RESULTS, "build_state")]

    def source_bytes():
        return {c: {i: bson.encode(d) for i, d in docs.items()} for c, docs in _dump(store_conn, *sources).items()}

    before = source_bytes()
    rebuild(store_conn, today=_LATER)
    state = _state(store_conn)
    assert state.get("shape") == 2
    assert isinstance(state.get("saved_at"), datetime)
    assert state["version"] == version + 1
    assert {frozenset(d) for d in store_conn.db.month_summaries.find()} == {frozenset({
        "_id", "budget_month", "currency", "income", "total_actual", "cycle_start", "cycle_end",
    })}
    entry = store_conn.db.ledger_entries.find_one({"_id": "t1|0"})
    assert {f: entry.get(f) for f in _NEW_ENTRY_FIELDS} == {
        "description": "bus", "comment": "ride", "time": datetime(2026, 1, 5, 12, 0), "mcc": 4111, "whole_row": True,
        "ruling_owner": None,
    }
    assert store_conn.db.month_totals.count_documents({}) == 1
    assert sorted(d["_id"] for d in store_conn.db.account_totals.find()) == ["alice", "cash", "fund"]
    assert _dump(store_conn, *_RESULTS) == fresh
    assert source_bytes() == before


def test_a_name_edit_on_an_old_database_leaves_the_shape_missing(store_conn):
    """Only a save of the results may claim the shape: a name edit moves the version alone."""
    _seed(store_conn)
    rebuild(store_conn, today=_DAY)
    _make_old(store_conn)
    version = _state(store_conn)["version"]
    store.rename_category(store_conn, "food", "meals")
    state = _state(store_conn)
    assert state["version"] == version + 1
    assert "shape" not in state and "saved_at" not in state


def test_a_refused_build_leaves_all_four_collections(store_conn):
    _seed(store_conn)
    rebuild(store_conn, today=_DAY)
    before, state = _dump(store_conn, *_RESULTS), _state(store_conn)
    assert [c for c in _RESULTS if not before[c]] == []
    insert_row(store_conn, "rulings", {
        "id": "bad", "transaction_id": "t1", "kind": "category", "payload": {"category": "nope"},
        "created_by": "operator", "created_at": datetime(2026, 1, 1),
    })
    with pytest.raises(BuildRefused):
        rebuild(store_conn, today=_LATER)
    assert _dump(store_conn, *_RESULTS) == before
    assert _state(store_conn) == state


@pytest.mark.parametrize(("name", "key"), [
    ("ledger_entries_status_month_idx", [("status", 1), ("budget_month", 1)]),
    ("ledger_entries_transaction_id_idx", [("transaction_id", 1)]),
])
def test_migrate_creates_the_indexes_of_the_entry_lookups(store_conn, store_url, name, key):
    mongo.migrate(store_url)
    indexes = wait_for_indexes(store_conn.db.ledger_entries, {name})
    assert indexes.get(name, {}).get("key") == key


@pytest.mark.parametrize("collection", ["month_totals", "account_totals"])
def test_the_total_collections_are_store_collections(collection):
    assert collection in mongo.COLLECTIONS
