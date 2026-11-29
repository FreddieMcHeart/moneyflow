from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core import screens as core_screens
from moneyflow.core.model import BuildRefused, FxRate, LedgerEntry, PlanLine
from moneyflow.services import screens
from moneyflow.storage import db
from tests.core._builders import account, attribute_ruling, owner, tx

D = Decimal
TODAY = date(2026, 1, 12)


def _entry(tid, category, sub, amount, currency="UAH", day=1, status="kept", direction="expense", account_id="acc1",
           uah=None, month="2026-01"):
    return LedgerEntry(tid, 0, date(2026, 1, day), account_id, category, sub, D(amount), currency, status, None,
                       "rule:r", direction, None, month, D(uah if uah is not None else amount) if (uah is not None or currency == "UAH") else None, None, None)


def _seed(conn):
    db.replace_imported(
        conn, owners=(owner(),), accounts=(account(), account("acc_usd", "USD"), account("acc_inc", role="income")),
        transactions=(
            tx("t1", description="Latte Shop", day=2), tx("t2", description="bus", day=3),
            tx("t3", account_id="acc_inc", amount="1000.00", direction="income", description="Salary", day=1),
            tx("t4", account_id="acc_usd", amount="2.00", currency="USD", description="app", day=5),
            tx("t5", description="mystery", day=6),
        ),
        rules=(), rulings=(attribute_ruling("t3", "2026-01"),), categories=("Cafe", "Transport", "Salary"), people=(),
        fx_rates=(FxRate("f1", date(2026, 1, 1), D("40"), "official", "test"),),
        plan_lines=(
            PlanLine("p1", "2026-01", "Cafe", "Coffee", "UAH", D("20.00"), None, False),
            PlanLine("p2", "2026-01", "Transport", "", "UAH", D("100.00"), None, False),
            PlanLine("p3", "2026-01", "Cafe", "Coffee", "USD", D("10.00"), None, False),
            PlanLine("p4", "2026-02", "Transport", "", "UAH", D("50.00"), None, False),
        ))
    ledger = (
        _entry("t1", "Cafe", "Coffee", "-10.50", day=2), _entry("t2", "Transport", None, "-3.00", day=3),
        _entry("t3", "Salary", None, "1000.00", day=1, direction="income", account_id="acc_inc"),
        _entry("t4", "Cafe", "Coffee", "-2.00", "USD", day=5, account_id="acc_usd", uah="-80"),
        _entry("t5", "Cafe", None, "-7.00", day=6, status="unresolved"),
    )
    db.save_ledger(conn, ledger, summaries=(), built_for=TODAY)


def test_load_builds_the_snapshot(conn):
    _seed(conn)
    data = screens.load(conn, today=TODAY)
    assert data.today == TODAY
    assert [e.transaction_id for e in data.ledger] == ["t1", "t2", "t3", "t4", "t5"]
    assert [p.id for p in data.plan_lines] == ["p1", "p2", "p3", "p4"]
    assert set(data.transactions) == {"t1", "t2", "t3", "t4", "t5"} and data.account_names == {"acc1": "acc1", "acc_usd": "acc_usd", "acc_inc": "acc_inc"}
    assert data.categories == ("Cafe", "Salary", "Transport")
    assert [(s.budget_month, s.cycle_open) for s in data.summaries] == [("2026-01", True)]
    assert data.fx_rates[0].rate == D("40")


def test_meta(conn):
    _seed(conn)
    assert screens.meta(conn, today=TODAY) == core_screens.Meta(
        ("2026-01",), "2026-01", ("Cafe", "Salary", "Transport"), 1, TODAY)


def test_cycle_numbers(conn):
    _seed(conn)
    out = screens.cycle(conn, today=TODAY, month=None, view="UAH")
    assert out.headline.month == "2026-01" and out.headline.open
    assert (out.stats.income, out.stats.plan, out.stats.spent, out.stats.left) == (D("1000.00"), D("120.00"), D("13.50"), D("106.50"))
    assert [c.category for c in out.categories] == ["Cafe", "Transport"]
    assert [r.transaction_id for r in out.to_review] == ["t5"]
    assert screens.cycle(conn, today=TODAY, month="2026-01", view="UAH") == out


