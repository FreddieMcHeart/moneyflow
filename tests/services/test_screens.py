"""services/screens: one snapshot per request, one function per route (MF-10/T1, spec 3.1 and 3.2).

The pure arithmetic is tested in tests/core/test_screens.py; here the seeded database goes in and the numbers
come out through the real storage reads, on both backends (MF-10/T5). Mock data only.
"""

import dataclasses
from datetime import date
from decimal import Decimal as D

import pytest
from bson import Decimal128

from moneyflow.core import screens as core
from moneyflow.core.cycles import build_cycles
from moneyflow.core.model import BuildRefused, LedgerEntry, PlanLine
from moneyflow.core.reports import month_summaries
from moneyflow.core.transfers import expand
from moneyflow.services import screens
from moneyflow.storage import store
from tests.core._builders import account, attribute_ruling, fx_rate, owner, tx
from tests.seed_ledger import seed_ledger
from tests.services import test_transfers

TODAY = date(2026, 2, 10)
CATEGORIES = ("Food", "Income", "Rent", "Transport")


def _e(tid, category, subcategory, amount, day, month=1, *, currency="UAH", status="kept", direction="expense",
       account_id="acc1", budget_month=None, uah="same", part=0):
    amount_uah = (D(amount) if currency == "UAH" else None) if uah == "same" else (None if uah is None else D(uah))
    return LedgerEntry(tid, part, date(2026, month, day), account_id, category, subcategory, D(amount), currency,
                       status, None, "rule:r", direction, None, budget_month or f"2026-{month:02d}", amount_uah,
                       None, None)


def _p(pid, month, category, subcategory, amount, currency="UAH"):
    return PlanLine(pid, month, category, subcategory, currency, D(amount), None, False)


def _facts():
    return (
        tx("pay1", account_id="inc", amount="1000.00", direction="income", description="Salary Jan", day=1),
        tx("pay2", account_id="inc", amount="2000.00", direction="income", description="Salary Feb", day=1, month=2),
        tx("j1", amount="120.50", description="Grocery Alpha", day=5),
        tx("j2", amount="30.00", description="Grocery Beta", day=6),
        tx("j3", amount="500.00", description="Rent Jan", day=2),
        dataclasses.replace(tx("j4", account_id="acc_usd", amount="10.00", currency="USD", description="Online", day=7)),
        tx("g1", amount="15.00", description="Mystery Jan", day=20),
        tx("f1", amount="200.00", description="Grocery Gamma", comment="Big COFFEE beans", day=3, month=2),
        dataclasses.replace(tx("f2", amount="50.25", description="Latte Shop", day=4, month=2), mcc=5812),
        tx("f3", amount="800.00", description="Rent Feb", day=2, month=2),
        tx("f4", amount="75.00", description="Mystery Feb", day=5, month=2),
        tx("f7", account_id="acc_usd", amount="3.00", currency="USD", description="Mystery USD", day=8, month=2),
        tx("f8", account_id="acc_usd", amount="2.00", currency="USD", description="Late arrival", day=9, month=2),
        tx("g2", amount="1.00", description="Late mystery", day=21),
        tx("f6", account_id="acc_usd", amount="5.00", currency="USD", description="Cafe Online", day=6, month=2),
    )


def _ledger():
    return (
        _e("pay1", "Income", None, "1000.00", 1, account_id="inc", direction="income"),
        _e("pay2", "Income", None, "2000.00", 1, 2, account_id="inc", direction="income"),
        _e("j1", "Food", "Groceries", "-120.50", 5), _e("j2", "Food", "Groceries", "-30.00", 6),
        _e("j3", "Rent", "Housing", "-500.00", 2),
        _e("j4", "Food", "Groceries", "-10.00", 7, currency="USD", account_id="acc_usd", uah="-420.00"),
        _e("g1", None, None, "-15.00", 20, status="unresolved"),
        _e("f1", "Food", "Groceries", "-200.00", 3, 2), _e("f2", "Food", "Cafe", "-50.25", 4, 2),
        _e("f3", "Rent", "Housing", "-800.00", 2, 2),
        _e("f4", None, None, "-75.00", 5, 2, status="unresolved"),
        _e("f7", None, None, "-3.00", 8, 2, status="unresolved", currency="USD", account_id="acc_usd", uah=None),
        _e("f6", "Food", "Cafe", "-5.00", 6, 2, currency="USD", account_id="acc_usd", uah="-210.00"),
    )


