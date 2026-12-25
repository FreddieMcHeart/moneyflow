"""End to end on synthetic bank files: bank-import -> rebuild -> queries -> one MCP tool. No real data."""

from datetime import date
from decimal import Decimal

from moneyflow.services import bank_import, queries
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.api.test_mcp_server import _call, _payload
from tests.core._builders import TODAY, account, owner, rule
from tests.services.test_bank_import import Pages, pull, row

D1, D2 = date(2026, 1, 1), date(2026, 1, 31)


def _row(tid, amount, direction, description, day):
    return row(tid, day=f"2026-01-{day:02d}", amount=amount, direction=direction, description=description)


def _import(conn, tmp_path):
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account("uah"), account("usd", currency="USD")), transactions=(),
        rules=(
            rule("coffee", 10, 0, "food", "Coffee", description_contains="cafe"),
            rule("shop", 20, 1, "food", description_contains="shop"),
        ),
        rulings=(), categories=("food", "misc"), fx_rates=(), category_colours={})
    files = pull(
        tmp_path / "files",
        uah=[
            _row("u1", "120.50", "expense", "cafe one", 3),
            _row("u2", "40.00", "expense", "shop", 4),
            _row("u3", "75.00", "expense", "shop", 5),
            _row("u4", "1000.00", "income", "unknown payer", 6),
        ],
        usd=[_row("d1", "3.25", "expense", "cafe abroad", 7)],
    )
    bank_import.bank_import(conn, files, bank_import.Options(), today=TODAY, fetch=Pages(official="41.00"))


def test_bank_import_rebuild_query_mcp(store_conn, store_url, tmp_path):
    _import(store_conn, tmp_path)

    ledger = rebuild(store_conn, today=TODAY)
    assert sorted((e.transaction_id, e.status, e.category, e.subcategory, e.amount, e.currency) for e in ledger) == [
        ("d1", "kept", "food", "Coffee", Decimal("-3.25"), "USD"),
        ("u1", "kept", "food", "Coffee", Decimal("-120.50"), "UAH"),
        ("u2", "kept", "food", None, Decimal("-40.00"), "UAH"),
        ("u3", "kept", "food", None, Decimal("-75.00"), "UAH"),
        ("u4", "unresolved", None, None, Decimal("1000.00"), "UAH"),
    ]

    assert queries.spending(store_conn, "food", D1, D2) == {"UAH": Decimal("-235.50"), "USD": Decimal("-3.25")}
    assert queries.category_totals(store_conn, D1, D2) == [
        ("food", None, "UAH", Decimal("-115.00")),
        ("food", "Coffee", "UAH", Decimal("-120.50")),
        ("food", "Coffee", "USD", Decimal("-3.25")),
    ]

    out = _payload(_call(store_url, "spending", {"category": "food", "date_from": "2026-01-01", "date_to": "2026-01-31"}))
    assert out == {"UAH": "-235.50", "USD": "-3.25"}
