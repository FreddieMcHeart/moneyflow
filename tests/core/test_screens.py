from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core import screens
from moneyflow.core.model import BuildRefused, FxRate, LedgerEntry, PlanLine, Transaction
from moneyflow.core.reports import MonthSummary

D = Decimal


def entry(tid, *, month="2026-01", category="Food", sub=None, amount="-10", currency="UAH", status="kept",
          direction="expense", day=5, part=0, uah="same", account="a1", date_month=1):
    value = D(amount)
    amount_uah = (value if currency == "UAH" else None) if uah == "same" else (None if uah is None else D(uah))
    return LedgerEntry(tid, part, date(2026, date_month, day), account, category, sub, value, currency, status, None,
                       None, direction, None, month, amount_uah, None, None)


def line(month, category, sub, amount, currency="UAH", id=None):
    return PlanLine(id or f"{month}-{category}-{sub}-{currency}", month, category, sub, currency, D(amount), None, False)


def summary(month, start, end, *, days_total=None, days_left=None):
    return MonthSummary(month, start, end, end is None, days_total, days_left, {}, {}, None)


def official(day, rate, month=1):
    return FxRate(f"o{month}-{day}", date(2026, month, day), D(rate), "official", "test")


def make(ledger, plan=(), summaries=None, fx=(), today=date(2026, 1, 12), categories=("Food", "Rent"), mcc=None, comments=None):
    comments = comments or {}
    txs = {}
    for e in ledger:
        txs[e.transaction_id] = Transaction(
            e.transaction_id, e.account_id, e.date, datetime(2026, e.date.month, e.date.day, 12), abs(e.amount),
            e.currency, "expense", mcc, f"desc {e.transaction_id}", comments.get(e.transaction_id, ""), "bank")
    if summaries is None:
        summaries = (
            summary("2025-11", date(2025, 11, 1), date(2025, 11, 30), days_total=30, days_left=0),
            summary("2025-12", date(2025, 12, 1), date(2025, 12, 31), days_total=31, days_left=0),
            summary("2026-01", date(2026, 1, 1), None, days_total=31, days_left=10),
        )
    return screens.Data(tuple(ledger), tuple(plan), tuple(fx), txs, {"a1": "Main"}, tuple(summaries), tuple(categories), today)


def scenario():
    ledger = [
        entry("t1", sub="Cafe", amount="-120.50", day=5),
        entry("t2", sub="Cafe", amount="-30.00", day=6),
        entry("t3", amount="-50", day=7),
        entry("t4", category="Rent", amount="-1000", day=2),
        entry("t5", category="Fun", amount="-10", day=8),
        entry("t6", category="Salary", amount="5000", direction="income", day=1),
        entry("t7", category="Salary", amount="200", direction="income", status="unresolved", day=3),
        entry("t8", amount="-77", status="unresolved", day=9),
        entry("t9", category=None, amount="-33", day=9),
        entry("t10", sub="Cafe", amount="-2.00", currency="USD", uah="-80", day=4),
        entry("t11", sub="Cafe", amount="20", direction="reimbursement", day=10),
        entry("t12", amount="-999", status="excluded", day=5),
        entry("t13", month="2025-12", amount="-5", day=5, date_month=12),
    ]
    plan = [
        line("2026-01", "Food", "Cafe", "200"), line("2026-01", "Food", "", "100"), line("2026-01", "Rent", "", "1000"),
        line("2026-01", "Travel", "", "500"), line("2026-01", "Food", "Cafe", "10", "USD"),
        line("2026-01", "Travel", "", "50", "USD"), line("2025-12", "Food", "", "7"),
    ]
    return make(ledger, plan, fx=[official(1, "40")])


# ---- value ---------------------------------------------------------------------------------------------------


def test_value_per_view():
    uah = entry("a", amount="-5", uah="-5")
    usd = entry("b", amount="-2", currency="USD", uah="-80")
    assert screens.value(uah, "UAH") == D("-5")
    assert screens.value(uah, "USD") is None
    assert screens.value(usd, "USD") == D("-2")
    assert screens.value(usd, "UAH") is None
    assert screens.value(usd, "ALL") == D("-80")
    assert screens.value(uah, "ALL") == D("-5")


def test_value_all_without_uah_refuses_naming_the_transaction():
    with pytest.raises(BuildRefused, match="not converted to UAH") as info:
        screens.value(entry("t77", currency="USD", uah=None), "ALL")
    assert info.value.transaction_id == "t77"
    assert screens.value(entry("t77", currency="USD", uah=None), "UAH") is None


# ---- spent and income rows -----------------------------------------------------------------------------------


def _ids(rows):
    return [e.transaction_id for e, _ in rows]


def test_spent_rows_set():
    data = scenario()
    assert _ids(screens.spent_rows(data.ledger, "2026-01", "UAH")) == ["t1", "t2", "t3", "t4", "t5", "t11"]
    assert _ids(screens.spent_rows(data.ledger, "2026-01", "USD")) == ["t10"]
    assert _ids(screens.spent_rows(data.ledger, "2025-12", "UAH")) == ["t13"]


