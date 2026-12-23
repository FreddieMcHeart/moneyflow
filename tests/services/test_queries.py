from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.model import BuildRefused, LedgerEntry
from moneyflow.core.reports import category_totals as core_totals
from moneyflow.services import queries
from moneyflow.storage import store
from tests.core._builders import account, attribute_ruling, owner, tx
from tests.seed_ledger import seed_ledger

D1, D2 = date(2026, 1, 1), date(2026, 1, 31)


def _entry(tid, category, subcategory, amount, currency="UAH", day=1, status="kept", account_id="acc1", part=0):
    return LedgerEntry(tid, part, date(2026, 1, day), account_id, category, subcategory, Decimal(amount),
                       currency, status, None, "rule:r", "expense", None, None, None, None, None)


def _seed(store_conn):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account(), account("acc_usd", "USD")),
        transactions=(
            tx("t1", description="Latte Shop", day=2), tx("t2", description="bus", day=3),
            tx("t3", description="x", comment="Big COFFEE", day=4),
            tx("t4", account_id="acc_usd", amount="1.00", currency="USD", description="50%_off", day=5),
        ),
        rules=(), rulings=(), categories=("Cafe", "Transport"), fx_rates=(), category_colours={})
    ledger = (
        _entry("t1", "Cafe", "Coffee", "-10.50", day=2), _entry("t2", "Transport", None, "-3.00", day=3),
        _entry("t3", "Cafe", None, "-4.25", day=4), _entry("t4", "Cafe", "Coffee", "-1.00", "USD", day=5, account_id="acc_usd"),
    )
    seed_ledger(store_conn, ledger, summaries=(), built_for=date(2026, 1, 1))
    return ledger


def test_spending_matches_core_totals(store_conn):
    ledger = _seed(store_conn)
    expected: dict[str, Decimal] = {}
    for (cat, _sub, cur), amount in core_totals(ledger, start=D1, end=D2).items():
        if cat == "Cafe":
            expected[cur] = expected.get(cur, Decimal(0)) + amount
    assert queries.spending(store_conn, "Cafe", D1, D2) == expected
    assert expected == {"UAH": Decimal("-14.75"), "USD": Decimal("-1.00")}


def test_spending_unknown_category_returns_empty(store_conn):
    _seed(store_conn)
    assert queries.spending(store_conn, "Nope", D1, D2) == {}


def test_category_totals_rows(store_conn):
    _seed(store_conn)
    assert queries.category_totals(store_conn, D1, D2) == [
        ("Cafe", None, "UAH", Decimal("-4.25")),
        ("Cafe", "Coffee", "UAH", Decimal("-10.50")),
        ("Cafe", "Coffee", "USD", Decimal("-1.00")),
        ("Transport", None, "UAH", Decimal("-3.00")),
    ]


def test_find_transactions_text_and_limit(store_conn):
    _seed(store_conn)
    kw = dict(date_from=D1, date_to=D2, account_id=None)
    by_desc = queries.find_transactions(store_conn, text="latte", limit=10, **kw)
    assert [r["id"] for r in by_desc] == ["t1"]
    assert by_desc[0]["category"] == "Cafe" and by_desc[0]["amount"] == Decimal("-10.50")
    assert [r["id"] for r in queries.find_transactions(store_conn, text="coffee", limit=10, **kw)] == ["t3"]
    assert [r["id"] for r in queries.find_transactions(store_conn, text="%_", limit=10, **kw)] == ["t4"]
    assert len(queries.find_transactions(store_conn, text=None, limit=2, **kw)) == 2
    assert queries.find_transactions(store_conn, text=None, limit=10, date_from=D1, date_to=D2, account_id="zzz") == []
    assert [r["id"] for r in queries.find_transactions(
        store_conn, text=None, limit=10, date_from=date(2026, 1, 3), date_to=date(2026, 1, 3), account_id="acc1")] == ["t2"]


def test_find_transactions_left_join_no_entry(store_conn):
    _seed(store_conn)
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account(), account("acc_usd", "USD")),
        transactions=(tx("t9", description="lonely", day=9),),
        rules=(), rulings=(), categories=("Cafe", "Transport"), fx_rates=(), category_colours={})
    rows = queries.find_transactions(store_conn, text="lonely", limit=10, date_from=D1, date_to=D2, account_id=None)
    assert len(rows) == 1
    assert rows[0]["id"] == "t9" and rows[0]["fact_amount"] == Decimal("10.00") and rows[0]["fact_currency"] == "UAH"
    assert [rows[0][k] for k in ("category", "subcategory", "amount", "currency", "status")] == [None] * 5


def test_find_transactions_limit_counts_joined_rows(store_conn):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1", description="split", day=2),),
        rules=(), rulings=(), categories=("Cafe", "Transport"), fx_rates=(), category_colours={})
    ledger = (
        _entry("t1", "Cafe", None, "-6.00", day=2, part=0), _entry("t1", "Transport", None, "-4.00", day=2, part=1),
    )
    seed_ledger(store_conn, ledger, summaries=(), built_for=date(2026, 1, 1))
    rows = queries.find_transactions(store_conn, text=None, limit=1, date_from=D1, date_to=D2, account_id=None)
    assert len(rows) == 1
    assert rows[0]["category"] == "Cafe" and rows[0]["amount"] == Decimal("-6.00")


