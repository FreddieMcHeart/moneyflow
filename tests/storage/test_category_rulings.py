"""Category rulings written from the app (MF-31/T1, spec section 5): the store calls, the service and the screen flags.

Mock data only. Seed: t1 unresolved, t2 decided by rule r1 (food/cafe), t3 excluded by an operator ruling,
t4 ruled by an import ruling (food), t5 ruled by an operator ruling (misc).
"""

import dataclasses
from datetime import date, datetime

import pymongo.errors
import pytest

from moneyflow.core.model import BuildRefused, RulingChange
from moneyflow.core.names import NoSuchName
from moneyflow.core.screens import transactions_screen
from moneyflow.services import category_edit
from moneyflow.services import screens as screen_service
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.in_transaction import in_transaction
from tests.core._builders import TODAY, account, owner, rule, ruling, tx
from tests.core.test_screens import entry, jan, make_data
from tests.store_rows import insert_row, read_rows


def seed_rebuildable(conn):
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account(),),
        transactions=(
            tx("t1", description="mystery"), tx("t2", description="cafe latte"), tx("t3", description="held"),
            tx("t4", description="old ruled"), tx("t5", description="app ruled")),
        rules=(dataclasses.replace(rule("r1", 10, 0, "food", "cafe", description_contains="cafe"), created_by="import"),),
        rulings=(dataclasses.replace(ruling("override:t4", "t4", "food"), created_by="import"),),
        categories=("food", "misc", "other"), fx_rates=(), category_colours={})
    insert_row(conn, "rulings", {
        "id": "category:t5", "transaction_id": "t5", "kind": "category",
        "payload": {"category": "misc", "subcategory": None, "note": None}, "created_by": "operator",
        "created_at": datetime(2026, 1, 1)})
    insert_row(conn, "rulings", {
        "id": "x3", "transaction_id": "t3", "kind": "exclude", "payload": {"reason": "hold", "note": None},
        "created_by": "operator", "created_at": datetime(2026, 1, 1)})
    rebuild(conn, today=TODAY)


@pytest.fixture
def seeded(store_conn):
    seed_rebuildable(store_conn)
    return store_conn


def _rulings(conn, tid):
    return [r for r in read_rows(conn, "rulings") if r["transaction_id"] == tid and r["kind"] == "category"]


def _changes(conn):
    return list(conn.db.ruling_changes.find().sort("_id", 1))


# ---------------------------------------------------------------- store: set


def test_set_writes_one_ruling_and_one_change(seeded):
    first = in_transaction(seeded, store.set_category_ruling, "t2", "misc", None)
    assert isinstance(first, RulingChange)
    assert (first.seq, first.transaction_id, first.source) == (1, "t2", "app")
    assert first.old == {"category": "food", "subcategory": "cafe", "decided_by": "rule:r1"}
    assert first.new == {"category": "misc", "subcategory": None}
    assert isinstance(first.created_at, datetime)
    [row] = _rulings(seeded, "t2")
    assert (row["id"], row["created_by"]) == ("category:t2", "operator")
    assert row["payload"] == {"category": "misc", "subcategory": None, "note": None}
    assert len(_changes(seeded)) == 1
    rebuild(seeded, today=TODAY)
    second = in_transaction(seeded, store.set_category_ruling, "t2", "food", "cafe")
    assert second.seq == 2
    assert second.old == {"category": "misc", "subcategory": None, "decided_by": "ruling:category:t2"}
    assert second.new == {"category": "food", "subcategory": "cafe"}
    [row] = _rulings(seeded, "t2")
    assert row["payload"] == {"category": "food", "subcategory": "cafe", "note": None}
    assert len(_changes(seeded)) == 2


def test_set_on_an_unresolved_row_logs_an_empty_old(seeded):
    change = in_transaction(seeded, store.set_category_ruling, "t1", "food", None)
    assert change.old == {"category": None, "subcategory": None, "decided_by": None}


def test_set_refuses_an_unknown_transaction(seeded):
    with pytest.raises(store.NoSuchTransaction):
        in_transaction(seeded, store.set_category_ruling, "nope", "food", None)
    assert _changes(seeded) == []


def test_set_refuses_unknown_category(seeded):
    before = read_rows(seeded, "rulings")
    with pytest.raises(NoSuchName) as refusal:
        in_transaction(seeded, store.set_category_ruling, "t1", "nope", None)
    assert refusal.value.kind == "category"
    assert read_rows(seeded, "rulings") == before and _changes(seeded) == []


def test_set_refuses_subcategory_of_another_category(seeded):
    before = read_rows(seeded, "rulings")
    with pytest.raises(NoSuchName) as refusal:
        in_transaction(seeded, store.set_category_ruling, "t1", "misc", "cafe")
    assert refusal.value.kind == "subcategory"
    assert read_rows(seeded, "rulings") == before and _changes(seeded) == []


def test_set_refuses_an_imported_ruling(seeded):
    before = read_rows(seeded, "rulings")
    with pytest.raises(store.ImportedRuling):
        in_transaction(seeded, store.set_category_ruling, "t4", "misc", None)
    assert issubclass(store.ImportedRuling, store.NotCategorizable)
    assert read_rows(seeded, "rulings") == before and _changes(seeded) == []


# ---------------------------------------------------------------- store: clear and history