def test_spent_rows_exclude_one_class_each():
    base = dict(month="2026-01", category="Food", amount="-10", status="kept", direction="expense")
    for change in ({"status": "unresolved"}, {"status": "excluded"}, {"status": "outside_cycle"}, {"category": None},
                   {"direction": "income"}, {"month": "2026-02"}, {"month": None}):
        row = entry("x", **{**base, **change})
        assert screens.spent_rows((row,), "2026-01", "UAH") == [], change
    for change in ({}, {"direction": "reimbursement"}):
        row = entry("x", **{**base, **change})
        assert _ids(screens.spent_rows((row,), "2026-01", "UAH")) == ["x"], change


def test_spent_rows_values_are_signed_in_view():
    rows = screens.spent_rows(scenario().ledger, "2026-01", "ALL")
    assert dict((e.transaction_id, v) for e, v in rows)["t10"] == D("-80")
    assert dict((e.transaction_id, v) for e, v in rows)["t11"] == D("20")


def test_spent_rows_all_refuses_an_unconverted_row_but_only_one_in_the_set():
    bad = entry("u", currency="USD", uah=None)
    with pytest.raises(BuildRefused):
        screens.spent_rows((bad,), "2026-01", "ALL")
    assert screens.spent_rows((entry("u", currency="USD", uah=None, status="unresolved"),), "2026-01", "ALL") == []


def test_income_rows_set():
    data = scenario()
    assert _ids(screens.income_rows(data.ledger, "2026-01", "UAH")) == ["t6", "t7"]
    base = dict(month="2026-01", direction="income", status="kept")
    for change in ({"status": "excluded"}, {"status": "outside_cycle"}, {"direction": "expense"},
                   {"direction": "reimbursement"}, {"month": "2026-02"}, {"month": None}):
        assert screens.income_rows((entry("x", category="Salary", **{**base, **change}),), "2026-01", "UAH") == [], change
    assert _ids(screens.income_rows((entry("x", **{**base, "status": "unresolved"}),), "2026-01", "UAH")) == ["x"]
    assert _ids(screens.income_rows((entry("x", category=None, **base),), "2026-01", "UAH")) == ["x"]


# ---- plan ----------------------------------------------------------------------------------------------------


def test_plan_total_per_view():
    data = scenario()
    start = date(2026, 1, 1)
    assert screens.plan_total(data.plan_lines, "2026-01", "UAH", start, data.fx_rates) == D("1800")
    assert screens.plan_total(data.plan_lines, "2026-01", "USD", start, data.fx_rates) == D("60")
    assert screens.plan_total(data.plan_lines, "2026-01", "ALL", start, data.fx_rates) == D("1800") + D("60") * 40
    assert screens.plan_total(data.plan_lines, "2025-12", "UAH", start, data.fx_rates) == D("7")
    assert screens.plan_total(data.plan_lines, "2026-02", "UAH", start, data.fx_rates) == D("0")


def test_plan_all_converts_usd_at_the_official_rate_of_the_given_day_floored_to_a_kopeck():
    lines = (line("2026-01", "Food", "", "10.00", "USD"),)
    fx = (official(1, "40.123"), official(2, "99"), FxRate("s", date(2026, 1, 1), D("77"), "sell", "t"))
    assert screens.plan_total(lines, "2026-01", "ALL", date(2026, 1, 1), fx) == D("401.23")
    assert screens.plan_total(lines, "2026-01", "ALL", date(2026, 1, 2), fx) == D("990.00")


def test_plan_all_without_a_rate_on_that_day_refuses():
    lines = (line("2026-01", "Food", "", "10", "USD"),)
    with pytest.raises(BuildRefused, match="no official rate on or before 2026-01-03"):
        screens.plan_total(lines, "2026-01", "ALL", date(2026, 1, 3), (official(1, "40"),))
    only_uah = (line("2026-01", "Food", "", "10"),)
    assert screens.plan_total(only_uah, "2026-01", "ALL", date(2026, 1, 3), ()) == D("10")


def test_plan_value_refusal_carries_no_transaction_id():
    with pytest.raises(BuildRefused) as info:
        screens.plan_value(line("2026-01", "Food", "", "10", "USD"), "ALL", date(2026, 1, 3), ())
    assert info.value.transaction_id is None


# ---- state, percent, per day ---------------------------------------------------------------------------------


@pytest.mark.parametrize("plan,spent,expected", [
    ("100", "0", "ok"), ("100", "89.99", "ok"), ("100", "90", "near"), ("100", "99.99", "near"),
    ("100", "100", "near"), ("100", "100.01", "over"), ("0", "5", "unplanned"), ("0", "0", "ok"),
    ("0", "-1", "ok"), ("100", "-5", "ok"), ("1000", "1000", "near"), ("0", "1", "unplanned"), ("1", "5", "over"),
    ("1", "1", "near"),
])
def test_state_boundaries(plan, spent, expected):
    assert screens.state(D(plan), D(spent)) == expected


