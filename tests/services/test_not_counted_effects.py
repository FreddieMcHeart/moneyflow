"""What a mark and its undo change (MF-48/T1, spec section 3, AC4). Mock data only."""

from datetime import datetime
from decimal import Decimal as D

import pytest

from moneyflow.services import category_edit, not_counted, queries
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import TODAY
from tests.services.not_counted_seed import documents, entry_of, marks, seed

ROWS = pytest.mark.parametrize(
    ("transaction_id", "amount"), [("t2", D("-22.00")), ("t5", D("-55.00")), ("t1", D("-11.00"))],
    ids=["rule", "category-ruling", "unresolved"])


@pytest.fixture
def seeded(store_conn):
    seed(store_conn)
    return store_conn


def _summary(conn):
    return queries.month_summary(conn, "2026-01", today=TODAY)


def _changes(conn):
    return list(conn.db.ruling_changes.find({}, {"_id": 0, "created_at": 0}).sort("seq", 1))


@ROWS
def test_a_mark_moves_the_month_by_the_amount_survives_a_rebuild_and_undoes_to_the_start(seeded, transaction_id, amount):
    first = documents(seeded, *store.RESULTS)
    categories = [d for d in seeded.db.rulings.find({"kind": "category"}).sort("_id", 1)]
    total = _summary(seeded).total_actual["UAH"]

    not_counted.leave_out(seeded, transaction_id, "mine", today=TODAY)
    marked = entry_of(seeded, transaction_id)
    assert (marked.status, marked.reason, marked.category) == ("excluded", "not-counted", None)
    assert _summary(seeded).total_actual["UAH"] == total - amount

    rebuild(seeded, today=TODAY)
    assert entry_of(seeded, transaction_id).status == "excluded"
    assert _summary(seeded).total_actual["UAH"] == total - amount

    not_counted.count_again(seeded, transaction_id, today=TODAY)
    assert marks(seeded) == []
    assert documents(seeded, *store.RESULTS) == first
    assert [d for d in seeded.db.rulings.find({"kind": "category"}).sort("_id", 1)] == categories


def test_an_income_row_leaves_the_months_income(seeded):
    before = _summary(seeded).income["UAH"]
    not_counted.leave_out(seeded, "inc1", "a loan back", today=TODAY)
    assert _summary(seeded).income["UAH"] == before - D("66.00")


def test_the_stored_ruling_is_the_operators_mark(seeded):
    not_counted.leave_out(seeded, "t2", "bought for a friend", today=TODAY)
    assert len(marks(seeded)) == 1
    [row] = marks(seeded)
    assert isinstance(row.pop("created_at"), datetime)
    assert row == {
        "id": "exclude:operator:t2", "transaction_id": "t2", "kind": "exclude",
        "payload": {"reason": "not-counted", "note": "bought for a friend"}, "created_by": "operator"}


def test_a_mark_and_its_undo_are_each_one_change(seeded):
    not_counted.leave_out(seeded, "t2", "mine", today=TODAY)
    mark = {
        "seq": 1, "transaction_id": "t2", "source": "app", "who": "command line",
        "old": {"category": "food", "subcategory": "cafe", "decided_by": "rule:r1"},
        "new": {"not_counted": True, "note": "mine"}}
    assert _changes(seeded) == [mark]
    not_counted.count_again(seeded, "t2", today=TODAY)
    undo = {"seq": 2, "transaction_id": "t2", "source": "app", "who": "command line",
            "old": {"not_counted": True, "note": "mine"}, "new": None}
    assert _changes(seeded) == [mark, undo]


def test_a_marked_row_takes_no_category_edit(seeded):
    not_counted.leave_out(seeded, "t2", "mine", today=TODAY)
    with pytest.raises(store.NotCategorizable):
        category_edit.set_category(seeded, "t2", "misc", None, today=TODAY)