def _plan():
    return (
        _p("p1", "2026-01", "Food", "Groceries", "200.00"), _p("p2", "2026-01", "Rent", "Housing", "500.00"),
        _p("p3", "2026-02", "Food", "Groceries", "300.00"), _p("p4", "2026-02", "Food", "Cafe", "100.00"),
        _p("p5", "2026-02", "Rent", "Housing", "800.00"), _p("p6", "2026-02", "Transport", "Bus", "60.00"),
        _p("p7", "2026-02", "Food", "Cafe", "10.00", "USD"),
        _p("p10", "2026-01", "Food", "Groceries", "5.00", "USD"), _p("p8", "2026-03", "Food", "Groceries", "310.00"), _p("p9", "2026-03", "Food", "Groceries", "4.00", "USD"),
    )


def _rates():
    return (fx_rate(1, "40"), fx_rate(1, "42", month=2), fx_rate(2, "99", month=2), fx_rate(1, "45", month=3))


def store_ledger(store_conn, ledger):
    """The results as a rebuild stores them for these rows: a page finds its cycles in the summaries."""
    inputs = expand(store.load_inputs(store_conn, today=TODAY))
    seed_ledger(store_conn, ledger, summaries=month_summaries(ledger, build_cycles(list(ledger), inputs), inputs))


def seed(store_conn, *, plan=None, rates=None, ledger=None, colours=None):
    """Two cycles: 2026-01 closed (01-01..01-31), 2026-02 open from 02-01; today is 2026-02-10."""
    store.replace_imported(
        store_conn, owners=(owner(),),
        accounts=(dataclasses.replace(account("inc", role="income"), name="Salary"),
                  dataclasses.replace(account("acc1"), name="Card Main"),
                  dataclasses.replace(account("acc_usd", "USD"), name="Card USD")),
        transactions=_facts(), rules=(),
        rulings=(attribute_ruling("pay1", "2026-01"), attribute_ruling("pay2", "2026-02")),
        categories=CATEGORIES, fx_rates=_rates() if rates is None else rates,
        plan_lines=_plan() if plan is None else plan,
        category_colours={} if colours is None else colours)
    store_ledger(store_conn, _ledger() if ledger is None else ledger)


def unconvert(store_conn, entry_id):
    """A stored row with no hryvnia amount: a build refuses to save one, so the reader's refusal is set up by hand."""
    store_conn.db.ledger_entries.update_one({"_id": entry_id}, {"$set": {"amount_uah": None}})


def _cat(c):
    return (c.category, c.plan, c.spent, c.left, c.state, c.count)


def _sub(s):
    return (s.subcategory, s.plan, s.spent, s.left, s.state, s.count)


def _ids(rows):
    return [r.transaction_id for r in rows]


def _cycle(store_conn, month=None, view="UAH"):
    return screens.cycle(store_conn, today=TODAY, month=month, view=view)


def _txs(store_conn, month=None, view="UAH", category=None, text=None):
    return screens.transactions(store_conn, today=TODAY, month=month, view=view, category=category, text=text)


# ---------------------------------------------------------------- meta


def test_meta_lists_months_newest_first_and_counts_every_unresolved_row(store_conn):
    seed(store_conn)
    assert screens.meta(store_conn, today=TODAY) == core.Meta(
        months=("2026-02", "2026-01"), open_month="2026-02", categories=CATEGORIES, category_colours={}, to_review_count=3,
        today=TODAY, waiting_salaries=(), base_currency="UAH", currencies=("UAH", "USD"), months_by="salary")