@pytest.mark.parametrize("part,whole,expected", [
    ("1", "8", 13), ("3", "8", 38), ("1", "200", 1), ("1", "300", 0), ("2", "3", 67), ("0", "5", 0),
    ("5", "5", 100), ("7", "5", 140), ("-1", "8", -13),
])
def test_percent_half_up(part, whole, expected):
    result = screens.percent(D(part), D(whole))
    assert result == expected and isinstance(result, int)


def test_percent_of_zero_is_none():
    assert screens.percent(D("5"), D("0")) is None
    assert screens.percent(D("0"), D("0")) is None


@pytest.mark.parametrize("left,days,expected", [
    ("100", 3, "33.33"), ("10", 8, "1.25"), ("5", 8, "0.63"), ("-1", 8, "-0.13"), ("200", 3, "66.67"),
    ("-100", 3, "-33.33"),
])
def test_per_day_left_half_up(left, days, expected):
    assert screens.per_day_left(D(left), days) == D(expected)


def test_per_day_left_none_without_days():
    assert screens.per_day_left(D("100"), None) is None
    assert screens.per_day_left(D("100"), 0) is None


# ---- This cycle ----------------------------------------------------------------------------------------------


def test_cycle_headline_open_and_closed():
    data = scenario()
    h = screens.cycle_screen(data, "2026-01", "UAH").headline
    assert (h.month, h.start, h.end, h.open, h.day, h.days_total, h.days_left) == (
        "2026-01", date(2026, 1, 1), None, True, 12, 31, 10)
    c = screens.cycle_screen(data, "2025-12", "UAH").headline
    assert (c.month, c.start, c.end, c.open, c.day, c.days_total, c.days_left) == (
        "2025-12", date(2025, 12, 1), date(2025, 12, 31), False, None, 31, 0)


def test_cycle_headline_day_is_at_least_one():
    data = make([], summaries=(summary("2026-01", date(2026, 1, 20), None, days_total=30, days_left=30),))
    assert screens.cycle_screen(data, "2026-01", "UAH").headline.day == 1
    on_start = make([], summaries=(summary("2026-01", date(2026, 1, 12), None, days_total=30, days_left=30),))
    assert screens.cycle_screen(on_start, "2026-01", "UAH").headline.day == 1


def test_cycle_stats_uah():
    s = screens.cycle_screen(scenario(), "2026-01", "UAH").stats
    assert s == screens.Stats(
        income=D("5200"), income_count=2, plan=D("1800"), plan_categories=3, spent=D("1190.50"),
        spent_pct_of_plan=66, left=D("609.50"), per_day_left=D("60.95"))


def test_cycle_stats_usd_and_all():
    data = scenario()
    usd = screens.cycle_screen(data, "2026-01", "USD").stats
    assert (usd.income, usd.income_count, usd.plan, usd.plan_categories, usd.spent, usd.left) == (
        D("0"), 0, D("60"), 2, D("2.00"), D("58.00"))
    assert usd.spent_pct_of_plan == 3 and usd.per_day_left == D("5.80")
    ledger = [e for e in data.ledger if e.transaction_id not in ("t8", "t9", "t12", "t13")]
    all_data = make([e if e.amount_uah is not None else e for e in ledger], data.plan_lines, fx=data.fx_rates)
    a = screens.cycle_screen(all_data, "2026-01", "ALL").stats
    assert a.income == D("5200") and a.spent == D("1190.50") + D("80") and a.plan == D("1800") + D("2400")
    assert a.plan_categories == 3


def test_cycle_stats_percent_none_without_plan_and_per_day_none_for_closed():
    data = make([entry("t1", amount="-10")])
    s = screens.cycle_screen(data, "2026-01", "UAH").stats
    assert s.spent_pct_of_plan is None and s.plan == D("0") and s.left == D("-10") and s.plan_categories == 0
    closed = screens.cycle_screen(scenario(), "2025-12", "UAH").stats
    assert closed.per_day_left is None


def test_cycle_categories_and_subcategories():
    cats = screens.cycle_screen(scenario(), "2026-01", "UAH").categories
    assert [c.category for c in cats] == ["Rent", "Food", "Fun", "Travel"]
    rent, food, fun, travel = cats
    assert (rent.plan, rent.spent, rent.left, rent.state, rent.count) == (D("1000"), D("1000"), D("0"), "near", 1)
    assert (food.plan, food.spent, food.left, food.state, food.count) == (D("300"), D("180.50"), D("119.50"), "ok", 4)
    assert (fun.plan, fun.spent, fun.left, fun.state, fun.count) == (D("0"), D("10"), D("-10"), "unplanned", 1)
    assert (travel.plan, travel.spent, travel.left, travel.state, travel.count) == (D("500"), D("0"), D("500"), "ok", 0)
    assert food.subcategories == (
        screens.SubLine("Cafe", D("200"), D("130.50"), D("69.50"), "ok", 3),
        screens.SubLine(None, D("100"), D("50"), D("50"), "ok", 1),
    )
    assert rent.subcategories == (screens.SubLine(None, D("1000"), D("1000"), D("0"), "near", 1),)


