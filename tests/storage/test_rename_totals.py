"""A rename moves the names in the month totals, in the same transaction as the other name rows. Synthetic data only."""

from dataclasses import replace
from datetime import date

import pytest

from moneyflow.core.totals import cell_order
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import account, attribute_ruling, owner, rule, tx
from tests.services.test_change import dump, watched

TODAY = date(2026, 2, 20)


def _seed(conn):
    """January has two categories that both have a subcategory "bus"; February has only "misc"."""
    wanted = (
        ("t1", "food", "bus"), ("t2", "food", "market"), ("t3", "food", None), ("t4", "misc", None),
        ("t5", "travel", "bus"),
    )
    rules = tuple(
        replace(rule(f"r-{t}", 10, n, category, sub, description_contains=f"{t}-shop"), created_by="import")
        for n, (t, category, sub) in enumerate((*wanted, ("t6", "misc", None)))
    )
    salaries = tuple(
        tx(f"pay{m}", account_id="inc", amount="5000.00", direction="income", day=1, month=m) for m in (1, 2))
    expenses = tuple(tx(t, description=f"{t}-shop", day=5) for t, _, _ in wanted)
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account(), account("inc", role="income")),
        transactions=(*salaries, *expenses, tx("t6", description="t6-shop", day=5, month=2)), rules=rules,
        rulings=tuple(replace(attribute_ruling(f"pay{m}", f"2026-{m:02}"), created_by="import") for m in (1, 2)),
        categories=("Income", "food", "misc", "travel"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)


@pytest.fixture
def seeded(store_conn):
    _seed(store_conn)
    return store_conn


def _names(conn, month="2026-01") -> list[tuple]:
    cells = conn.db.month_totals.find_one({"_id": month})["cells"]
    return [(c["category"], c["subcategory"]) for c in cells if c["category"] is not None]


def _state(conn) -> dict:
    return conn.db.build_state.find_one({"_id": "ledger"})


def _assert_a_rebuild_moves_nothing(conn):
    before, state = dump(conn, *store.RESULTS), _state(conn)
    rebuild(conn, today=TODAY)
    assert dump(conn, *store.RESULTS) == before
    after = _state(conn)
    assert (after["version"], after["saved_at"]) == (state["version"], state["saved_at"])


def test_a_category_rename_moves_the_name_in_the_cells(seeded):
    store.rename_category(seeded, "food", "meals")
    assert _names(seeded) == [
        ("meals", ""), ("meals", "bus"), ("meals", "market"), ("misc", ""), ("travel", "bus"),
    ]
    _assert_a_rebuild_moves_nothing(seeded)


def test_a_subcategory_rename_leaves_the_same_name_in_another_category(seeded):
    store.rename_subcategory(seeded, "food", "bus", "coach")
    assert _names(seeded) == [
        ("food", ""), ("food", "coach"), ("food", "market"), ("misc", ""), ("travel", "bus"),
    ]
    _assert_a_rebuild_moves_nothing(seeded)


@pytest.mark.parametrize(("rename", "args", "expected"), [
    (store.rename_category, ("food", "zoo"), [
        ("misc", ""), ("travel", "bus"), ("zoo", ""), ("zoo", "bus"), ("zoo", "market")]),
    (store.rename_subcategory, ("food", "bus", "zebra"), [
        ("food", ""), ("food", "market"), ("food", "zebra"), ("misc", ""), ("travel", "bus")]),
], ids=["category", "subcategory"])
def test_a_rename_sorts_the_cells_again(seeded, rename, args, expected):
    rename(seeded, *args)
    cells = seeded.db.month_totals.find_one({"_id": "2026-01"})["cells"]
    keys = [cell_order(c["category"], c["subcategory"] or None, c["currency"]) for c in cells]
    assert keys == sorted(keys)
    assert _names(seeded) == expected
    _assert_a_rebuild_moves_nothing(seeded)


def test_a_month_without_the_name_is_not_written(seeded, mongo_db_url):
    with watched(seeded, mongo_db_url) as (conn, writes):
        store.rename_category(conn, "food", "meals")
    assert [(command, named) for c, command, named in writes.documents if c == "month_totals"] == [
        ("update", "2026-01")]
    assert len(writes.transactions) == 1 and None not in writes.transactions, "the rename is one transaction"
