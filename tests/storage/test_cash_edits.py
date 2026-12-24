"""MF-44/T1: the cash_edits collection, its checks, load_inputs, names and import. Synthetic data only."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.model import CashEdit
from moneyflow.core.names import InUse
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.conftest import wait_for_indexes
from tests.in_transaction import in_transaction
from tests.core._builders import TODAY, account, owner
from tests.seed_ledger import seed_ledger
from tests.services.test_transfers import seed
from tests.storage.test_mongo_ledger import entry

D = Decimal


def make(id="c1", kind="spending", **over) -> CashEdit:
    spending = kind == "spending"
    base = CashEdit(
        id=id, date=date(2026, 1, 20), time=datetime(2026, 1, 20, 14, 30), kind=kind,
        difference=D("300.00") if kind == "income" else D("-300.00"), counted=D("700.00"),
        category={"spending": "Food", "income": "Food", "correction": None}[kind],
        subcategory="Cafe" if spending else None, created_at=datetime(2026, 1, 20, 14, 30))
    return replace(base, **over)


@pytest.fixture
def seeded(store_conn):
    seed(store_conn, build=False)
    return store_conn


def _loaded(conn):
    return store.load_inputs(conn, today=TODAY).cash_edits


@pytest.mark.parametrize("kind", ["spending", "income", "correction"])
def test_a_stored_cash_edit_round_trips_through_load_inputs(seeded, kind):
    in_transaction(seeded, store.insert_cash_edit, make(kind=kind))
    assert _loaded(seeded) == (make(kind=kind),)


def test_created_by_is_the_operator(seeded):
    in_transaction(seeded, store.insert_cash_edit, make())
    doc = seeded.db.cash_edits.find_one({"_id": "c1"})
    assert doc is not None and doc["created_by"] == "operator"


def test_load_inputs_sorts_cash_edits_by_id(seeded):
    for edit_id in ("c3", "c1", "c2"):
        in_transaction(seeded, store.insert_cash_edit, make(edit_id))
    assert [e.id for e in _loaded(seeded)] == ["c1", "c2", "c3"]


def test_delete_cash_edit_removes_exactly_that_one(seeded):
    in_transaction(seeded, store.insert_cash_edit, make("c1"))
    in_transaction(seeded, store.insert_cash_edit, make("c2"))
    in_transaction(seeded, store.delete_cash_edit, "c1")
    assert [e.id for e in _loaded(seeded)] == ["c2"]


def _refused(conn, constraint, edit):
    with pytest.raises(StoreRefused) as refusal:
        in_transaction(conn, store.insert_cash_edit, edit)
    assert refusal.value.constraint == constraint
    assert conn.db.cash_edits.count_documents({}) == 0


@pytest.mark.parametrize("constraint,edit", [
    ("cash_edits_kind_check", replace(make(), kind="gift")),
    ("cash_edits_difference_check", make(difference=D("0.00"))),
    ("cash_edits_counted_check", make(counted=D("-0.01"))),
    ("cash_edits_category_check", make(category=None, subcategory=None)),
    ("cash_edits_category_check", make(kind="income", category=None)),
    ("cash_edits_category_check", make(kind="correction", category="Food")),
    ("cash_edits_category_check", make(kind="correction", subcategory="Cafe")),
    ("cash_edits_category_fkey", make(category="Ghost")),
], ids=["kind", "difference", "counted", "spending-no-category", "income-no-category", "correction-category",
        "correction-subcategory", "fkey"])
def test_a_bad_cash_edit_is_refused_by_name(seeded, constraint, edit):
    _refused(seeded, constraint, edit)


@pytest.mark.parametrize("field", ["date", "time", "kind", "difference", "counted", "created_at"])
def test_not_null_fields_are_refused(seeded, field):
    _refused(seeded, f"cash_edits_{field}_not_null", replace(make(), **{field: None}))


def test_migrate_creates_the_date_index(mongo_db_url, mongo_conn):
    mongo.migrate(mongo_db_url)
    assert "cash_edits_date_idx" in wait_for_indexes(mongo_conn.db.cash_edits, {"cash_edits_date_idx"})


def test_the_ledger_foreign_key_accepts_a_cash_edit_id(seeded):
    in_transaction(seeded, store.insert_cash_edit, make("c1"))
    row = entry("cash-edit:c1", account_id="cash", category="Food", subcategory="Cafe", amount="-300.00")
    try:
        seed_ledger(seeded, (row,), summaries=())
    except StoreRefused as exc:
        pytest.fail(f"refused: {exc}")
    assert store.load_ledger(seeded) == (row,)


def test_renaming_a_category_moves_the_cash_edit(seeded):
    in_transaction(seeded, store.insert_cash_edit, make())
    assert _loaded(seeded) == (make(),)
    mongo.rename_category(seeded, "Food", "Meals")
    assert _loaded(seeded) == (make(category="Meals"),)


def test_renaming_a_subcategory_only_a_cash_edit_uses_moves_the_cash_edit(seeded):
    in_transaction(seeded, store.insert_cash_edit, make())
    assert _loaded(seeded) == (make(),)
    mongo.rename_subcategory(seeded, "Food", "Cafe", "Coffee")
    assert _loaded(seeded) == (make(subcategory="Coffee"),)


@pytest.mark.parametrize("remove", [("remove_category", "Food"), ("remove_subcategory", "Food", "Cafe")],
                         ids=["category", "subcategory"])
def test_removing_a_name_a_cash_edit_uses_is_refused(seeded, remove):
    mongo.add_subcategory(seeded, "Food", "Cafe")
    in_transaction(seeded, store.insert_cash_edit, make())
    name, *args = remove
    with pytest.raises(InUse) as refusal:
        getattr(mongo, name)(seeded, *args)
    assert "1 cash edits" in refusal.value.detail


def _reimport(conn, categories):
    accounts = tuple(a for a in store.load_inputs(conn, today=TODAY).accounts if a.kind in ("bank", "cash"))
    accounts = accounts or (account("acc1"),)
    store.replace_imported(
        conn, owners=(owner(),), accounts=accounts, transactions=(), rules=(), rulings=(), categories=categories,
        fx_rates=(), category_colours={})


def test_an_import_leaves_cash_edits_in_place(seeded):
    in_transaction(seeded, store.insert_cash_edit, make())
    _reimport(seeded, ("Debts", "Food"))
    assert _loaded(seeded) == (make(),)


def test_an_import_cannot_drop_a_category_a_cash_edit_uses(seeded):
    in_transaction(seeded, store.insert_cash_edit, make())
    with pytest.raises(StoreRefused) as refusal:
        _reimport(seeded, ("Debts",))
    assert refusal.value.constraint == "cash_edits_category_fkey"