def test_cycle_category_over_state_and_tie_order():
    ledger = [entry("a", category="Zed", amount="-50"), entry("b", category="Abe", amount="-50"),
              entry("c", category="Mid", sub="x", amount="-5"), entry("d", category="Mid", amount="-5"),
              entry("e", category="Mid", sub="a", amount="-5"), entry("f", category="Over", amount="-150")]
    plan = [line("2026-01", "Over", "", "100")]
    cats = screens.cycle_screen(make(ledger, plan), "2026-01", "UAH").categories
    assert [c.category for c in cats] == ["Over", "Abe", "Zed", "Mid"]
    assert cats[0].state == "over"
    assert [s.subcategory for s in cats[3].subcategories] == [None, "a", "x"]


def test_cycle_subcategory_order_is_spent_desc_first():
    ledger = [entry("a", sub="small", amount="-1"), entry("b", sub="big", amount="-9"), entry("c", amount="-5")]
    cats = screens.cycle_screen(make(ledger), "2026-01", "UAH").categories
    assert [s.subcategory for s in cats[0].subcategories] == ["big", None, "small"]


def test_cycle_pie_without_other():
    pie = screens.cycle_screen(scenario(), "2026-01", "UAH").pie
    assert pie == (screens.PieSlice("Rent", D("1000"), 84), screens.PieSlice("Food", D("180.50"), 15),
                   screens.PieSlice("Fun", D("10"), 1))


def test_cycle_pie_top_five_and_other():
    ledger = [entry(f"t{i}", category=f"C{i}", amount=f"-{10 * i}") for i in range(1, 8)]
    ledger.append(entry("neg", category="Refund", amount="40", direction="reimbursement"))
    pie = screens.cycle_screen(make(ledger), "2026-01", "UAH").pie
    assert [p.label for p in pie] == ["C7", "C6", "C5", "C4", "C3", "Other"]
    assert pie[-1].spent == D("30") and pie[-1].share_pct == 11
    assert [p.share_pct for p in pie] == [25, 21, 18, 14, 11, 11]
    exactly_five = [entry(f"t{i}", category=f"C{i}", amount=f"-{10 * i}") for i in range(1, 6)]
    assert [p.label for p in screens.cycle_screen(make(exactly_five), "2026-01", "UAH").pie] == ["C5", "C4", "C3", "C2", "C1"]


def test_cycle_pie_counts_a_spend_of_exactly_one():
    pie = screens.cycle_screen(make([entry("a", category="Tiny", amount="-1")]), "2026-01", "UAH").pie
    assert pie == (screens.PieSlice("Tiny", D("1"), 100),)


def test_cycle_coming_up_includes_a_line_with_exactly_one_left():
    up = screens.cycle_screen(make([], [line("2026-01", "Food", "", "1")]), "2026-01", "UAH").coming_up
    assert [(u.category, u.left) for u in up] == [("Food", D("1"))]


def test_categories_subcategories_sort_by_name_not_spend():
    names = [f"s{i}" for i in range(8)]
    ledger = [entry(f"t{i}", sub=n, amount=f"-{9 - i}") for i, n in enumerate(names)] + [entry("n", amount="-1")]
    c = screens.categories_screen(make(ledger), "2026-01", "UAH")
    assert [s.subcategory for s in c.categories[0].subcategories] == [None, *names]


def test_cycle_pie_empty_without_positive_spending():
    assert screens.cycle_screen(make([]), "2026-01", "UAH").pie == ()


def test_cycle_coming_up_order_and_filter():
    up = screens.cycle_screen(scenario(), "2026-01", "UAH").coming_up
    assert up == (
        screens.ComingUp("Travel", None, D("500"), D("0"), D("500")),
        screens.ComingUp("Food", "Cafe", D("200"), D("130.50"), D("69.50")),
        screens.ComingUp("Food", None, D("100"), D("50"), D("50")),
    )


def test_cycle_coming_up_top_five_ties_and_over_lines_out():
    plan = [line("2026-01", c, s, "100") for c, s in
            [("B", ""), ("A", "z"), ("A", ""), ("A", "b"), ("C", ""), ("D", ""), ("E", ""), ("Over", "")]]
    ledger = [entry("o", category="Over", amount="-150")]
    up = screens.cycle_screen(make(ledger, plan), "2026-01", "UAH").coming_up
    assert [(u.category, u.subcategory) for u in up] == [("A", None), ("A", "b"), ("A", "z"), ("B", None), ("C", None)]


def test_cycle_coming_up_ties_break_by_subcategory_name():
    plan = [line("2026-01", "A", f"s{i}", "100") for i in range(8)]
    up = screens.cycle_screen(make([], plan), "2026-01", "UAH").coming_up
    assert [u.subcategory for u in up] == ["s0", "s1", "s2", "s3", "s4"]


