"""The `changes` collection: one document for every change, with the person, in the change's own transaction.

Synthetic data only. The category seed is the one of test_category_rulings: t1 unresolved, t2 food/cafe by rule r1,
t5 misc by an operator ruling.
"""

from datetime import datetime
from decimal import Decimal

import pytest
from bson import ObjectId
from bson.decimal128 import Decimal128
from pymongo.errors import OperationFailure

from moneyflow.services import category_edit
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused, check_change
from tests.core._builders import TODAY
from tests.in_transaction import in_transaction
from tests.services.test_transfers import seed as seed_accounts
from tests.storage.test_cash_edits import make as cash_edit
from tests.storage.test_category_rulings import seed_rebuildable
from tests.storage.test_transfers import make as transfer
from tests.store_rows import insert_row

OWNER = "owner@example.com"
D = Decimal
D128 = Decimal128


@pytest.fixture
def conn(mongo_conn, mongo_db_url):
    """A connection that carries a person, on the database `mongo_conn` has just emptied."""
    with store.connect(mongo_db_url, who=OWNER) as connection:
        yield connection


def _records(conn):
    return [{k: v for k, v in d.items() if k not in ("_id", "at")} for d in conn.db.changes.find().sort("_id", 1)]


def _record(action, target, old, new):
    return {"who": OWNER, "action": action, "target": target, "old": old, "new": new}


def _line(conn, month="2026-02", currency="UAH", amount="100.00", **over):
    line_id = f"{month}|Food|Cafe|{currency}"
    insert_row(conn, "plan_lines", {
        "id": line_id, "budget_month": month, "category": "Food", "subcategory": "Cafe", "currency": currency,
        "amount": D(amount), "source": "import", "handed_over": False, **over})


def _lines(conn):
    return list(conn.db.plan_lines.find().sort("_id", 1))


def _category(conn, name="food", colour=None):
    conn.db.categories.insert_one({"_id": name, "name": name, "colour": colour, "created_by": "operator"})


def _subcategory(conn, category="food", name="cafe"):
    conn.db.subcategories.insert_one(
        {"_id": f"{category}|{name}", "category": category, "name": name, "created_at": datetime(2026, 1, 1)})


# ---------------------------------------------------------------- the document and its check (decisions 2 and 3)


def test_changes_is_a_collection_of_the_store():
    assert "changes" in mongo.COLLECTIONS


def test_a_record_has_an_object_id_and_the_time_of_the_change(conn):
    _category(conn)
    before = mongo.now_ms()
    store.set_category_colour(conn, "food", "#aabbcc")
    after = mongo.now_ms()
    documents = list(conn.db.changes.find())
    assert len(documents) == 1
    assert sorted(documents[0]) == ["_id", "action", "at", "new", "old", "target", "who"]
    assert isinstance(documents[0]["_id"], ObjectId)
    assert before <= documents[0]["at"] <= after


_GOOD = {
    "at": datetime(2026, 1, 1), "who": OWNER, "action": "category.colour", "target": "food", "old": "#000000",
    "new": "#aabbcc",
}


@pytest.mark.parametrize("how", ["absent", "null"])
@pytest.mark.parametrize("field", ["at", "who", "action", "target"])
def test_a_missing_required_field_is_refused(field, how):
    doc = {k: v for k, v in _GOOD.items() if k != field}
    if how == "null":
        doc[field] = None
    with pytest.raises(StoreRefused, match=f"changes_{field}_not_null"):
        check_change(doc)


@pytest.mark.parametrize("field", ["old", "new"])
def test_old_and_new_must_be_there(field):
    with pytest.raises(StoreRefused, match=f"changes_{field}_not_null"):
        check_change({k: v for k, v in _GOOD.items() if k != field})


@pytest.mark.parametrize("field", ["old", "new"])
def test_old_and_new_may_be_null(field):
    check_change(_GOOD | {field: None})


def test_an_empty_person_is_refused():
    with pytest.raises(StoreRefused, match="changes_who_not_null"):
        check_change(_GOOD | {"who": ""})