def test_find_transactions_order_is_date_desc_then_id_then_part(store_conn):
    # Stored in the wrong order on purpose: facts oldest first and ids reversed, split parts last part first.
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account(),),
        transactions=(tx("tc", day=2), tx("tb", day=3), tx("ta", day=3)),
        rules=(), rulings=(), categories=("Cafe", "Transport"), fx_rates=(), category_colours={})
    ledger = (
        _entry("tc", "Transport", None, "-4.00", day=2, part=1), _entry("tc", "Cafe", None, "-6.00", day=2, part=0),
        _entry("tb", "Cafe", None, "-2.00", day=3), _entry("ta", "Cafe", None, "-1.00", day=3),
    )
    seed_ledger(store_conn, ledger, summaries=(), built_for=date(2026, 1, 1))
    rows = queries.find_transactions(store_conn, text=None, limit=10, date_from=D1, date_to=D2, account_id=None)
    assert [(r["id"], r["category"]) for r in rows] == [("ta", "Cafe"), ("tb", "Cafe"), ("tc", "Cafe"), ("tc", "Transport")]


@pytest.mark.parametrize("limit, expected", [(10, ["B1", "_c", "a1"]), (2, ["B1", "_c"])])
def test_find_transactions_same_date_ids_sort_by_code_point(store_conn, limit, expected):
    # Capitals, punctuation and lower case on one date: the database collation orders these differently from code points.
    ids = ("a1", "B1", "_c")
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account(),), transactions=tuple(tx(i, day=3) for i in ids),
        rules=(), rulings=(), categories=("Cafe",), fx_rates=(), category_colours={})
    ledger = tuple(_entry(i, "Cafe", None, "-1.00", day=3) for i in ids)
    seed_ledger(store_conn, ledger, summaries=(), built_for=date(2026, 1, 1))
    rows = queries.find_transactions(store_conn, text=None, limit=limit, date_from=D1, date_to=D2, account_id=None)
    assert [r["id"] for r in rows] == expected


def test_find_transactions_cyrillic_case_insensitive(store_conn):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1", description="Кава", day=2),),
        rules=(), rulings=(), categories=("Cafe",), fx_rates=(), category_colours={})
    for needle in ("КАВА", "кава"):
        rows = queries.find_transactions(store_conn, text=needle, limit=10, date_from=D1, date_to=D2, account_id=None)
        assert [r["id"] for r in rows] == ["t1"]


def _seed_cycle(store_conn):
    """One income-role account, one attributed salary on 2026-01-01 and one expense: a single open cycle 2026-01."""
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account("inc", role="income"), account()),
        transactions=(tx("pay", account_id="inc", amount="1000.00", direction="income", day=1),
                      tx("t2", description="bus", day=5)),
        rules=(), rulings=(attribute_ruling("pay", "2026-01"),), categories=("Cafe", "Income"), fx_rates=(), category_colours={})
    pay = LedgerEntry("pay", 0, date(2026, 1, 1), "inc", "Income", None, Decimal("1000.00"), "UAH", "kept", None,
                      "rule:r", "income", None, "2026-01", None, None, None)
    spend = LedgerEntry("t2", 0, date(2026, 1, 5), "acc1", "Cafe", None, Decimal("-40.00"), "UAH", "kept", None,
                        "rule:r", "expense", None, "2026-01", None, None, None)
    seed_ledger(store_conn, (pay, spend), summaries=(), built_for=date(2026, 1, 1))


def test_month_summary_open_cycle_and_named_month(store_conn):
    _seed_cycle(store_conn)
    today = date(2026, 1, 15)
    summary = queries.month_summary(store_conn, None, today=today)
    assert queries.month_summary(store_conn, "2026-01", today=today) == summary
    assert (summary.budget_month, summary.cycle_open, summary.cycle_start) == ("2026-01", True, date(2026, 1, 1))
    assert dict(summary.income) == {"UAH": Decimal("1000.00")}
    assert dict(summary.total_actual) == {"UAH": Decimal("-40.00")}
    assert summary.cash_in_hand is None


def test_month_summary_unknown_month_refuses(store_conn):
    _seed_cycle(store_conn)
    with pytest.raises(BuildRefused, match="2026-07"):
        queries.month_summary(store_conn, "2026-07", today=date(2026, 1, 15))


def test_category_totals_by_budget_month(store_conn):
    _seed_cycle(store_conn)
    assert queries.category_totals(store_conn, budget_month="2026-01") == [
        ("Cafe", None, "UAH", Decimal("-40.00")), ("Income", None, "UAH", Decimal("1000.00"))]
    assert queries.category_totals(store_conn, budget_month="2026-02") == []


def test_month_summary_without_a_month_is_the_current_one_not_a_future_cycle(store_conn):
    facts = (tx("pay1", account_id="inc", direction="income", day=1),
             tx("pay2", account_id="inc", direction="income", day=1, month=2))
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account("inc", role="income"),), transactions=facts, rules=(),
        rulings=(attribute_ruling("pay1", "2026-01"), attribute_ruling("pay2", "2026-02")),
        categories=("Cafe",), fx_rates=(), category_colours={})
    ledger = tuple(
        LedgerEntry(t.id, 0, t.date, "inc", "Cafe", None, t.amount, "UAH", "kept", None, "rule:r", "income", None,
                    f"2026-{t.date.month:02d}", None, None, None)
        for t in facts)
    seed_ledger(store_conn, ledger, summaries=(), built_for=date(2026, 1, 1))
    summary = queries.month_summary(store_conn, None, today=date(2026, 1, 15))
    assert (summary.budget_month, summary.cycle_open) == ("2026-01", True)