def test_cycle_coming_up_is_the_plan_only():
    ledger = [entry("a", category="Unplanned", amount="-5")]
    assert screens.cycle_screen(make(ledger), "2026-01", "UAH").coming_up == ()


def test_cycle_to_review_rows():
    data = scenario()
    review = screens.cycle_screen(data, "2026-01", "UAH").to_review
    assert [r.transaction_id for r in review] == ["t8", "t7"]
    r = review[0]
    assert (r.part, r.date, r.description, r.account, r.category, r.subcategory, r.amount, r.currency,
            r.amount_uah, r.mcc) == (0, date(2026, 1, 9), "desc t8", "Main", "Food", None, D("-77"), "UAH", D("-77"), None)
    assert screens.cycle_screen(data, "2026-01", "USD").to_review == review  # every currency, any view


def test_cycle_to_review_order_and_mcc():
    ledger = [entry("b", status="unresolved", day=5, part=1), entry("b", status="unresolved", day=5, part=0),
              entry("a", status="unresolved", day=5), entry("z", status="unresolved", day=9),
              entry("o", status="unresolved", day=1)]
    review = screens.cycle_screen(make(ledger, mcc=5411), "2026-01", "UAH").to_review
    assert [(r.transaction_id, r.part) for r in review] == [("z", 0), ("a", 0), ("b", 0), ("b", 1), ("o", 0)]
    assert review[0].mcc == "5411"


def test_cycle_unknown_month_is_a_lookup_error():
    with pytest.raises(LookupError, match="no such month"):
        screens.cycle_screen(scenario(), "2030-01", "UAH")


def test_cycle_all_view_refuses_an_unconverted_spent_row():
    data = make([entry("u", currency="USD", uah=None)])
    with pytest.raises(BuildRefused, match="not converted to UAH"):
        screens.cycle_screen(data, "2026-01", "ALL")


def test_cycle_all_view_refuses_a_usd_plan_without_a_rate_on_the_cycle_start():
    data = make([], [line("2026-01", "Food", "", "10", "USD")], fx=[official(2, "40")])
    with pytest.raises(BuildRefused, match="no official rate on or before 2026-01-01"):
        screens.cycle_screen(data, "2026-01", "ALL")


# ---- resolve_month and meta ----------------------------------------------------------------------------------


def test_resolve_month():
    data = scenario()
    assert screens.resolve_month(data, None) == "2026-01"
    assert screens.resolve_month(data, "2025-12") == "2025-12"
    with pytest.raises(LookupError, match="no such month"):
        screens.resolve_month(data, "2030-01")


def test_resolve_month_none_without_an_open_cycle():
    closed = make([], summaries=(summary("2025-12", date(2025, 12, 1), date(2025, 12, 31), days_total=31, days_left=0),))
    with pytest.raises(LookupError, match="no such month"):
        screens.resolve_month(closed, None)
    with pytest.raises(LookupError, match="no such month"):
        screens.resolve_month(make([], summaries=()), None)


def test_meta():
    m = screens.meta(scenario())
    assert m == screens.Meta(("2026-01", "2025-12", "2025-11"), "2026-01", ("Food", "Rent"), 2, date(2026, 1, 12))
    unsorted = make([], categories=("b", "a"), summaries=(summary("2025-12", date(2025, 12, 1), date(2025, 12, 31)),))
    m2 = screens.meta(unsorted)
    assert m2.open_month is None and m2.to_review_count == 0 and m2.categories == ("a", "b") and m2.months == ("2025-12",)
    assert screens.meta(make([], summaries=())).months == ()


def test_meta_review_count_is_the_open_month_only():
    ledger = [entry("a", status="unresolved"), entry("b", status="unresolved", month="2025-12", date_month=12),
              entry("c", status="kept"), entry("d", status="unresolved", month=None)]
    assert screens.meta(make(ledger)).to_review_count == 1
    closed = make(ledger, summaries=(summary("2025-12", date(2025, 12, 1), date(2025, 12, 31)),))
    assert screens.meta(closed).to_review_count == 0


# ---- Months --------------------------------------------------------------------------------------------------


def _closed_months(n):
    out = []
    for i in range(n):
        month = f"2025-{i + 1:02d}"
        out.append(summary(month, date(2025, i + 1, 1), date(2025, i + 1, 28), days_total=28, days_left=0))
    out.append(summary("2026-01", date(2026, 1, 1), None, days_total=28, days_left=5))
    return tuple(out)


def test_months_overview_rows_newest_first():
    ov = screens.months_screen(scenario(), "UAH").overview
    assert [r.month for r in ov] == ["2026-01", "2025-12", "2025-11"]
    assert ov[0] == screens.OverviewRow("2026-01", True, D("5200"), D("1800"), D("1190.50"), D("4009.50"), 10)
    assert ov[1] == screens.OverviewRow("2025-12", False, D("0"), D("7"), D("5"), D("-5"), 0)
    assert ov[2] == screens.OverviewRow("2025-11", False, D("0"), D("0"), D("0"), D("0"), 0)


