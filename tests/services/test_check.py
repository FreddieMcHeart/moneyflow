"""The stored results against a fresh build: what differs, by id and field name, and nothing written.

Synthetic data only; the seed is the one of test_change.
"""

from datetime import date, datetime

import pytest
from bson.decimal128 import Decimal128

from moneyflow.core import build as core_build
from moneyflow.core.model import BuildRefused
from moneyflow.services import category_edit
from moneyflow.services.change import Busy
from moneyflow.services.check import Difference, check
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import account, owner, tx
from tests.settings_helpers import by_calendar, put_settings
from tests.services.test_change import TODAY, dump, move_the_version, seed, watched
from tests.store_rows import insert_row

_CLEAN = {name: Difference((), (), {}) for name in store.RESULTS}


@pytest.fixture
def seeded(store_conn):
    seed(store_conn)
    return store_conn


def make_old(conn):
    """The stored results as the version before the totals left them."""
    conn.db.ledger_entries.update_many(
        {}, {"$unset": dict.fromkeys(("description", "comment", "time", "mcc", "whole_row", "ruling_owner"), "")})
    conn.db.month_summaries.update_many({}, {"$set": {"days_left": 3, "built_for": datetime(2026, 1, 20)}})
    conn.db.month_totals.delete_many({})
    conn.db.account_totals.delete_many({})
    conn.db.build_state.update_one({"_id": "ledger"}, {"$unset": {"shape": "", "saved_at": ""}})


def test_a_clean_database_has_an_empty_difference_per_collection(seeded):
    # Passes against an empty stub: the CLI test of a clean database is the red one.
    assert check(seeded, today=TODAY) == _CLEAN


def test_a_changed_document_names_its_fields_sorted(seeded):
    """A field on one side only differs too."""
    seeded.db.ledger_entries.update_one({"_id": "t05|0"}, {"$set": {"junk": None}, "$unset": {"mcc": ""}})
    assert check(seeded, today=TODAY) == _CLEAN | {
        "ledger_entries": Difference((), (), {"t05|0": ("junk", "mcc")})}


def test_missing_and_extra_ids_are_sorted(seeded):
    doc = seeded.db.ledger_entries.find_one({"_id": "t05|0"})
    seeded.db.ledger_entries.delete_many({"_id": {"$in": ["t07|0", "t05|0"]}})
    seeded.db.ledger_entries.insert_many([doc | {"_id": "z|0"}, doc | {"_id": "a|0"}])
    assert check(seeded, today=TODAY) == _CLEAN | {
        "ledger_entries": Difference(("t05|0", "t07|0"), ("a|0", "z|0"), {})}


def test_check_writes_nothing(seeded, mongo_db_url):
    seeded.db.month_totals.delete_one({"_id": "2026-02"})
    before, version = dump(seeded), store.load_version(seeded)
    with watched(seeded, mongo_db_url) as (conn, writes):
        found = check(conn, today=TODAY)
    assert found == _CLEAN | {"month_totals": Difference(("2026-02",), (), {})}
    assert writes.documents == []
    assert store.load_version(seeded) == version
    assert dump(seeded) == before


def test_a_refused_build_is_raised(seeded):
    insert_row(seeded, "rulings", {
        "id": "bad", "transaction_id": "t05", "kind": "category", "payload": {"category": "nope"},
        "created_by": "operator", "created_at": datetime(2026, 1, 1),
    })
    with pytest.raises(BuildRefused):
        check(seeded, today=TODAY)


def test_results_of_the_old_shape_differ_until_a_rebuild(seeded):
    make_old(seeded)
    found = check(seeded, today=TODAY)
    assert "description" in found["ledger_entries"].changed.get("t05|0", ())
    assert found["month_summaries"].changed.get("2026-02|UAH") == ("built_for", "days_left")
    assert found["month_totals"].missing == ("2026-01", "2026-02")
    assert found["account_totals"].missing == ("alice", "cash")
    rebuild(seeded, today=TODAY)
    assert check(seeded, today=date(2026, 3, 20)) == _CLEAN


def test_an_edit_during_the_build_makes_check_read_again(seeded, monkeypatch):
    real, calls = core_build.build, []

    def edit_lands_once(inputs):
        calls.append(1)
        if len(calls) == 1:
            category_edit.set_category(seeded, "t05", "misc", None, today=TODAY)
        return real(inputs)

    monkeypatch.setattr(core_build, "build", edit_lands_once)
    assert check(seeded, today=TODAY) == _CLEAN
    assert len(calls) == 3  # the first try, the build of the edit, the second try


def test_a_version_that_always_moves_is_busy_after_5_tries(seeded, monkeypatch):
    real, calls = core_build.build, []

    def moving(inputs):
        calls.append(1)
        move_the_version(seeded)
        return real(inputs)

    monkeypatch.setattr(core_build, "build", moving)
    with pytest.raises(Busy):
        check(seeded, today=TODAY)
    assert len(calls) == 5


# ---------------------------------------------------------------- calendar months (MF-50/T3)

def test_calendar_months_give_no_difference_after_the_month_turns(store_conn):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account("acc1"),), transactions=(tx("e", day=5, month=3),), rules=(),
        rulings=(), categories=("food",), fx_rates=(), category_colours={})
    put_settings(store_conn, by_calendar("2026-01"))
    rebuild(store_conn, today=date(2026, 3, 10))
    assert check(store_conn, today=date(2026, 4, 10)) == _CLEAN
