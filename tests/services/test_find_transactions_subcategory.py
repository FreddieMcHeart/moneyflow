"""queries.find_transactions on an entry with an empty subcategory."""

from datetime import date
from decimal import Decimal

from moneyflow.core.model import LedgerEntry
from moneyflow.services import queries
from moneyflow.storage import store
from tests.core._builders import account, owner, tx
from tests.seed_ledger import seed_ledger


def test_find_transactions_returns_an_empty_subcategory_as_it_is(store_conn):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1", description="Latte", day=2),),
        rules=(), rulings=(), categories=("Cafe",), fx_rates=(), category_colours={})
    entry = LedgerEntry("t1", 0, date(2026, 1, 2), "acc1", "Cafe", "", Decimal("-5.00"), "UAH", "kept", None,
                        "rule:r", "expense", None, "2026-01", Decimal("-5.00"), None, None)
    seed_ledger(store_conn, (entry,), summaries=())
    rows = queries.find_transactions(
        store_conn, text=None, limit=10, date_from=date(2026, 1, 1), date_to=date(2026, 1, 31), account_id=None)
    assert [r["subcategory"] for r in rows] == [""]
