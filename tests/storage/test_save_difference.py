"""Saving the difference under a version: only what changed is written, and a moved version writes nothing."""

from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128
from pymongo.collection import Collection
from pymongo.errors import OperationFailure

from moneyflow.core.model import CashEdit, Transfer
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.conftest import is_firestore
from tests.core._builders import TODAY, account, inputs, tx
from tests.services.test_rebuild import _seed
from tests.storage.test_mongo_ledger import entry, seed, summary

_WRITES = (
    "insert_one", "insert_many", "replace_one", "update_one", "update_many", "delete_one", "delete_many", "bulk_write",
    "find_one_and_update", "find_one_and_replace", "find_one_and_delete",
)


@pytest.fixture(autouse=True)
def _no_version(store_conn):
    """Each test starts on a database that was never saved to."""
    store_conn.db.build_state.delete_many({})


def _record_writes(monkeypatch) -> list[tuple]:
    """Every write call from here on, as (collection, method, the _id or ids it names)."""
    calls: list[tuple] = []

    def recording(name, real):
        def method(self, first, *args, **kwargs):
            if name == "insert_many":
                first = list(first)
                ids = [d.get("_id") for d in first]
            else:
                ids = first.get("_id") if isinstance(first, dict) else None
            calls.append((self.name, name, ids))
            return real(self, first, *args, **kwargs)

        return method

    for name in _WRITES:
        monkeypatch.setattr(Collection, name, recording(name, getattr(Collection, name)))
    return calls


def _derive(ledger, summaries=()):
    stored_inputs = inputs(
        transactions=(tx("t1"), tx("t2"), tx("t3")), accounts=(account(),), categories=frozenset({"food"})
    )
    return store.result_documents(ledger, summaries=summaries, inputs=stored_inputs)


def _save(conn, version: int, ledger, summaries=(), write=lambda session: None):
    return store.save(
        conn, version=version, write=write, stored=store.load_results(conn), derived=_derive(ledger, summaries)
    )


def _mark(conn, mark: str):
    """A stand-in for an input change: one document written in the transaction of the save."""

    def write(session):
        conn.db.rulings.insert_one({"_id": mark}, session=session)
        return mark

    return write


def _marks(conn) -> list[str]:
    return sorted(d["_id"] for d in conn.db.rulings.find())


def _amounts(conn) -> dict[str, Decimal128]:
    return {d["_id"]: d["amount"] for d in conn.db.ledger_entries.find()}


def test_no_difference_rebuild_writes_nothing(store_conn, monkeypatch):
    _seed(store_conn)
    ledger = rebuild(store_conn, today=TODAY)
    assert store.load_ledger(store_conn) == ledger
    version = store.load_version(store_conn)
    calls = _record_writes(monkeypatch)
    rebuild(store_conn, today=TODAY)
    assert calls == []
    assert store.load_version(store_conn) == version


def test_one_changed_entry_is_the_only_entry_written(store_conn, monkeypatch):
    seed(store_conn, ["t1", "t2", "t3"])
    _save(store_conn, 0, (entry("t1"), entry("t2"), entry("t3")), (summary(),))
    calls = _record_writes(monkeypatch)
    _save(store_conn, 1, (entry("t1"), entry("t2", amount="-3.00"), entry("t3")), (summary(),))
    assert _amounts(store_conn) == {
        "t1|0": Decimal128("-10.00"), "t2|0": Decimal128("-3.00"), "t3|0": Decimal128("-10.00"),
    }
    assert [c for c in calls if c[0] != "build_state"] == [
        ("ledger_entries", "replace_one", "t2|0"), ("month_totals", "replace_one", "2026-01"),
    ]


def test_a_new_and_a_gone_entry(store_conn, monkeypatch):
    seed(store_conn, ["t1", "t2", "t3"])
    _save(store_conn, 0, (entry("t1"), entry("t2")), (summary(),))
    kept = store_conn.db.ledger_entries.find_one({"_id": "t1|0"})
    calls = _record_writes(monkeypatch)
    _save(store_conn, 1, (entry("t1"), entry("t3", amount="-7.00")), (summary(),))
    assert _amounts(store_conn) == {"t1|0": Decimal128("-10.00"), "t3|0": Decimal128("-7.00")}
    assert store_conn.db.ledger_entries.find_one({"_id": "t1|0"}) == kept
    assert sorted(c for c in calls if c[0] != "build_state") == [
        ("ledger_entries", "delete_one", "t2|0"), ("ledger_entries", "insert_many", ["t3|0"]),
        ("month_totals", "replace_one", "2026-01"),
    ]