def test_meta_of_an_empty_store(store_conn):
    assert screens.meta(store_conn, today=TODAY) == core.Meta(
        months=(), open_month=None, categories=(), category_colours={}, to_review_count=0, today=TODAY,
        waiting_salaries=(), base_currency="UAH", currencies=("UAH", "USD"), months_by="salary")


_COLOURS = {"Food": "#e8a87c", "Rent": "#8fb8de"}


def test_meta_carries_the_colour_map(store_conn):
    seed(store_conn, colours=_COLOURS)
    assert screens.meta(store_conn, today=TODAY).category_colours == _COLOURS


def test_every_request_reads_the_store_afresh(store_conn):
    seed(store_conn)
    assert screens.meta(store_conn, today=TODAY).to_review_count == 3
    again = _ledger() + (_e("g2", None, None, "-1.00", 21, status="unresolved"),)
    store_ledger(store_conn, again)
    assert screens.meta(store_conn, today=TODAY).to_review_count == 4


@pytest.mark.parametrize("call", [
    lambda c: _cycle(c, "2099-01"),
    lambda c: _txs(c, "2099-01"),
], ids=["cycle", "transactions"])
def test_unknown_month_raises_no_such_month(store_conn, call):
    seed(store_conn)
    with pytest.raises(screens.NoSuchMonth):
        call(store_conn)


def test_no_month_given_and_no_open_cycle_raises_no_such_month(store_conn):
    with pytest.raises(screens.NoSuchMonth):
        _cycle(store_conn)


# ---------------------------------------------------------------- This cycle


def test_cycle_defaults_to_the_open_month(store_conn):
    seed(store_conn)
    assert _cycle(store_conn).headline == core.Headline(
        "2026-02", date(2026, 2, 1), None, True, day=10, days_total=31, days_left=21)


def test_cycle_named_closed_month_headline_and_stats(store_conn):
    seed(store_conn)
    screen = _cycle(store_conn, "2026-01")
    assert screen.headline == core.Headline(
        "2026-01", date(2026, 1, 1), date(2026, 1, 31), False, day=31, days_total=31, days_left=0)
    assert screen.stats == core.Stats(
        income=D("1000.00"), income_count=1, plan=D("700.00"), plan_categories=2, spent=D("650.50"),
        spent_pct_of_plan=93, left=D("49.50"), per_day_left=None)


def test_cycle_stats_of_the_open_month(store_conn):
    seed(store_conn)
    assert _cycle(store_conn).stats == core.Stats(
        income=D("2000.00"), income_count=1, plan=D("1260.00"), plan_categories=3, spent=D("1050.25"),
        spent_pct_of_plan=83, left=D("209.75"), per_day_left=D("9.99"))


def test_cycle_categories_by_spent_with_their_subcategories(store_conn):
    seed(store_conn)
    cats = _cycle(store_conn).categories
    assert [_cat(c) for c in cats] == [
        ("Rent", D("800.00"), D("800.00"), D("0.00"), "near", 1),
        ("Food", D("400.00"), D("250.25"), D("149.75"), "ok", 2),
        ("Transport", D("60.00"), D("0"), D("60.00"), "ok", 0)]
    assert [_sub(s) for s in cats[1].subcategories] == [
        ("Groceries", D("300.00"), D("200.00"), D("100.00"), "ok", 1),
        ("Cafe", D("100.00"), D("50.25"), D("49.75"), "ok", 1)]


def test_cycle_pie_has_a_slice_per_category_that_spent(store_conn):
    seed(store_conn)
    assert _cycle(store_conn).pie == (core.PieSlice("Rent", D("800.00"), 76), core.PieSlice("Food", D("250.25"), 24))


def seed_days(store_conn, month="2026-02"):
    """The seed has no due days: set them on top of it, so other users of seed() see no change."""
    for category, subcategory, day in (("Food", "Groceries", 20), ("Food", "Cafe", 10), ("Transport", "Bus", 5)):
        store.set_due_day(store_conn, month, category, subcategory, day, False)


