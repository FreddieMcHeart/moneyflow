"""A rebuild after a category rename gives the ledger the rename wrote."""

from collections import Counter

import pytest

from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from tests.core._builders import TODAY, account, owner, rule, tx


@pytest.fixture
def conn(mongo_conn):
    for name in ("name_changes", "subcategories"):
        mongo_conn.db[name].delete_many({})
    yield mongo_conn
    for name in ("name_changes", "subcategories"):
        mongo_conn.db[name].delete_many({})


def test_a_rebuild_after_a_rename_leaves_the_ledger_counts_per_name_unchanged(conn):
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account(),),
        transactions=(tx("t1"), tx("t2", direction="income", description="other")),
        rules=(rule("r1", 1, 0, "food", description_contains="shop"),), rulings=(), categories=("food", "misc"),
        fx_rates=(), category_colours={})
    before = Counter(e.category for e in rebuild(conn, today=TODAY))
    assert before["food"] >= 1
    mongo.rename_category(conn, "food", "Groceries")
    expected = Counter({("Groceries" if name == "food" else name): n for name, n in before.items()})
    assert Counter(e.category for e in store.load_ledger(conn)) == expected
    assert Counter(e.category for e in rebuild(conn, today=TODAY)) == expected