def test_a_record_the_check_refuses_leaves_the_change_undone(mongo_conn, mongo_db_url):
    _category(mongo_conn)
    with store.connect(mongo_db_url, who="") as nobody, pytest.raises(StoreRefused, match="changes_who_not_null"):
        store.set_category_colour(nobody, "food", "#aabbcc")
    assert mongo_conn.db.categories.find_one({"_id": "food"})["colour"] is None


# ---------------------------------------------------------------- colour


def test_a_colour_is_recorded_old_and_new(conn):
    _category(conn, colour="#000000")
    store.set_category_colour(conn, "food", "#aabbcc")
    assert _records(conn) == [_record("category.colour", "food", "#000000", "#aabbcc")]


def test_the_same_colour_again_leaves_no_record(conn):
    _category(conn, colour="#aabbcc")
    store.set_category_colour(conn, "food", "#aabbcc")
    assert _records(conn) == []


def test_a_colour_for_no_category_leaves_no_record(conn):
    with pytest.raises(KeyError):
        store.set_category_colour(conn, "food", "#aabbcc")
    assert _records(conn) == []


# ---------------------------------------------------------------- plan amount (decision 5)


def test_a_new_amount_records_the_stored_old_one(conn):
    _line(conn, amount="100.00")
    store.set_plan_amount(conn, "2026-02", "Food", "Cafe", "UAH", D("250.50"))
    assert _records(conn) == [_record("plan.amount", "2026-02|Food|Cafe|UAH", D128("100.00"), D128("250.50"))]


def test_a_new_line_records_null_as_old(conn):
    store.set_plan_amount(conn, "2026-02", "Food", "Cafe", "USD", D("20.00"))
    assert _records(conn) == [_record("plan.amount", "2026-02|Food|Cafe|USD", None, D128("20.00"))]


def test_the_same_amount_again_leaves_no_record_and_the_line_becomes_the_apps(conn):
    _line(conn, amount="100.00")
    store.set_plan_amount(conn, "2026-02", "Food", "Cafe", "UAH", D("100"))
    assert _records(conn) == []
    assert [line["source"] for line in _lines(conn)] == ["app"]


# ---------------------------------------------------------------- due day (decision 6)


def test_a_day_set_forward_is_one_record_of_the_lines_that_change(conn):
    _line(conn, "2026-03", "UAH")  # no day
    _line(conn, "2026-02", "USD", due_day=15)  # has the day already
    _line(conn, "2026-02", "UAH", due_day=5)
    _line(conn, "2026-01", "UAH", due_day=3)  # before the request's month
    store.set_due_day(conn, "2026-02", "Food", "Cafe", 15, True)
    assert _records(conn) == [_record("plan.due_day", "2026-02|Food|Cafe", [
        {"month": "2026-02", "currency": "UAH", "due_day": 5},
        {"month": "2026-03", "currency": "UAH", "due_day": None},
    ], 15)]


def test_old_days_are_ordered_by_month_then_currency(conn):
    _line(conn, "2026-03", "UAH", due_day=1)
    _line(conn, "2026-02", "USD", due_day=2)
    _line(conn, "2026-02", "UAH", due_day=3)
    store.set_due_day(conn, "2026-02", "Food", "Cafe", 9, True)
    assert _records(conn) == [_record("plan.due_day", "2026-02|Food|Cafe", [
        {"month": "2026-02", "currency": "UAH", "due_day": 3},
        {"month": "2026-02", "currency": "USD", "due_day": 2},
        {"month": "2026-03", "currency": "UAH", "due_day": 1},
    ], 9)]


def test_a_cleared_day_records_only_the_lines_that_had_one(conn):
    _line(conn, "2026-02", "UAH", due_day=5)
    _line(conn, "2026-02", "USD")
    store.set_due_day(conn, "2026-02", "Food", "Cafe", None, False)
    assert _records(conn) == [_record(
        "plan.due_day", "2026-02|Food|Cafe", [{"month": "2026-02", "currency": "UAH", "due_day": 5}], None)]


def test_a_day_that_changes_no_line_leaves_no_record(conn):
    _line(conn, due_day=5)
    assert store.set_due_day(conn, "2026-02", "Food", "Cafe", 5, False) == 1
    assert _records(conn) == []