def test_cycle_usd_and_all(conn):
    _seed(conn)
    usd = screens.cycle(conn, today=TODAY, month="2026-01", view="USD")
    assert (usd.stats.plan, usd.stats.spent) == (D("10.00"), D("2.00"))
    everything = screens.cycle(conn, today=TODAY, month="2026-01", view="ALL")
    assert (everything.stats.plan, everything.stats.spent) == (D("520.00"), D("93.50"))


def test_all_view_plan_is_floored_to_cents_at_the_official_rate(conn):
    _seed(conn)
    conn.execute("update fx_rates set rate = 40.1267")
    everything = screens.cycle(conn, today=TODAY, month="2026-01", view="ALL")
    assert everything.stats.plan == D("120.00") + D("10.00") * D("40.1267") // D("0.01") * D("0.01")


def test_unknown_month_is_a_lookup_error_on_every_month_route(conn):
    _seed(conn)
    with pytest.raises(LookupError, match="no such month"):
        screens.cycle(conn, today=TODAY, month="2030-01", view="UAH")
    with pytest.raises(LookupError, match="no such month"):
        screens.transactions(conn, today=TODAY, month="2030-01", view="UAH", category=None, text=None)
    with pytest.raises(LookupError, match="no such month"):
        screens.categories(conn, today=TODAY, month="2030-01", view="UAH")


def test_all_view_refuses_a_row_without_a_hryvnia_amount(conn):
    _seed(conn)
    conn.execute("update ledger_entries set amount_uah = null where transaction_id = 't4'")
    with pytest.raises(BuildRefused, match="not converted to UAH"):
        screens.cycle(conn, today=TODAY, month="2026-01", view="ALL")


def test_months(conn):
    _seed(conn)
    out = screens.months(conn, today=TODAY, view="UAH")
    assert [(r.month, r.spent, r.plan) for r in out.overview] == [("2026-01", D("13.50"), D("120.00"))]
    usd = screens.months(conn, today=TODAY, view="USD")
    assert [(r.month, r.spent, r.plan) for r in usd.overview] == [("2026-01", D("2.00"), D("10.00"))]


def test_transactions_filters(conn):
    _seed(conn)
    conn.execute("update accounts set name = 'Card One' where id = 'acc1'")
    out = screens.transactions(conn, today=TODAY, month=None, view="UAH", category="Cafe", text="LaTTe")
    assert [(g.category, g.subcategory, g.count, g.total) for g in out.groups] == [("Cafe", "Coffee", 1, D("10.50"))]
    assert out.groups[0].rows[0].description == "Latte Shop" and out.groups[0].rows[0].account == "Card One"
    assert [r.transaction_id for r in out.to_review] == ["t5"]


def test_transactions_category_and_text_filters_both_apply(conn):
    _seed(conn)
    both = screens.transactions(conn, today=TODAY, month=None, view="UAH", category="Transport", text="latte")
    assert both.groups == ()
    text_only = screens.transactions(conn, today=TODAY, month=None, view="UAH", category=None, text="bus")
    assert [g.category for g in text_only.groups] == ["Transport"]


def test_plan(conn):
    _seed(conn)
    out = screens.plan(conn, today=TODAY, view="UAH")
    assert out.months == ("2026-02",) and out.total == (core_screens.PlanCell("2026-02", D("50.00")),)


def test_categories(conn):
    _seed(conn)
    out = screens.categories(conn, today=TODAY, month=None, view="UAH")
    assert [(c.category, c.spent, c.plan) for c in out.categories] == [("Cafe", D("10.50"), D("20.00")), ("Transport", D("3.00"), D("100.00"))]
    assert [(c.category, c.subcategory_count, c.count, [(s.subcategory, s.count) for s in c.subcategories]) for c in out.categories] == [
        ("Cafe", 1, 1, [("Coffee", 1)]), ("Transport", 1, 1, [(None, 1)])]