def test_cycle_coming_up_is_the_dated_lines_by_due_date(store_conn):
    seed(store_conn)
    seed_days(store_conn)
    screen = _cycle(store_conn)
    assert [(c.category, c.subcategory, c.plan, c.spent, c.left, c.due, c.days) for c in screen.coming_up] == [
        ("Transport", "Bus", D("60.00"), D("0"), D("60.00"), date(2026, 2, 5), -5),
        ("Food", "Cafe", D("100.00"), D("50.25"), D("49.75"), date(2026, 2, 10), 0),
        ("Food", "Groceries", D("300.00"), D("200.00"), D("100.00"), date(2026, 2, 20), 10)]
    assert (screen.due_left, screen.due_set, screen.bank_to) == (D("209.75"), True, date(2026, 2, 9))


def test_cycle_to_review_lists_unresolved_rows_of_every_currency_newest_first(store_conn):
    seed(store_conn)
    assert _cycle(store_conn).to_review == (
        core.TxRow("f7", 0, date(2026, 2, 8), "Mystery USD", "Card USD", None, None, D("-3.00"), "USD", None, None,
                   True, False, salary=False),
        core.TxRow("f4", 0, date(2026, 2, 5), "Mystery Feb", "Card Main", None, None, D("-75.00"), "UAH", D("-75.00"),
                   None, True, False, salary=False))
    assert _ids(_cycle(store_conn, "2026-01").to_review) == ["g1"]


def test_cycle_usd_view_counts_only_dollar_rows(store_conn):
    seed(store_conn)
    screen = _cycle(store_conn, view="USD")
    assert screen.stats == core.Stats(
        income=D("0"), income_count=0, plan=D("10.00"), plan_categories=1, spent=D("5.00"), spent_pct_of_plan=50,
        left=D("5.00"), per_day_left=D("0.24"))
    assert [_cat(c) for c in screen.categories] == [("Food", D("10.00"), D("5.00"), D("5.00"), "ok", 1)]
    assert _ids(screen.to_review) == ["f7", "f4"]


def test_cycle_all_view_sums_hryvnia_values_and_converts_plan_at_the_cycle_start_rate(store_conn):
    seed(store_conn)
    stats = _cycle(store_conn, view="ALL").stats
    # spent 200 + 50.25 + 800 + 210 (the USD row's amount_uah); plan 1260 + 10 USD x 42 (the rate on 2026-02-01, not 99)
    assert (stats.spent, stats.plan, stats.left, stats.income) == (D("1260.25"), D("1680.00"), D("419.75"), D("2000.00"))
    assert (stats.spent_pct_of_plan, stats.per_day_left) == (75, D("19.99"))


def test_cycle_all_view_uses_the_rate_of_each_cycles_own_start(store_conn):
    seed(store_conn)
    # 2026-01: plan 700 + 5 USD x 40 (the rate on 2026-01-01)
    assert _cycle(store_conn, "2026-01", "ALL").stats.plan == D("900.00")


def test_all_view_refuses_a_kept_row_not_converted_to_hryvnia(store_conn):
    ledger = _ledger() + (_e("f8", "Food", "Cafe", "-2.00", 9, 2, currency="USD", account_id="acc_usd", uah="-80.00"),)
    seed(store_conn, ledger=ledger)
    unconvert(store_conn, "f8|0")
    with pytest.raises(BuildRefused, match="not converted to UAH"):
        _txs(store_conn, view="ALL")


def test_all_view_refuses_a_usd_plan_line_with_no_official_rate_on_the_cycle_start(store_conn):
    seed(store_conn, rates=(fx_rate(2, "99", month=2),))
    with pytest.raises(BuildRefused, match="no official rate"):
        _cycle(store_conn, view="ALL")


def test_uah_view_needs_no_rate(store_conn):
    seed(store_conn, rates=())
    assert _cycle(store_conn).stats.plan == D("1260.00")