def test_save_moves_the_version_by_one(store_conn):
    seed(store_conn, ["t1"])
    assert store.load_version(store_conn) == 0
    assert _save(store_conn, 0, (entry("t1"),), write=_mark(store_conn, "first")) == "first"
    assert list(store_conn.db.build_state.find({}, {"version": 1})) == [{"_id": "ledger", "version": 1}]
    assert store.load_version(store_conn) == 1
    _save(store_conn, 1, (entry("t1", amount="-3.00"),))
    assert list(store_conn.db.build_state.find({}, {"version": 1})) == [{"_id": "ledger", "version": 2}]
    assert store.load_version(store_conn) == 2


def test_a_moved_version_writes_nothing(store_conn):
    seed(store_conn, ["t1", "t2"])
    _save(store_conn, 0, (entry("t1"),), (summary("2026-01"),), write=_mark(store_conn, "first"))
    with pytest.raises(store.VersionMoved):
        _save(store_conn, 0, (entry("t2", amount="-3.00"),), (summary("2026-02"),), write=_mark(store_conn, "second"))
    assert _marks(store_conn) == ["first"]
    assert _amounts(store_conn) == {"t1|0": Decimal128("-10.00")}
    assert sorted(d["_id"] for d in store_conn.db.month_summaries.find()) == ["2026-01|UAH", "2026-01|USD"]
    assert store.load_version(store_conn) == 1


def _the_first_commit_wins(conn) -> None:
    """The write conflict on Firestore: the first transaction to commit wins, not the first to write."""
    other_version = {"_id": "ledger", "version": 7}

    def overtaken(session):
        _mark(conn, "mine")(session)
        with conn.client.start_session() as other, other.start_transaction():
            conn.db.build_state.replace_one({"_id": "ledger"}, other_version, session=other)

    with pytest.raises(store.VersionMoved):
        _save(conn, 1, (entry("t1"),), write=overtaken)
    assert _marks(conn) == []
    assert _amounts(conn) == {}
    assert list(conn.db.build_state.find()) == [other_version]

    with conn.client.start_session() as other:
        other.start_transaction()
        conn.db.build_state.replace_one({"_id": "ledger"}, {"_id": "ledger", "version": 20}, session=other)
        _save(conn, 7, (entry("t1"),), write=_mark(conn, "mine"))
        with pytest.raises(OperationFailure) as refused:
            other.commit_transaction()
    assert refused.value.has_error_label("TransientTransactionError")
    assert _marks(conn) == ["mine"]
    assert _amounts(conn) == {"t1|0": Decimal128("-10.00")}
    assert store.load_version(conn) == 8


def test_a_write_conflict_is_version_moved(store_conn, store_url):
    seed(store_conn, ["t1"])
    store_conn.db.build_state.insert_one({"_id": "ledger", "version": 1})
    if is_firestore(store_url):
        _the_first_commit_wins(store_conn)
        return
    with store_conn.client.start_session() as other, other.start_transaction():
        store_conn.db.build_state.update_one({"_id": "ledger"}, {"$set": {"version": 2}}, session=other)
        with pytest.raises(store.VersionMoved):
            _save(store_conn, 1, (entry("t1"),), write=_mark(store_conn, "mine"))
        other.abort_transaction()
    assert _marks(store_conn) == []
    assert _amounts(store_conn) == {}
    assert list(store_conn.db.build_state.find()) == [{"_id": "ledger", "version": 1}]


def test_a_failure_in_the_difference_rolls_back_the_input_too(store_conn, monkeypatch):
    seed(store_conn, ["t1", "t2"])
    _save(store_conn, 0, (entry("t1"),), (summary("2026-01"),))
    real = Collection.insert_many

    def failing(self, docs, *args, **kwargs):
        if self.name == "month_summaries":
            raise RuntimeError("write failed after the input and the entries")
        return real(self, docs, *args, **kwargs)

    monkeypatch.setattr(Collection, "insert_many", failing)
    with pytest.raises(RuntimeError):
        _save(store_conn, 1, (entry("t2", amount="-3.00"),), (summary("2026-02"),), write=_mark(store_conn, "lost"))
    monkeypatch.undo()
    assert _marks(store_conn) == []
    assert _amounts(store_conn) == {"t1|0": Decimal128("-10.00")}
    assert sorted(d["_id"] for d in store_conn.db.month_summaries.find()) == ["2026-01|UAH", "2026-01|USD"]
    assert store.load_version(store_conn) == 1


def test_references_of_inputs_name_minted_rows():
    day, at = date(2026, 1, 2), datetime.combine(date(2026, 1, 2), time(12))
    built_from = inputs(transactions=(tx("x1"),))
    built_from = replace(
        built_from,
        transfers=(Transfer("t1", day, at, "acc1", "acc2", Decimal("5.00"), "UAH", None, at),),
        cash_edits=(CashEdit("c1", day, at, "correction", Decimal("1.00"), Decimal("2.00"), None, None, at),),
    )
    assert store.references(built_from) == {
        "transaction_ids": {"x1", "transfer:t1", "cash-edit:c1"},
        "account_ids": {"acc1"},
        "categories": {"food", "misc"},
    }