def _pay_line(conn, currency="UAH", **over):
    line_id = f"2026-02|Income|Job|{currency}"
    insert_row(conn, "plan_lines", {
        "id": line_id, "budget_month": "2026-02", "category": "Income", "subcategory": "Job", "currency": currency,
        "amount": D("1.00"), "source": "import", "handed_over": False, **over})


def _paid(day, flag):
    return {"month": "2026-02", "currency": "UAH", "due_day": day, "due_prev_month": flag}


def test_a_payout_flag_that_alone_changes_is_recorded(conn):
    _pay_line(conn, due_day=30)
    store.set_due_day(conn, "2026-02", "Income", "Job", 30, False, prev_month=True)
    assert _records(conn) == [_record(
        "plan.due_day", "2026-02|Income|Job", [_paid(30, False)], {"due_day": 30, "due_prev_month": True})]


def test_a_removed_payout_date_records_the_old_day_and_flag(conn):
    _pay_line(conn, due_day=30, due_prev_month=True)
    store.set_due_day(conn, "2026-02", "Income", "Job", None, False)
    assert _records(conn) == [_record(
        "plan.due_day", "2026-02|Income|Job", [_paid(30, True)], {"due_day": None, "due_prev_month": False})]


def test_the_same_payout_date_again_leaves_no_record(conn):
    _pay_line(conn, due_day=30, due_prev_month=True)
    assert store.set_due_day(conn, "2026-02", "Income", "Job", 30, False, prev_month=True) == 1
    assert _records(conn) == []


# ---------------------------------------------------------------- closed (decision 7)


@pytest.mark.parametrize("stored, asked", [({}, True), ({"closed": False}, True), ({"closed": True}, False)])
def test_closing_and_opening_are_recorded_as_booleans(conn, stored, asked):
    _line(conn, **stored)
    store.set_line_closed(conn, "2026-02", "Food", "Cafe", asked)
    assert _records(conn) == [_record("plan.closed", "2026-02|Food|Cafe", not asked, asked)]


@pytest.mark.parametrize("stored, asked", [({}, False), ({"closed": True}, True)])
def test_a_value_every_line_has_leaves_no_record(conn, stored, asked):
    _line(conn, currency="UAH", **stored)
    _line(conn, currency="USD", **stored)
    store.set_line_closed(conn, "2026-02", "Food", "Cafe", asked)
    assert _records(conn) == []


def test_closing_with_one_currency_open_records_old_as_open(conn):
    _line(conn, currency="UAH", closed=True)
    _line(conn, currency="USD", closed=False)
    store.set_line_closed(conn, "2026-02", "Food", "Cafe", True)
    assert _records(conn) == [_record("plan.closed", "2026-02|Food|Cafe", False, True)]


def test_opening_with_one_currency_already_open_is_still_recorded(conn):
    _line(conn, currency="UAH", closed=True)
    _line(conn, currency="USD", closed=False)
    store.set_line_closed(conn, "2026-02", "Food", "Cafe", False)
    assert _records(conn) == [_record("plan.closed", "2026-02|Food|Cafe", True, False)]


# ---------------------------------------------------------------- a transaction's category (decisions 8 and 11)


@pytest.fixture
def ruled(conn):
    seed_rebuildable(conn)
    return conn


def _set(conn, *args):
    return in_transaction(conn, store.set_category_ruling, *args)


def test_a_category_is_recorded_without_decided_by(ruled):
    _set(ruled, "t2", "misc", None)
    assert _records(ruled) == [_record(
        "transaction.category", "t2", {"category": "food", "subcategory": "cafe"},
        {"category": "misc", "subcategory": None})]


def test_a_first_category_records_null_as_old(ruled):
    _set(ruled, "t1", "food", None)
    assert _records(ruled) == [_record("transaction.category", "t1", None, {"category": "food", "subcategory": None})]


def test_an_undo_records_null_as_new(ruled):
    in_transaction(ruled, store.clear_category_ruling, "t5")
    assert _records(ruled) == [_record("transaction.category", "t5", {"category": "misc", "subcategory": None}, None)]