# ---------------------------------------------------------------- Months


def test_months_averages_cover_closed_cycles_only(store_conn):
    seed(store_conn)
    assert screens.months(store_conn, today=TODAY, view="UAH").averages == core.Averages(
        income=D("1000.00"), plan=D("700.00"), spent=D("650.50"), balance=D("349.50"), cycles_counted=1)


def test_months_overview_newest_first(store_conn):
    seed(store_conn)
    assert screens.months(store_conn, today=TODAY, view="UAH").overview == (
        core.OverviewRow("2026-02", True, D("2000.00"), D("1260.00"), D("1050.25"), D("949.75"), 21),
        core.OverviewRow("2026-01", False, D("1000.00"), D("700.00"), D("650.50"), D("349.50"), 0))


def test_months_history_has_a_row_per_category_and_a_cell_per_month(store_conn):
    seed(store_conn)
    history = screens.months(store_conn, today=TODAY, view="UAH").history
    assert history.months == ("2026-01", "2026-02")
    assert [r.category for r in history.rows] == ["Food", "Rent", "Transport"]
    assert history.rows[0].cells == (
        core.HistoryCell("2026-01", D("150.50"), D("200.00"), 2), core.HistoryCell("2026-02", D("250.25"), D("400.00"), 2))
    assert history.rows[2].cells == (
        core.HistoryCell("2026-01", D("0"), D("0"), 0), core.HistoryCell("2026-02", D("0"), D("60.00"), 0))


def test_months_all_view(store_conn):
    seed(store_conn)
    screen = screens.months(store_conn, today=TODAY, view="ALL")
    assert screen.averages == core.Averages(
        income=D("1000.00"), plan=D("900.00"), spent=D("1070.50"), balance=D("-70.50"), cycles_counted=1)
    assert len(screen.overview) == 2 and len(screen.history.rows) == 3
    assert screen.overview[0] == core.OverviewRow("2026-02", True, D("2000.00"), D("1680.00"), D("1260.25"), D("739.75"), 21)
    assert screen.history.rows[0].cells[1] == core.HistoryCell("2026-02", D("460.25"), D("820.00"), 3)


# ---------------------------------------------------------------- Transactions


def _groups(screen):
    return [(g.category, g.subcategory, g.count, g.total, _ids(g.rows)) for g in screen.groups if g.category != "Income"]


def test_transactions_default_to_the_open_month_grouped_by_category_and_subcategory(store_conn):
    seed(store_conn)
    screen = _txs(store_conn)
    assert screen.month == "2026-02"
    assert _groups(screen) == [
        ("Food", "Cafe", 1, D("50.25"), ["f2"]), ("Food", "Groceries", 1, D("200.00"), ["f1"]),
        ("Rent", "Housing", 1, D("800.00"), ["f3"])]
    assert _ids(screen.to_review) == ["f7", "f4"]


def test_transactions_row_carries_account_name_and_mcc(store_conn):
    seed(store_conn)
    groups = _txs(store_conn).groups
    assert len(groups) == 4 and len(groups[0].rows) == 1
    assert groups[0].rows[0] == core.TxRow("f2", 0, date(2026, 2, 4), "Latte Shop", "Card Main", "Food", "Cafe", D("-50.25"), "UAH",
                             D("-50.25"), "5812", True, False, salary=False)


def test_transactions_all_view_adds_the_dollar_rows_newest_first(store_conn):
    seed(store_conn)
    groups = _groups(_txs(store_conn, view="ALL"))
    assert len(groups) == 3
    assert groups[0] == ("Food", "Cafe", 2, D("260.25"), ["f6", "f2"])


def test_transactions_usd_view_keeps_dollar_rows_only(store_conn):
    seed(store_conn)
    assert _groups(_txs(store_conn, view="USD")) == [("Food", "Cafe", 1, D("5.00"), ["f6"])]