def test_months_averages_are_over_closed_cycles_only():
    ledger = [entry("a", month="2025-11", amount="-10", date_month=11), entry("b", month="2025-12", amount="-30", date_month=12),
              entry("i", month="2025-12", category="Salary", amount="100", direction="income", date_month=12),
              entry("o", month="2026-01", amount="-999")]
    plan = [line("2025-11", "Food", "", "4"), line("2025-12", "Food", "", "8"), line("2026-01", "Food", "", "1000")]
    avg = screens.months_screen(make(ledger, plan), "UAH").averages
    assert avg == screens.Averages(D("50"), D("6"), D("20"), D("30"), 2)


def test_months_averages_take_the_last_six_closed_newest_first():
    ledger = [entry(f"m{i}", month=f"2025-{i:02d}", amount=f"-{10 * i}", date_month=i) for i in range(1, 9)]
    data = make(ledger, summaries=_closed_months(8))
    avg = screens.months_screen(data, "UAH").averages
    assert avg.cycles_counted == 6
    assert avg.spent == D("55")  # months 3..8: (30+40+50+60+70+80)/6
    assert avg.balance == D("-55") and avg.income == D("0") and avg.plan == D("0")
    seven = make(ledger[:7], summaries=_closed_months(7))
    assert screens.months_screen(seven, "UAH").averages.cycles_counted == 6
    five = make(ledger[:5], summaries=_closed_months(5))
    assert screens.months_screen(five, "UAH").averages.cycles_counted == 5


def test_months_averages_with_no_closed_cycle_are_zero():
    data = make([], summaries=(summary("2026-01", date(2026, 1, 1), None, days_total=30, days_left=5),))
    assert screens.months_screen(data, "UAH").averages == screens.Averages(D("0"), D("0"), D("0"), D("0"), 0)


def test_months_averages_are_not_rounded():
    ledger = [entry("a", month="2025-11", amount="-10", date_month=11), entry("b", month="2025-12", amount="-10", date_month=12),
              entry("c", month="2025-12", amount="-1", date_month=12)]
    closed = tuple(summary(m, date(2025, int(m[5:]), 1), date(2025, int(m[5:]), 28)) for m in ("2025-10", "2025-11", "2025-12"))
    third = make(ledger, summaries=closed + (summary("2026-01", date(2026, 1, 1), None),))
    assert screens.months_screen(third, "UAH").averages.spent == D("21") / 3


def test_months_history_grid():
    h = screens.months_screen(scenario(), "UAH").history
    assert h.months == ("2025-11", "2025-12")
    assert h.rows == (screens.HistoryRow("Food", (
        screens.HistoryCell("2025-11", D("0"), D("0"), 0), screens.HistoryCell("2025-12", D("5"), D("7"), 1))),)


def test_months_history_rows_by_name_and_plan_only_categories():
    ledger = [entry("a", category="Zed", month="2025-11", amount="-3", date_month=11),
              entry("b", category="Abe", month="2025-12", sub="x", amount="-4", date_month=12),
              entry("c", category="Abe", month="2025-12", amount="-6", date_month=12)]
    plan = [line("2025-11", "Mid", "", "9"), line("2026-01", "Open", "", "1")]
    h = screens.months_screen(make(ledger, plan), "UAH").history
    assert [r.category for r in h.rows] == ["Abe", "Mid", "Zed"]
    abe = h.rows[0]
    assert abe.cells == (screens.HistoryCell("2025-11", D("0"), D("0"), 0), screens.HistoryCell("2025-12", D("10"), D("0"), 2))
    assert h.rows[1].cells[0] == screens.HistoryCell("2025-11", D("0"), D("9"), 0)


def test_months_all_view():
    data = scenario()
    ledger = [e for e in data.ledger if e.transaction_id not in ("t8", "t9", "t12")]
    ov = screens.months_screen(make(ledger, data.plan_lines, fx=data.fx_rates), "ALL").overview
    assert ov[0].spent == D("1190.50") + D("80") and ov[0].plan == D("1800") + D("2400")


# ---- Transactions --------------------------------------------------------------------------------------------


def test_transactions_groups_rows_and_totals():
    t = screens.transactions_screen(scenario(), "2026-01", "UAH", None, None)
    assert t.month == "2026-01"
    assert [(g.category, g.subcategory, g.count) for g in t.groups] == [
        (None, None, 1), ("Food", None, 1), ("Food", "Cafe", 3), ("Fun", None, 1), ("Rent", None, 1),
        ("Salary", None, 1)]
    cafe = t.groups[2]
    assert cafe.total == D("130.50")
    assert [r.transaction_id for r in cafe.rows] == ["t11", "t2", "t1"]
    assert t.groups[0].total == D("0") and t.groups[5].total == D("0")  # uncategorised and income rows are not spending
    assert [r.transaction_id for r in t.to_review] == ["t8", "t7"]