def test_the_category_of_the_operator_ruling_again_leaves_no_record(ruled):
    _set(ruled, "t5", "misc", None)
    assert _records(ruled) == []
    assert ruled.db.ruling_changes.count_documents({}) == 1


def test_confirming_what_a_rule_decided_is_recorded(ruled):
    _set(ruled, "t2", "food", "cafe")
    same = {"category": "food", "subcategory": "cafe"}
    assert _records(ruled) == [_record("transaction.category", "t2", same, same)]


def test_a_mark_and_its_undo_record_the_note(ruled):
    in_transaction(ruled, store.set_not_counted, "t2", "mine")
    in_transaction(ruled, store.clear_not_counted, "t2")
    assert _records(ruled) == [
        _record("transaction.not_counted", "t2", None, "mine"), _record("transaction.not_counted", "t2", "mine", None)]


def test_a_ruling_change_carries_the_person(ruled):
    made = _set(ruled, "t2", "misc", None)
    assert made.who == OWNER
    assert [d.get("who") for d in ruled.db.ruling_changes.find()] == [OWNER]
    assert [c.who for c in store.load_ruling_changes(ruled, "t2")] == [OWNER]


# ---------------------------------------------------------------- transfers and cash edits (decision 9)

_TRANSFER = {
    "_id": "t1", "id": "t1", "date": datetime(2026, 1, 20), "time": datetime(2026, 1, 20, 14, 30),
    "from_account": "alice", "to_account": "cash", "amount": D128("200.00"), "currency": "UAH", "note": "back",
    "created_by": "operator", "created_at": datetime(2026, 1, 20, 14, 30),
}
_CASH_EDIT = {
    "_id": "c1", "id": "c1", "date": datetime(2026, 1, 20), "time": datetime(2026, 1, 20, 14, 30), "kind": "spending",
    "difference": D128("-300.00"), "counted": D128("700.00"), "category": "Food", "subcategory": "Cafe",
    "created_by": "operator", "created_at": datetime(2026, 1, 20, 14, 30),
}
_ADDS = [
    (store.insert_transfer, store.delete_transfer, transfer, "transfer", "t1", _TRANSFER),
    (store.insert_cash_edit, store.delete_cash_edit, cash_edit, "cash_edit", "c1", _CASH_EDIT),
]


@pytest.fixture
def accounts(conn):
    seed_accounts(conn, build=False)
    mongo.add_subcategory(conn, "Food", "Cafe")
    conn.db.changes.delete_many({})
    return conn


@pytest.mark.parametrize("insert, delete, make, name, key, document", _ADDS, ids=["transfer", "cash_edit"])
def test_an_add_records_the_stored_document(accounts, insert, delete, make, name, key, document):
    in_transaction(accounts, insert, make())
    assert _records(accounts) == [_record(f"{name}.add", key, None, document)]


@pytest.mark.parametrize("insert, delete, make, name, key, document", _ADDS, ids=["transfer", "cash_edit"])
def test_a_remove_records_the_stored_document(accounts, insert, delete, make, name, key, document):
    in_transaction(accounts, insert, make())
    accounts.db.changes.delete_many({})
    in_transaction(accounts, delete, key)
    assert _records(accounts) == [_record(f"{name}.remove", key, document, None)]


@pytest.mark.parametrize("insert, delete, make, name, key, document", _ADDS, ids=["transfer", "cash_edit"])
def test_removing_an_id_that_is_not_there_leaves_no_record(accounts, insert, delete, make, name, key, document):
    in_transaction(accounts, delete, "nope")
    assert _records(accounts) == []


# ---------------------------------------------------------------- categories and subcategories (decision 10)


def test_an_added_category_is_recorded(conn):
    store.add_category(conn, "food")
    assert _records(conn) == [_record("category.add", "food", None, "food")]


def test_a_renamed_category_is_one_record(conn):
    _category(conn)
    _subcategory(conn)
    _line(conn)
    store.rename_category(conn, "food", "eating")
    assert _records(conn) == [_record("category.rename", "food", "food", "eating")]