def test_transactions_named_month(store_conn):
    seed(store_conn)
    screen = _txs(store_conn, "2026-01")
    assert (screen.month, _ids(screen.to_review)) == ("2026-01", ["g1"])
    assert _groups(screen) == [("Food", "Groceries", 2, D("150.50"), ["j2", "j1"]), ("Rent", "Housing", 1, D("500.00"), ["j3"])]


@pytest.mark.parametrize("text, ids", [("coffee", ["f1"]), ("LATTE", ["f2"]), ("shop", ["f2"]), ("nothing like it", [])])
def test_transactions_text_is_a_case_insensitive_substring_of_description_and_comment(store_conn, text, ids):
    seed(store_conn)
    screen = _txs(store_conn, text=text)
    assert screen.month == "2026-02"
    assert [r for g in screen.groups for r in _ids(g.rows)] == ids


def test_transactions_category_filter(store_conn):
    seed(store_conn)
    assert _groups(_txs(store_conn, category="Rent")) == [("Rent", "Housing", 1, D("800.00"), ["f3"])]


# ---------------------------------------------------------------- Plan and Categories


def test_plan_ahead_lists_months_after_the_open_one(store_conn):
    seed(store_conn)
    screen = screens.plan(store_conn, today=TODAY, view="UAH")
    assert screen.months == ("2026-02", "2026-03")
    assert screen.open_month == "2026-02"
    assert [(c.category, c.cells) for c in screen.categories][0] == (
        "Food", (core.PlanCell("2026-02", D("400.00")), core.PlanCell("2026-03", D("310.00"), change=D("-90.00"))))
    assert [(s.subcategory, s.cells) for s in screen.categories[0].subcategories] == [
        ("Cafe", (core.PlanCell("2026-02", D("100.00")), core.PlanCell("2026-03", D("0"), "UAH", None, change=D("-100.00")))),
        ("Groceries", (core.PlanCell("2026-02", D("300.00"), "UAH", D("300.00")), core.PlanCell("2026-03", D("310.00"), change=D("10.00"))))]
    assert screen.total == (core.PlanCell("2026-02", D("1260.00")), core.PlanCell("2026-03", D("310.00")))


def test_plan_ahead_all_view_converts_at_the_rate_on_the_first_of_a_month_with_no_cycle(store_conn):
    seed(store_conn)
    total = screens.plan(store_conn, today=TODAY, view="ALL").total
    assert total[1:] == (core.PlanCell("2026-03", D("706.00")),)  # 310 + 4 x 99, latest official on or before today


def test_plan_ahead_with_no_later_month_shows_the_latest_plan_month(store_conn):
    seed(store_conn, plan=tuple(p for p in _plan() if p.budget_month != "2026-03"))
    screen = screens.plan(store_conn, today=TODAY, view="UAH")
    assert screen.months == ("2026-02",)
    assert screen.total == (core.PlanCell("2026-02", D("1260.00")),)
    assert [c.category for c in screen.categories] == ["Food", "Rent", "Transport"]


def test_categories_are_every_category_seen_with_every_subcategory_seen(store_conn):
    seed(store_conn)
    screen = screens.categories(store_conn, today=TODAY)
    assert screen == core.CategoriesScreen(categories=(
        core.CatEntry("Food", ("Cafe", "Groceries")), core.CatEntry("Income", (None,)),
        core.CatEntry("Rent", ("Housing",)), core.CatEntry("Transport", ("Bus",))))


def test_categories_list_a_subcategory_kept_only_outside_every_cycle(store_conn):
    stray = dataclasses.replace(_e("g2", "Food", "Stray", "-1.00", 21), budget_month=None)
    seed(store_conn, ledger=_ledger() + (stray,))
    result = screens.categories(store_conn, today=TODAY)
    assert {c.category: c.subcategories for c in result.categories}["Food"] == ("Cafe", "Groceries", "Stray")