def test_clear_logs_new_null(seeded):
    change = in_transaction(seeded, store.clear_category_ruling, "t5")
    assert (change.seq, change.transaction_id, change.source) == (1, "t5", "app")
    assert change.old == {"category": "misc", "subcategory": None, "decided_by": "ruling:category:t5"}
    assert change.new is None
    assert _rulings(seeded, "t5") == []
    assert _changes(seeded)[0]["new"] is None


def test_clear_refuses_an_imported_ruling(seeded):
    rulings, ledger = read_rows(seeded, "rulings"), store.load_ledger(seeded)
    with pytest.raises(store.ImportedRuling):
        category_edit.clear_category(seeded, "t4", today=TODAY)
    assert read_rows(seeded, "rulings") == rulings and _changes(seeded) == []
    assert store.load_ledger(seeded) == ledger


def test_clear_without_ruling_raises_no_ruling(seeded):
    with pytest.raises(store.NoRuling):
        in_transaction(seeded, store.clear_category_ruling, "t1")
    assert _changes(seeded) == []


def test_changes_are_oldest_first_and_empty_for_untouched(seeded):
    in_transaction(seeded, store.set_category_ruling, "t1", "food", None)
    in_transaction(seeded, store.set_category_ruling, "t2", "misc", None)
    in_transaction(seeded, store.set_category_ruling, "t1", "other", None)
    assert [c.seq for c in store.load_ruling_changes(seeded, "t1")] == [1, 3]
    assert [c.seq for c in store.load_ruling_changes(seeded, "t2")] == [2]
    assert store.load_ruling_changes(seeded, "t3") == ()
    assert all(isinstance(c, RulingChange) for c in store.load_ruling_changes(seeded, "t1"))


def test_ruling_changes_seq_is_unique(mongo_conn):
    doc = {"transaction_id": "t1", "old": None, "new": {"category": "food", "subcategory": None}, "source": "app",
           "created_at": datetime(2026, 1, 1)}
    mongo_conn.db.ruling_changes.insert_one({"_id": 1, "seq": 1, **doc})
    with pytest.raises(pymongo.errors.DuplicateKeyError):
        mongo_conn.db.ruling_changes.insert_one({"_id": 2, "seq": 1, **doc})


def test_ruling_owner_maps_transaction_to_created_by(seeded):
    assert store.load_category_ruling_owner(seeded) == {"t4": "import", "t5": "operator"}


# ---------------------------------------------------------------- service


def test_put_that_the_build_refuses_writes_nothing(seeded, monkeypatch):
    def refuse(inputs):
        raise BuildRefused("mock refusal", None)

    monkeypatch.setattr("moneyflow.core.build.build", refuse)
    rulings, ledger = read_rows(seeded, "rulings"), store.load_ledger(seeded)
    with pytest.raises(BuildRefused):
        category_edit.set_category(seeded, "t1", "food", None, today=TODAY)
    assert read_rows(seeded, "rulings") == rulings and _changes(seeded) == []
    assert store.load_ledger(seeded) == ledger


def test_set_refuses_an_excluded_transaction(seeded):
    rulings, ledger = read_rows(seeded, "rulings"), store.load_ledger(seeded)
    with pytest.raises(store.NotCategorizable):
        category_edit.set_category(seeded, "t3", "food", None, today=TODAY)
    assert read_rows(seeded, "rulings") == rulings and _changes(seeded) == []
    assert store.load_ledger(seeded) == ledger


def test_set_rebuilds_the_ledger(seeded):
    change = category_edit.set_category(seeded, "t1", "misc", None, today=TODAY)
    assert change.seq == 1
    [e] = [e for e in store.load_ledger(seeded) if e.transaction_id == "t1"]
    assert (e.category, e.subcategory, e.status, e.decided_by) == ("misc", None, "kept", "ruling:category:t1")


def test_clear_rebuilds_the_ledger(seeded):
    change = category_edit.clear_category(seeded, "t5", today=TODAY)
    assert change.new is None
    [e] = [e for e in store.load_ledger(seeded) if e.transaction_id == "t5"]
    assert (e.category, e.status, e.decided_by) == (None, "unresolved", None)


# ---------------------------------------------------------------- screens: which rows can be edited


def test_tx_row_editable_and_ruled():
    ledger = (
        entry("u1", category=None, status="unresolved"),
        dataclasses.replace(entry("r1"), decided_by="rule:r1"),
        dataclasses.replace(entry("o1"), decided_by="ruling:category:o1"),
        dataclasses.replace(entry("i1"), decided_by="ruling:override:i1"),
        dataclasses.replace(entry("s1", part=0), decided_by="rule:r1"),
        dataclasses.replace(entry("s1", part=1), decided_by="rule:r1"),
    )
    data = dataclasses.replace(
        make_data(ledger=ledger, summaries=(jan(),), categories=("Food",)),
        category_ruling_owner={"o1": "operator", "i1": "import"})
    screen = transactions_screen(data, "2026-01", "UAH", None, None)
    rows = list(screen.to_review) + [r for g in screen.groups for r in g.rows]
    assert {(r.transaction_id, r.part): (r.editable, r.ruled) for r in rows} == {
        ("u1", 0): (True, False), ("r1", 0): (True, False), ("o1", 0): (True, True), ("i1", 0): (False, False),
        ("s1", 0): (False, False), ("s1", 1): (False, False)}


def test_screen_data_carries_the_category_ruling_owners(seeded):
    assert screen_service.load(seeded, today=TODAY).category_ruling_owner == {"t4": "import", "t5": "operator"}