def test_a_removed_category_is_recorded(conn):
    _category(conn)
    store.remove_category(conn, "food")
    assert _records(conn) == [_record("category.remove", "food", "food", None)]


def test_an_added_subcategory_is_recorded(conn):
    _category(conn)
    store.add_subcategory(conn, "food", "cafe")
    assert _records(conn) == [_record("subcategory.add", "food|cafe", None, "cafe")]


def test_a_renamed_subcategory_is_recorded(conn):
    _category(conn)
    _subcategory(conn)
    store.rename_subcategory(conn, "food", "cafe", "bakery")
    assert _records(conn) == [_record("subcategory.rename", "food|cafe", "cafe", "bakery")]


def test_a_removed_subcategory_is_recorded(conn):
    _category(conn)
    _subcategory(conn)
    store.remove_subcategory(conn, "food", "cafe")
    assert _records(conn) == [_record("subcategory.remove", "food|cafe", "cafe", None)]


# ---------------------------------------------------------------- both or neither


class Boom(Exception):
    pass


_SINGLE_WRITES = [
    (store.set_category_colour, ("food", "#aabbcc")),
    (store.set_plan_amount, ("2026-02", "Food", "Cafe", "UAH", D("250.00"))),
    (store.set_due_day, ("2026-02", "Food", "Cafe", 9, False)),
    (store.set_line_closed, ("2026-02", "Food", "Cafe", True)),
]


def _state(conn):
    return list(conn.db.categories.find()), _lines(conn)


@pytest.mark.parametrize("write, args", _SINGLE_WRITES, ids=["colour", "amount", "due_day", "closed"])
def test_a_record_that_fails_leaves_the_change_undone(conn, monkeypatch, write, args):
    _category(conn)
    _line(conn)
    before = _state(conn)

    def fail(*args, **kwargs):
        raise Boom

    monkeypatch.setattr(mongo, "_record", fail)
    with pytest.raises(Boom):
        write(conn, *args)
    assert _state(conn) == before


def _fail_after_record(monkeypatch, error, times=None):
    """`_record` does its work and then raises `error`: every time, or only the first `times` times."""
    real, calls = mongo._record, []

    def record(*args, **kwargs):
        real(*args, **kwargs)
        calls.append(1)
        if times is None or len(calls) <= times:
            raise error

    monkeypatch.setattr(mongo, "_record", record)


def test_a_failure_after_the_record_leaves_neither(conn, monkeypatch):
    _category(conn)
    _fail_after_record(monkeypatch, Boom())
    with pytest.raises(Boom):
        store.set_category_colour(conn, "food", "#aabbcc")
    assert conn.db.categories.find_one({"_id": "food"})["colour"] is None
    assert _records(conn) == []


def test_a_failure_after_the_record_inside_a_change_leaves_neither(ruled, monkeypatch):
    before = list(ruled.db.rulings.find().sort("_id", 1))
    _fail_after_record(monkeypatch, Boom())
    with pytest.raises(Boom):
        category_edit.set_category(ruled, "t2", "misc", None, today=TODAY)
    assert list(ruled.db.rulings.find().sort("_id", 1)) == before
    assert ruled.db.ruling_changes.count_documents({}) == 0
    assert _records(ruled) == []


def test_a_transaction_that_runs_again_leaves_one_record(conn, monkeypatch):
    _category(conn)
    conflict = OperationFailure("write conflict", 112, {"errorLabels": ["TransientTransactionError"]})
    _fail_after_record(monkeypatch, conflict, times=1)
    store.set_category_colour(conn, "food", "#aabbcc")
    assert _records(conn) == [_record("category.colour", "food", None, "#aabbcc")]


# ---------------------------------------------------------------- the import and a rebuild


def test_an_import_and_a_rebuild_leave_changes_as_they_were(mongo_conn):
    planted = {"_id": ObjectId(), **_GOOD}
    mongo_conn.db.changes.insert_one(dict(planted))
    seed_rebuildable(mongo_conn)  # an import and a rebuild
    rebuild(mongo_conn, today=TODAY)
    assert list(mongo_conn.db.changes.find()) == [planted]