def test_transactions_usd_and_all_views():
    data = scenario()
    usd = screens.transactions_screen(data, "2026-01", "USD", None, None)
    assert [(g.category, g.count, g.total) for g in usd.groups] == [("Food", 1, D("2.00"))]
    ledger = [e for e in data.ledger if e.transaction_id != "t9"]
    all_ = screens.transactions_screen(make(ledger, data.plan_lines), "2026-01", "ALL", None, None)
    assert sum(g.count for g in all_.groups) == 8
    cafe = [g for g in all_.groups if g.subcategory == "Cafe"][0]
    assert cafe.total == D("130.50") + D("80") and cafe.count == 4


def test_transactions_all_view_refuses_an_unconverted_spent_row():
    with pytest.raises(BuildRefused):
        screens.transactions_screen(make([entry("u", currency="USD", uah=None)]), "2026-01", "ALL", None, None)


def test_transactions_all_view_shows_unconverted_income_without_a_value():
    data = make([entry("u", category="Salary", currency="USD", direction="income", uah=None)])
    t = screens.transactions_screen(data, "2026-01", "ALL", None, None)
    assert t.groups[0].rows[0].amount_uah is None


def test_transactions_status_and_month_filters():
    ledger = [entry("k", amount="-1"), entry("u", amount="-2", status="unresolved"), entry("x", amount="-3", status="excluded"),
              entry("o", amount="-4", month="2025-12", date_month=12), entry("n", amount="-5", month=None)]
    t = screens.transactions_screen(make(ledger), "2026-01", "UAH", None, None)
    assert [r.transaction_id for g in t.groups for r in g.rows] == ["k"]


def test_transactions_category_and_text_filters():
    ledger = [entry("a", category="Food", amount="-1"), entry("b", category="Rent", amount="-2"),
              entry("c", category="Food", amount="-3")]
    data = make(ledger, comments={"c": "Big COFFEE"})
    by_cat = screens.transactions_screen(data, "2026-01", "UAH", "Food", None)
    assert [r.transaction_id for g in by_cat.groups for r in g.rows] == ["a", "c"]
    assert [r.transaction_id for g in screens.transactions_screen(data, "2026-01", "UAH", None, "coffee").groups for r in g.rows] == ["c"]
    assert [r.transaction_id for g in screens.transactions_screen(data, "2026-01", "UAH", None, "DESC A").groups for r in g.rows] == ["a"]
    assert [r.transaction_id for g in screens.transactions_screen(data, "2026-01", "UAH", None, "sc b").groups for r in g.rows] == ["b"]
    both = screens.transactions_screen(data, "2026-01", "UAH", "Rent", "coffee")
    assert both.groups == ()
    assert len(screens.transactions_screen(data, "2026-01", "UAH", None, "").groups) == 2
    assert screens.transactions_screen(data, "2026-01", "UAH", "Nope", None).groups == ()
    assert screens.transactions_screen(data, "2026-01", "UAH", None, "zzz").groups == ()


def test_transactions_text_matches_across_description_and_comment_boundary():
    data = make([entry("a", amount="-1")], comments={"a": "world"})
    assert screens.transactions_screen(data, "2026-01", "UAH", None, "a world").groups != ()
    assert screens.transactions_screen(data, "2026-01", "UAH", None, "desca").groups == ()


def test_transactions_filters_do_not_touch_to_review():
    ledger = [entry("a", amount="-1"), entry("u", amount="-2", status="unresolved", category="Rent")]
    t = screens.transactions_screen(make(ledger), "2026-01", "UAH", "Food", "nothing")
    assert [r.transaction_id for r in t.to_review] == ["u"]


def test_transactions_row_order_date_desc_then_id_then_part():
    ledger = [entry("b", day=5, part=1), entry("b", day=5, part=0), entry("a", day=5), entry("z", day=9), entry("o", day=1)]
    t = screens.transactions_screen(make(ledger), "2026-01", "UAH", None, None)
    assert [(r.transaction_id, r.part) for r in t.groups[0].rows] == [("z", 0), ("a", 0), ("b", 0), ("b", 1), ("o", 0)]


def test_transactions_group_order_null_first_by_category_then_subcategory():
    ledger = [entry("a", category="B", sub="y"), entry("b", category="B", sub=None), entry("c", category="A", sub="z"),
              entry("d", category=None), entry("e", category="B", sub="a")]
    t = screens.transactions_screen(make(ledger), "2026-01", "UAH", None, None)
    assert [(g.category, g.subcategory) for g in t.groups] == [(None, None), ("A", "z"), ("B", None), ("B", "a"), ("B", "y")]


def test_transactions_unknown_month():
    with pytest.raises(LookupError, match="no such month"):
        screens.transactions_screen(scenario(), "2030-01", "UAH", None, None)


# ---- Plan ----------------------------------------------------------------------------------------------------


