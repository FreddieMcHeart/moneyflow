"""The ledger write and read on both backends: same rows in, same rows out."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from bson.decimal128 import Decimal128
from pymongo.collection import Collection

from moneyflow.core.model import LedgerEntry
from moneyflow.core.reports import MonthSummary
from moneyflow.storage import db, mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import account, owner, tx

TODAY = date(2026, 1, 31)
REFUSED = (psycopg.errors.IntegrityError, StoreRefused)


def entry(tid: str, part: int = 0, amount: str = "-10.00", **fields) -> LedgerEntry:
    base = LedgerEntry(
        tid, part, date(2026, 1, 1), "acc1", "food", None, Decimal(amount), "UAH", "kept", None, "rule:r1",
        "expense", None, "2026-01", None, None, None,
    )
    return replace(base, **fields)


def summary(month: str = "2026-01") -> MonthSummary:
    return MonthSummary(
        month, date(2026, 1, 1), date(2026, 1, 31), False, 31, 0,
        {"UAH": Decimal("100.00"), "USD": Decimal("5.00")}, {"UAH": Decimal("-10.00")}, Decimal("90.00"),
    )


def seed(connection, transaction_ids, categories=("food",)) -> None:
    """The rows the ledger refers to: one account, the given transactions and categories."""
    if isinstance(connection, mongo.MongoStore):
        connection.db.accounts.insert_one({"_id": "acc1"})
        connection.db.transactions.insert_many([{"_id": t} for t in transaction_ids])
        connection.db.categories.insert_many([{"_id": c, "name": c} for c in categories])
        return
    db.replace_imported(
        connection, owners=(owner(),), accounts=(account(),), transactions=tuple(tx(t) for t in transaction_ids),
        rules=(), rulings=(), categories=categories, people=(), fx_rates=(), category_colours={},
    )


def save(connection, ledger, summaries=()) -> None:
    store.save_ledger(connection, ledger, summaries=summaries, built_for=TODAY)


def test_round_trip(store_conn):
    seed(store_conn, ["t1", "t2", "t3"])
    ledger = (entry("t1"), entry("t2", 0, "-5.50", subcategory="cafe"), entry("t2", 1, "-4.50"), entry("t3", 0, "7.00", direction="income"))
    save(store_conn, ledger, (summary(),))
    assert store.load_ledger(store_conn) == ledger


def test_nullable_fields_round_trip(store_conn):
    seed(store_conn, ["t1"])
    bare = entry("t1", category=None, budget_month=None, rate=None, rate_kind=None)
    save(store_conn, (bare,))
    assert store.load_ledger(store_conn) == (bare,)


def test_second_save_replaces_the_first(store_conn):
    seed(store_conn, ["t1", "t2"])
    save(store_conn, (entry("t1"), entry("t2")), (summary("2026-01"),))
    second = (entry("t2", amount="-3.00"),)
    save(store_conn, second, (summary("2026-02"),))
    assert store.load_ledger(store_conn) == second


def test_refused_save_keeps_the_previous_ledger(store_conn):
    seed(store_conn, ["t1"])
    first = (entry("t1"),)
    save(store_conn, first, (summary(),))
    with pytest.raises(REFUSED):
        save(store_conn, (entry("t1", amount="-1.00"), entry("t1", 1, account_id="nobody")))
    assert store.load_ledger(store_conn) == first


def test_save_ledger_2000_entries(store_conn):
    ids = [f"t{i:04d}" for i in range(2000)]
    seed(store_conn, ids)
    ledger = tuple(entry(t, amount=f"-{i % 97}.{i % 100:02d}") for i, t in enumerate(ids))
    save(store_conn, ledger, (summary(),))
    assert store.load_ledger(store_conn) == ledger


def test_failure_after_the_entries_were_replaced_keeps_both_collections(mongo_conn, monkeypatch):
    seed(mongo_conn, ["t1", "t2"])
    first = (entry("t1"),)
    save(mongo_conn, first, (summary("2026-01"),))
    summaries_before = list(mongo_conn.db.month_summaries.find().sort("_id"))
    real = Collection.insert_many

    def failing(self, docs, *args, **kwargs):
        if self.name == "month_summaries":
            raise RuntimeError("write failed after ledger_entries was replaced")
        return real(self, docs, *args, **kwargs)

    monkeypatch.setattr(Collection, "insert_many", failing)
    with pytest.raises(RuntimeError):
        save(mongo_conn, (entry("t2", amount="-3.00"),), (summary("2026-02"),))
    monkeypatch.undo()
    assert store.load_ledger(mongo_conn) == first
    assert list(mongo_conn.db.month_summaries.find().sort("_id")) == summaries_before


def test_mixed_case_ids_load_as_the_same_rows_on_both_backends(store_conn):
    ids = ["B1", "a1", "a_2", "A2"]
    seed(store_conn, ids)
    ledger = tuple(entry(t) for t in ids)
    save(store_conn, ledger)
    key = lambda e: (e.transaction_id, e.part)  # noqa: E731
    assert sorted(store.load_ledger(store_conn), key=key) == sorted(ledger, key=key)


def _indexes(connection) -> dict[str, list[str]]:
    return {c: sorted(connection.db[c].index_information()) for c in mongo.COLLECTIONS}


def test_migrate_twice_changes_nothing(mongo_db_url, mongo_conn):
    expected = {
        "plan_lines": {"plan_lines_key", "plan_lines_category_idx"}, "accounts": {"accounts_owner_idx"},
        "transactions": {"transactions_account_id_idx", "transactions_date_idx"},
        "rulings": {"rulings_transaction_id_idx"},
        "ledger_entries": {"ledger_entries_account_id_idx", "ledger_entries_category_idx"},
    }
    mongo.migrate(mongo_db_url)
    first = _indexes(mongo_conn)
    mongo.migrate(mongo_db_url)
    assert _indexes(mongo_conn) == first
    for collection, names in expected.items():
        assert names <= set(first[collection]), collection


def _floats(value) -> list:
    if isinstance(value, float):
        return [value]
    if isinstance(value, dict):
        return [f for v in value.values() for f in _floats(v)]
    if isinstance(value, list):
        return [f for v in value for f in _floats(v)]
    return []


def test_no_float_in_any_stored_document(mongo_conn):
    seed(mongo_conn, ["t1"])
    save(mongo_conn, (entry("t1", rate=Decimal("39.1234"), rate_kind="sell", amount_uah=Decimal("-391.23")),), (summary(),))
    docs = [d for c in mongo.COLLECTIONS for d in mongo_conn.db[c].find()]
    assert len(docs) >= 5
    assert not [f for d in docs for f in _floats(d)]
    stored = mongo_conn.db.ledger_entries.find_one()
    assert isinstance(stored["amount"], Decimal128) and isinstance(stored["rate"], Decimal128)


def test_mongo_stores_the_colour_on_the_category_document_and_null_when_it_has_none(mongo_conn):
    store.replace_imported(
        mongo_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"),
        people=(), fx_rates=(), category_colours={"Food": "#e8a87c"},
    )
    assert mongo_conn.db.categories.find_one({"_id": "Food"}).get("colour", "missing") == "#e8a87c"
    assert mongo_conn.db.categories.find_one({"_id": "Rent"}).get("colour", "missing") is None
    assert mongo.load_category_colours(mongo_conn) == {"Food": "#e8a87c"}



def test_mongo_set_category_colour_leaves_the_import_record_as_it_was(mongo_conn):
    store.replace_imported(
        mongo_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food",),
        people=(), fx_rates=(), category_colours={"Food": "#e8a87c"},
    )
    before = mongo_conn.db.categories.find_one({"_id": "Food"})
    mongo.set_category_colour(mongo_conn, "Food", "#112233")
    after = mongo_conn.db.categories.find_one({"_id": "Food"})
    assert after["colour"] == "#112233"
    assert {k: v for k, v in after.items() if k != "colour"} == {k: v for k, v in before.items() if k != "colour"}


def test_mongo_set_category_colour_for_an_unknown_name_raises_key_error(mongo_conn):
    with pytest.raises(KeyError):
        mongo.set_category_colour(mongo_conn, "Ghost", "#112233")
    assert mongo_conn.db.categories.count_documents({}) == 0


def test_mongo_reimport_keeps_a_saved_colour_and_fills_a_null_one(mongo_conn):
    def run(colours):
        store.replace_imported(
            mongo_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"),
            people=(), fx_rates=(), category_colours=colours,
        )

    run({"Food": "#e8a87c"})
    mongo.set_category_colour(mongo_conn, "Food", "#112233")
    run({"Food": "#9ccc9c", "Rent": "#8fb8de"})
    assert mongo.load_category_colours(mongo_conn) == {"Food": "#112233", "Rent": "#8fb8de"}
    assert mongo_conn.db.categories.find_one({"_id": "Food"})["colour"] == "#112233"