def test_one_spent_figure_on_every_screen(store_conn):
    seed(store_conn)
    spent = D("1050.25")
    months = screens.months(store_conn, today=TODAY, view="UAH")
    txs = _txs(store_conn)
    assert len(months.overview) == 2
    assert _cycle(store_conn).stats.spent == months.overview[0].spent == spent
    assert sum(g.total for g in txs.groups if g.category != "Income") == spent


def test_categories_hide_a_subcategory_last_used_65_days_before_today_and_list_one_used_64_days_before(store_conn):
    old, fresh = date(2025, 12, 7), date(2025, 12, 8)  # 65 and 64 days before TODAY
    moved = {"j3": dataclasses.replace(_e("j3", "Rent", "Old", "-500.00", 2), date=old),
             "j2": dataclasses.replace(_e("j2", "Rent", "Fresh", "-30.00", 6), date=fresh)}
    seed(store_conn, ledger=tuple(moved.get(e.transaction_id, e) for e in _ledger()))
    assert (TODAY - old).days == 65 and (TODAY - fresh).days == 64
    result = screens.categories(store_conn, today=TODAY)
    assert {c.category: c.subcategories for c in result.categories}["Rent"] == ("Fresh", "Housing")


def test_screens_default_to_the_current_month_while_the_last_cycle_has_not_started(store_conn):
    seed(store_conn, plan=(*_plan(), _p("pd", "2026-01", "Transport", "Bus", "60.00")))
    store.set_due_day(store_conn, "2026-01", "Transport", "Bus", 25, False)
    today = date(2026, 1, 20)
    cycle = screens.cycle(store_conn, today=today, month=None, view="UAH")
    assert cycle.headline.month == "2026-01"
    assert [(c.category, c.subcategory, c.due) for c in cycle.coming_up] == [("Transport", "Bus", date(2026, 1, 25))]
    assert screens.meta(store_conn, today=today).open_month == "2026-01"
    assert screens.transactions(store_conn, today=today, month=None, view="UAH", category=None, text=None).month == "2026-01"


# ---------------------------------------------------------------- each page reads what is stored


def test_a_changed_stored_total_moves_this_cycle_and_months_and_not_transactions(store_conn):
    seed(store_conn)
    listed = _txs(store_conn)
    changed = store_conn.db.month_totals.update_one(
        {"_id": "2026-02"},
        {"$set": {"cells.$[cell].spent": Decimal128("-1050.25"), "cells.$[cell].spent_uah": Decimal128("-1050.25")}},
        array_filters=[{"cell.category": "Food", "cell.subcategory": "Cafe", "cell.currency": "UAH"}])
    assert changed.modified_count == 1
    assert _cycle(store_conn).stats.spent == D("2050.25")
    assert screens.months(store_conn, today=TODAY, view="UAH").overview[0].spent == D("2050.25")
    assert _txs(store_conn) == listed


def test_the_day_after_a_cycle_ends_the_next_one_is_open_with_no_rebuild(store_conn):
    seed(store_conn)
    last_day, next_day = date(2026, 1, 31), date(2026, 2, 1)
    assert screens.meta(store_conn, today=last_day).open_month == "2026-01"
    assert screens.meta(store_conn, today=next_day).open_month == "2026-02"
    assert screens.cycle(store_conn, today=next_day, month=None, view="UAH").headline == core.Headline(
        "2026-02", date(2026, 2, 1), None, True, day=1, days_total=31, days_left=30)


def test_a_transfer_with_no_note_is_not_found_by_searching_none(store_conn):
    test_transfers.seed(store_conn)
    transfer = test_transfers.record(store_conn, "cash", "alice", "200.00", note=None)

    def found(text):
        screen = screens.transactions(
            store_conn, today=test_transfers.TODAY, month="2026-01", view="UAH", category=None, text=text)
        return [r for g in screen.groups for r in _ids(g.rows)] + _ids(screen.to_review)

    assert f"transfer:{transfer.id}" in found(None)  # positive control: the row is on the page
    assert f"transfer:{transfer.id}" not in found("none")