def _plan_data():
    plan = [line("2026-02", "Food", "Cafe", "10"), line("2026-02", "Food", "", "5"), line("2026-03", "Food", "Cafe", "20"),
            line("2026-02", "Rent", "", "100"), line("2026-01", "Rent", "", "999"), line("2025-12", "Rent", "", "888"),
            line("2026-03", "Travel", "", "7", "USD"), line("2026-02", "Travel", "", "9", "USD")]
    return make([], plan, fx=[official(1, "40")])


def test_plan_screen_grid_uah():
    p = screens.plan_screen(_plan_data(), "UAH")
    assert p.months == ("2026-02", "2026-03")
    assert [c.category for c in p.categories] == ["Food", "Rent"]
    food = p.categories[0]
    assert food.cells == (screens.PlanCell("2026-02", D("15")), screens.PlanCell("2026-03", D("20")))
    assert food.subcategories == (
        screens.PlanSub(None, (screens.PlanCell("2026-02", D("5")), screens.PlanCell("2026-03", D("0")))),
        screens.PlanSub("Cafe", (screens.PlanCell("2026-02", D("10")), screens.PlanCell("2026-03", D("20")))),
    )
    assert p.categories[1].cells == (screens.PlanCell("2026-02", D("100")), screens.PlanCell("2026-03", D("0")))
    assert p.total == (screens.PlanCell("2026-02", D("115")), screens.PlanCell("2026-03", D("20")))


def test_plan_screen_usd_and_all_use_the_open_cycle_start_for_future_months():
    data = _plan_data()
    usd = screens.plan_screen(data, "USD")
    assert [c.category for c in usd.categories] == ["Travel"]
    assert usd.total == (screens.PlanCell("2026-02", D("9")), screens.PlanCell("2026-03", D("7")))
    all_ = screens.plan_screen(data, "ALL")
    assert all_.total == (screens.PlanCell("2026-02", D("115") + 360), screens.PlanCell("2026-03", D("20") + 280))
    no_rate = make([], data.plan_lines, fx=[official(2, "40")])
    with pytest.raises(BuildRefused, match="no official rate on or before 2026-01-01"):
        screens.plan_screen(no_rate, "ALL")


def test_plan_screen_reference_month_is_the_latest_when_none_is_open():
    plan = [line("2025-12", "Food", "", "1"), line("2025-11", "Food", "", "2"), line("2026-01", "Food", "", "3")]
    closed = make([], plan, summaries=(summary("2025-11", date(2025, 11, 1), date(2025, 11, 30)),
                                      summary("2025-12", date(2025, 12, 1), date(2025, 12, 31))))
    p = screens.plan_screen(closed, "UAH")
    assert p.months == ("2026-01",) and p.total == (screens.PlanCell("2026-01", D("3")),)


def test_plan_screen_empty_without_cycles_or_later_months():
    assert screens.plan_screen(make([], [line("2026-02", "Food", "", "1")], summaries=()), "UAH") == screens.PlanScreen((), (), ())
    assert screens.plan_screen(make([], [line("2026-01", "Food", "", "1")]), "UAH") == screens.PlanScreen((), (), ())


# ---- Categories ----------------------------------------------------------------------------------------------


def test_categories_screen():
    c = screens.categories_screen(scenario(), "2026-01", "UAH")
    assert c.month == "2026-01"
    assert [x.category for x in c.categories] == ["Food", "Fun", "Rent", "Travel"]
    food = c.categories[0]
    assert (food.subcategory_count, food.spent, food.plan, food.count) == (2, D("180.50"), D("300"), 4)
    assert food.subcategories == (
        screens.CatSub(None, D("50"), D("100"), 1), screens.CatSub("Cafe", D("130.50"), D("200"), 3))
    assert c.categories[3] == screens.CatLine("Travel", 1, D("0"), D("500"), 0, (screens.CatSub(None, D("0"), D("500"), 0),))


def test_categories_screen_views_and_errors():
    data = scenario()
    usd = screens.categories_screen(data, "2026-01", "USD")
    assert [(x.category, x.spent, x.plan) for x in usd.categories] == [("Food", D("2.00"), D("10")), ("Travel", D("0"), D("50"))]
    with pytest.raises(LookupError, match="no such month"):
        screens.categories_screen(data, "2030-01", "UAH")
    other = screens.categories_screen(data, "2025-12", "UAH")
    assert [x.category for x in other.categories] == ["Food"] and other.categories[0].plan == D("7")


def test_all_view_plan_conversion_floors_to_cents():
    lines = [line("2026-01", "Food", "", "10", "USD")]
    assert screens.plan_total(lines, "2026-01", "ALL", date(2026, 1, 1), (official(1, "40.1267"),)) == D("401.26")


def test_all_view_prices_a_closed_month_on_its_own_cycle_start():
    data = make([], [line("2025-12", "Food", "", "10", "USD")], fx=(FxRate("o0", date(2025, 12, 1), D("30"), "official", "test"), official(1, "40")))
    assert screens.cycle_screen(data, "2025-12", "ALL").stats.plan == D("300.00")
