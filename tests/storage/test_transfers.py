"""MF-36/T2 spec section 5, Model and store: the transfers collection, its checks, load_inputs, the ledger foreign key."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.model import Transfer
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.in_transaction import in_transaction
from tests.core._builders import TODAY
from tests.seed_ledger import seed_ledger
from tests.services.test_transfers import seed
from tests.storage.test_mongo_ledger import entry


def make(id="t1", **over) -> Transfer:
    base = Transfer(
        id=id, date=date(2026, 1, 20), time=datetime(2026, 1, 20, 14, 30), from_account="alice", to_account="cash",
        amount=Decimal("200.00"), currency="UAH", note="back", created_at=datetime(2026, 1, 20, 14, 30))
    return replace(base, **over)


@pytest.fixture
def seeded(store_conn):
    seed(store_conn, build=False)
    return store_conn


def _loaded(conn):
    return store.load_inputs(conn, today=TODAY).transfers


def test_a_stored_transfer_round_trips_through_load_inputs(seeded):
    in_transaction(seeded, store.insert_transfer, make("t1"))
    assert _loaded(seeded) == (make("t1"),)


def test_a_transfer_without_a_note_round_trips(seeded):
    in_transaction(seeded, store.insert_transfer, make("t1", note=None))
    assert _loaded(seeded) == (make("t1", note=None),)


def test_load_inputs_sorts_transfers_by_id(seeded):
    for tid in ("t3", "t1", "t2"):
        in_transaction(seeded, store.insert_transfer, make(tid))
    assert [t.id for t in _loaded(seeded)] == ["t1", "t2", "t3"]


def test_delete_transfer_removes_exactly_that_one(seeded):
    in_transaction(seeded, store.insert_transfer, make("t1"))
    in_transaction(seeded, store.insert_transfer, make("t2"))
    in_transaction(seeded, store.delete_transfer, "t1")
    assert [t.id for t in _loaded(seeded)] == ["t2"]


def _refused(conn, constraint, transfer):
    with pytest.raises(StoreRefused) as refusal:
        in_transaction(conn, store.insert_transfer, transfer)
    assert refusal.value.constraint == constraint
    assert _loaded(conn) == ()


@pytest.mark.parametrize("amount", ["0", "0.00", "-1.00"])
def test_amount_must_be_positive(seeded, amount):
    _refused(seeded, "transfers_amount_check", make(amount=Decimal(amount)))


def test_currency_must_be_three_capitals(seeded):
    _refused(seeded, "transfers_currency_check", make(currency="usd"))


def test_from_account_must_exist(seeded):
    _refused(seeded, "transfers_from_account_fkey", make(from_account="ghost"))


def test_to_account_must_exist(seeded):
    _refused(seeded, "transfers_to_account_fkey", make(to_account="ghost"))


@pytest.mark.parametrize("field", ["date", "time", "from_account", "to_account", "amount", "currency", "created_at"])
def test_every_field_but_the_note_is_not_null(seeded, field):
    _refused(seeded, f"transfers_{field}_not_null", make(**{field: None}))


def test_created_by_is_the_operator(seeded):
    in_transaction(seeded, store.insert_transfer, make("t1"))
    assert seeded.db.transfers.find_one({"_id": "t1"})["created_by"] == "operator"


def test_a_repeated_id_is_refused(seeded):
    in_transaction(seeded, store.insert_transfer, make("t1"))
    with pytest.raises(Exception):
        in_transaction(seeded, store.insert_transfer, make("t1", amount=Decimal("5.00")))
    assert _loaded(seeded) == (make("t1"),)


def test_the_ledger_foreign_key_accepts_a_transfer_id(seeded):
    in_transaction(seeded, store.insert_transfer, make("t1"))
    row = entry("transfer:t1", account_id="cash", category="Debts", subcategory="Alice", amount="200.00", direction="reimbursement")
    seed_ledger(seeded, (row,), summaries=())
    assert store.load_ledger(seeded) == (row,)


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_a_transfer_in_another_currency_is_stored(seeded):
    try:
        in_transaction(seeded, store.insert_transfer, make(currency="EUR"))
    except StoreRefused as refusal:
        pytest.fail(f"the store refused a EUR transfer: {refusal}")
    assert [t.currency for t in _loaded(seeded)] == ["EUR"]
