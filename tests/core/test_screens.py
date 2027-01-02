"""Screen numbers (MF-10/T1, spec 3.1): every definition, with a fixture where a wrong rule gives another number.

Mock data only. Money is compared as Decimal; the core never rounds money.
"""

import dataclasses
from collections import Counter
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from moneyflow.core import screens
from moneyflow.core.model import NO_SETTINGS, BuildRefused, FxRate, Ledger, LedgerEntry, PlanLine, Transaction
from moneyflow.core.reports import MonthSummary
from moneyflow.core.screens import (
    NoSuchMonth,
    TxRow,
    per_day_left,
    percent,
    plan_cells,
    PlanRate,
    plan_total,
    plan_value,
    state,
    value,
)
from moneyflow.core.totals import month_totals
from tests.core._builders import fx_rate, tx
from tests.settings_helpers import by_calendar

_SAME = object()


@dataclasses.dataclass(frozen=True)
class Data:
    """One test ledger with everything around it; the wrappers below turn it into what each builder takes."""

    ledger: Ledger
    plan_lines: tuple[PlanLine, ...]
    fx_rates: tuple[FxRate, ...]
    transactions: Mapping[str, Transaction]
    account_names: Mapping[str, str]
    summaries: tuple[MonthSummary, ...]
    categories: tuple[str, ...]
    category_colours: Mapping[str, str]
    subcategories: tuple[tuple[str, str, date], ...]
    category_ruling_owner: Mapping[str, str]
    today: date


def entry(
    tid: str = "t1",
    part: int = 0,
    day: int = 5,
    category: str | None = "Food",
    subcategory: str | None = None,
    amount: str = "-100.00",
    currency: str = "UAH",
    status: str = "kept",
    direction: str = "expense",
    month: str = "2026-01",
    amount_uah: object = _SAME,
    account_id: str = "acc1",
) -> LedgerEntry:
    uah = D(amount) if amount_uah is _SAME and currency == "UAH" else (None if amount_uah is _SAME else amount_uah)
    return LedgerEntry(
        transaction_id=tid, part=part, date=date(int(month[:4]), int(month[5:]), day), account_id=account_id,
        category=category, subcategory=subcategory, amount=D(amount), currency=currency,
        status=status,  # type: ignore[arg-type]
        reason=None, decided_by=None,
        direction=direction,  # type: ignore[arg-type]
        via=None, budget_month=month,
        amount_uah=D(uah) if isinstance(uah, str) else uah,  # type: ignore[arg-type]
        rate=None, rate_kind=None,
    )


def usd(tid: str, amount: str, uah: str, **kw: object) -> LedgerEntry:
    return entry(tid, amount=amount, currency="USD", amount_uah=D(uah), **kw)  # type: ignore[arg-type]


def pl(pid: str, month: str, category: str, sub: str, amount: str, currency: str = "UAH", *,
       due_day: int | None = None, closed: bool = False) -> PlanLine:
    return PlanLine(id=pid, budget_month=month, category=category, subcategory=sub, currency=currency,
                    amount=D(amount), source=None, handed_over=False, due_day=due_day, closed=closed)


def summary(month: str, start: date, end: date | None, open_: bool, total: int | None, left: int | None) -> MonthSummary:
    return MonthSummary(budget_month=month, cycle_start=start, cycle_end=end, cycle_open=open_, days_total=total,
                        days_left=left, income={}, total_actual={}, cash_in_hand=None)


def jan(open_: bool = True) -> MonthSummary:
    if open_:
        return summary("2026-01", date(2026, 1, 1), None, True, 31, 10)
    return summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, None)


def make_data(ledger=(), plan=(), fx=(), summaries=(), categories=(), transactions=None, today=date(2026, 1, 21),
              subcategories=()) -> Data:
    txs = {e.transaction_id: tx(id=e.transaction_id, description=f"desc {e.transaction_id}") for e in ledger}
    txs.update(transactions or {})
    return Data(ledger=tuple(ledger), plan_lines=tuple(plan), fx_rates=tuple(fx), transactions=txs,
                account_names={"acc1": "Main card", "acc2": "Savings"}, summaries=tuple(summaries),
                categories=tuple(categories), category_colours={}, subcategories=tuple(subcategories), category_ruling_owner={}, today=today)


# ---------------------------------------------------------------- the builders, called on a whole test ledger


def _budget(data: Data) -> screens.Budget:
    return screens.Budget(summaries=data.summaries, plan_lines=data.plan_lines, fx_rates=data.fx_rates, today=data.today, base_currency="UAH")


def _rows(data: Data, month: str, statuses: tuple[str, ...]) -> list[screens.StoredRow]:
    parts = Counter(e.transaction_id for e in data.ledger)
    return [
        screens.StoredRow(
            entry=e, description=data.transactions[e.transaction_id].description,
            comment=data.transactions[e.transaction_id].comment, mcc=data.transactions[e.transaction_id].mcc,
            whole_row=parts[e.transaction_id] == 1 and e.part == 0,
            ruling_owner=data.category_ruling_owner.get(e.transaction_id))
        for e in data.ledger if e.budget_month == month and e.status in statuses
    ]


def resolve_month(data: Data, month: str | None) -> str:
    return screens.resolve_month(data.summaries, month)


def meta(data: Data) -> screens.Meta:
    return screens.meta(
        data.summaries, categories=data.categories, category_colours=data.category_colours,
        to_review_count=sum(1 for e in data.ledger if e.status == "unresolved"), today=data.today,
        waiting_salaries=(), settings=NO_SETTINGS)


def cycle_screen(data: Data, month: str, view: str) -> screens.CycleScreen:
    month = resolve_month(data, month)
    return screens.cycle_screen(
        _budget(data), month_totals(data.ledger).get(month, ()), month, view,
        unresolved=_rows(data, month, ("unresolved",)), account_names=data.account_names,
        bank_to=max((t.date for t in data.transactions.values() if t.source == "bank"), default=None),
        income_accounts=frozenset())


def months_screen(data: Data, view: str) -> screens.MonthsScreen:
    return screens.months_screen(_budget(data), month_totals(data.ledger), view)


def transactions_screen(
    data: Data, month: str, view: str, category: str | None, text: str | None
) -> screens.TransactionsScreen:
    month = resolve_month(data, month)
    return screens.transactions_screen(
        _rows(data, month, ("kept", "unresolved")), month, view, category, text, account_names=data.account_names,
        not_counted=(), income_accounts=frozenset())


def plan_screen(data: Data, view: str) -> screens.PlanScreen:
    return screens.plan_screen(_budget(data), view)


def known_subcategories(data: Data) -> dict[str, set[str | None]]:
    return screens.known_subcategories(
        month_totals(data.ledger), plan_lines=data.plan_lines, categories=data.categories,
        subcategories=data.subcategories)


def categories_screen(data: Data) -> screens.CategoriesScreen:
    return screens.categories_screen(
        _budget(data), month_totals(data.ledger), categories=data.categories, subcategories=data.subcategories)


# ---------------------------------------------------------------- value


def test_value_uah_and_usd_views_take_only_their_own_currency_at_the_original_amount():
    uah, dollar = entry("a", amount="-120.50"), usd("b", "-10.00", "-410.00")
    assert value(uah, "UAH") == D("-120.50")
    assert value(dollar, "UAH") is None
    assert value(dollar, "USD") == D("-10.00")
    assert value(uah, "USD") is None


def test_value_all_view_uses_amount_uah_for_every_row():
    assert value(usd("b", "-10.00", "-410.00"), "ALL") == D("-410.00")
    assert value(entry("a", amount="-120.50"), "ALL") == D("-120.50")


def test_value_uah_view_does_not_need_amount_uah():
    assert value(entry("a", amount="-7.00", amount_uah=None), "UAH") == D("-7.00")


def test_value_all_view_without_amount_uah_raises_naming_the_transaction():
    with pytest.raises(BuildRefused) as caught:
        value(entry("t9", amount="-10.00", currency="USD", amount_uah=None), "ALL")
    assert caught.value.reason == "not converted to UAH"
    assert caught.value.transaction_id == "t9"
    assert "t9" in str(caught.value)


# ---------------------------------------------------------------- plan


def test_plan_value_uah_and_usd_views_take_only_their_currency():
    uah, dollar = pl("a", "2026-01", "Food", "Groceries", "120.50"), pl("b", "2026-01", "Travel", "Trains", "33.33", "USD")
    day = date(2026, 1, 5)
    assert plan_value(uah, "UAH", day, (), base_currency="UAH") == D("120.50")
    assert plan_value(dollar, "UAH", day, (), base_currency="UAH") is None
    assert plan_value(dollar, "USD", day, (), base_currency="UAH") == D("33.33")
    assert plan_value(uah, "USD", day, (), base_currency="UAH") is None


def test_plan_value_all_converts_a_usd_line_floored_to_a_cent_at_the_official_rate():
    dollar = pl("b", "2026-01", "Travel", "Trains", "33.33", "USD")
    uah = pl("a", "2026-01", "Food", "Groceries", "120.50")
    day = date(2026, 1, 5)
    rates = (fx_rate(5, "99", "sell"), fx_rate(5, "41.2345", "official"), fx_rate(4, "50", "official"))
    assert plan_value(dollar, "ALL", day, rates, base_currency="UAH") == D("1374.34")  # 33.33 * 41.2345 = 1374.345885, floored
    assert plan_value(uah, "ALL", day, rates, base_currency="UAH") == D("120.50")


def test_plan_value_all_without_an_official_rate_on_that_day_raises():
    dollar = pl("b", "2026-01", "Travel", "Trains", "33.33", "USD")
    uah = pl("a", "2026-01", "Food", "Groceries", "120.50")
    day = date(2026, 1, 5)
    assert plan_value(uah, "ALL", day, (), base_currency="UAH") == D("120.50")
    for rates in ((), (fx_rate(5, "41", "sell"),), (fx_rate(4, "41", "official"),)):
        with pytest.raises(BuildRefused) as caught:
            plan_value(dollar, "ALL", day, rates, base_currency="UAH")
        assert str(caught.value).startswith("no official rate")


def test_plan_cells_sum_per_category_and_subcategory_of_the_month_in_view():
    lines = (
        pl("a", "2026-01", "Food", "Groceries", "120.50"),
        pl("b", "2026-01", "Food", "Groceries", "79.50"),
        pl("c", "2026-01", "Rent", "Flat", "500.00"),
        pl("d", "2026-02", "Rent", "Flat", "9999.00"),
        pl("e", "2026-01", "Travel", "Trains", "33.33", "USD"),
    )
    day = date(2026, 1, 5)
    assert plan_cells(lines, "2026-01", "UAH", day, (), base_currency="UAH") == {("Food", "Groceries"): D("200.00"), ("Rent", "Flat"): D("500.00")}
    assert plan_cells(lines, "2026-01", "USD", day, (), base_currency="UAH") == {("Travel", "Trains"): D("33.33")}


def test_plan_cells_all_floors_each_usd_line_before_adding():
    lines = (
        pl("a", "2026-01", "Food", "Groceries", "120.50"),
        pl("b", "2026-01", "Travel", "Trains", "33.33", "USD"),
        pl("c", "2026-01", "Travel", "Trains", "33.33", "USD"),
    )
    cells = plan_cells(lines, "2026-01", "ALL", date(2026, 1, 5), (fx_rate(5, "41.2345", "official"),), base_currency="UAH")
    # two floored lines: 1374.34 + 1374.34; flooring the sum would give 2748.69
    assert cells == {("Food", "Groceries"): D("120.50"), ("Travel", "Trains"): D("2748.68")}


def test_plan_total_sums_the_month_in_view_and_converts_at_the_cycle_start():
    lines = (
        pl("a", "2026-01", "Food", "Groceries", "100.00"),
        pl("b", "2026-01", "Travel", "Trains", "33.33", "USD"),
        pl("c", "2026-02", "Food", "Groceries", "9999.00"),
    )
    rates = (fx_rate(1, "70", "official"), fx_rate(5, "41.2345", "official"))
    start = date(2026, 1, 5)
    assert plan_total(lines, "2026-01", "UAH", start, rates, base_currency="UAH") == D("100.00")
    assert plan_total(lines, "2026-01", "USD", start, rates, base_currency="UAH") == D("33.33")
    assert plan_total(lines, "2026-01", "ALL", start, rates, base_currency="UAH") == D("1474.34")


def test_plan_total_all_without_a_rate_raises():
    lines = (pl("a", "2026-01", "Food", "Groceries", "100.00"), pl("b", "2026-01", "Travel", "Trains", "5", "USD"))
    assert plan_total(lines, "2026-01", "UAH", date(2026, 1, 5), (), base_currency="UAH") == D("100.00")
    with pytest.raises(BuildRefused):
        plan_total(lines, "2026-01", "ALL", date(2026, 1, 5), (), base_currency="UAH")


# ---------------------------------------------------------------- state, percent, per_day_left


def test_state_near_starts_at_exactly_nine_tenths_of_plan():
    assert state(D("100"), D("89.99")) == "ok"
    assert state(D("100"), D("90")) == "near"
    assert state(D("100"), D("99.99")) == "near"


def test_state_near_boundary_with_a_plan_that_is_not_round():
    assert state(D("33.33"), D("29.99")) == "ok"
    assert state(D("33.33"), D("29.997")) == "near"  # 0.9 * 33.33 = 29.997 exactly


def test_state_over_starts_above_the_plan_and_exactly_the_plan_is_near():
    assert state(D("100"), D("100")) == "near"
    assert state(D("100"), D("100.01")) == "over"
    assert state(D("100"), D("0")) == "ok"


def test_state_unplanned_when_plan_is_zero_and_something_is_spent():
    assert state(D("0"), D("0.50")) == "unplanned"
    assert state(D("0"), D("0.01")) == "unplanned"
    assert state(D("0"), D("5")) == "unplanned"


def test_state_with_plan_zero_and_spent_zero_is_ok_while_any_spend_is_unplanned():
    # operator ruling 2026-11-29 (spec 3.1): nothing planned and nothing spent is ok, not near.
    # The unplanned half keeps this test red against a stub whose neutral value is "ok".
    assert state(D("0"), D("0")) == "ok"
    assert state(D("0"), D("0.50")) == "unplanned"


def test_percent_rounds_half_up_at_exactly_one_half():
    assert percent(D("1"), D("200")) == 1  # 0.5
    assert percent(D("5"), D("200")) == 3  # 2.5, half-even would give 2
    assert percent(D("1"), D("3")) == 33
    assert percent(D("760"), D("800")) == 95


def test_percent_is_a_plain_int():
    result = percent(D("1"), D("2"))
    assert result == 50
    assert type(result) is int


def test_percent_is_none_when_the_whole_is_zero():
    assert percent(D("1"), D("2")) == 50
    assert percent(D("5"), D("0")) is None
    assert percent(D("0"), D("0")) is None


def test_per_day_left_is_quantized_to_a_cent():
    result = per_day_left(D("10"), 3)
    assert result == D("3.33")
    assert result.as_tuple().exponent == -2
    assert per_day_left(D("5"), 2).as_tuple().exponent == -2


def test_per_day_left_rounds_half_up():
    assert per_day_left(D("1"), 8) == D("0.13")  # 0.125, half-even would give 0.12
    assert per_day_left(D("-1"), 8) == D("-0.13")  # ROUND_HALF_UP goes away from zero


def test_per_day_left_is_none_without_days_left_or_with_zero():
    assert per_day_left(D("5"), 2) == D("2.50")
    assert per_day_left(D("5"), None) is None
    assert per_day_left(D("5"), 0) is None


# ---------------------------------------------------------------- months


def test_resolve_month_none_gives_the_open_month():
    closed = jan(open_=False)
    feb = summary("2026-02", date(2026, 2, 1), None, True, 28, 5)
    assert resolve_month(make_data(summaries=(closed, feb)), None) == "2026-02"
    assert resolve_month(make_data(summaries=(feb, closed)), None) == "2026-02"


def test_resolve_month_returns_a_known_month_as_it_is():
    closed = jan(open_=False)
    feb = summary("2026-02", date(2026, 2, 1), None, True, 28, 5)
    assert resolve_month(make_data(summaries=(closed, feb)), "2026-01") == "2026-01"


def test_resolve_month_unknown_month_raises_no_such_month_which_is_a_lookup_error():
    data = make_data(summaries=(jan(open_=False), summary("2026-02", date(2026, 2, 1), None, True, 28, 5)))
    with pytest.raises(NoSuchMonth) as caught:
        resolve_month(data, "2025-12")
    assert isinstance(caught.value, LookupError)


def test_meta_lists_months_newest_first_and_categories_by_name():
    summaries = (
        summary("2026-02", date(2026, 2, 1), date(2026, 2, 28), False, 28, None),
        summary("2026-03", date(2026, 3, 1), None, True, 31, 9),
        summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, None),
    )
    data = make_data(summaries=summaries, categories=("Rent", "Food", "Auto"), today=date(2026, 3, 22))
    result = meta(data)
    assert result.months == ("2026-03", "2026-02", "2026-01")
    assert result.open_month == "2026-03"
    assert result.categories == ("Auto", "Food", "Rent")
    assert result.today == date(2026, 3, 22)


def test_meta_counts_unresolved_rows_of_every_currency():
    summaries = (summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, None),
                 summary("2026-02", date(2026, 2, 1), None, True, 28, 5))
    ledger = (
        entry("a", month="2026-02", status="unresolved"),
        usd("b", "-5.00", "-205.00", month="2026-02", status="unresolved"),
        entry("c", month="2026-02"),
        entry("d", month="2026-01"),
    )
    assert meta(make_data(ledger=ledger, summaries=summaries)).to_review_count == 2


def test_meta_counts_every_unresolved_row_of_any_month_and_not_the_kept_ones():
    summaries = (summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, None),
                 summary("2026-02", date(2026, 2, 1), None, True, 28, 5))
    ledger = (
        entry("a", month="2026-02", status="unresolved"),
        entry("b", month="2026-02", status="unresolved"),
        entry("c", month="2026-01", status="unresolved"),
        entry("d", month="2026-02"),
    )
    assert meta(make_data(ledger=ledger, summaries=summaries)).to_review_count == 3


# ---------------------------------------------------------------- This cycle


def jan_ledger() -> tuple[LedgerEntry, ...]:
    return (
        entry("g1", day=5, amount="-120.50", subcategory="Groceries"),
        entry("g2", day=6, amount="-79.50", subcategory="Groceries"),
        entry("g3", day=7, amount="20.00", subcategory="Groceries", direction="reimbursement"),
        entry("s1", day=8, amount="-50.00"),
        entry("r1", day=1, amount="-500.00", category="Rent", subcategory="Flat"),
        entry("f1", day=9, amount="-30.00", category="Fun"),
        entry("u1", day=10, amount="-999.00", subcategory="Groceries", status="unresolved"),
        entry("u2", day=11, amount="-5.00", category=None, status="unresolved", currency="USD", amount_uah=D("-205.00")),
        entry("n1", day=12, amount="-777.00", category=None),
        entry("x1", day=13, amount="-888.00", subcategory="Groceries", status="excluded"),
        usd("d1", "-10.00", "-410.00", day=14, subcategory="Groceries"),
        entry("m1", day=3, amount="-1000.00", month="2026-02"),
        entry("i1", day=2, amount="1000.00", category="Salary", direction="income"),
        entry("i2", day=3, amount="200.00", category=None, direction="income", status="unresolved"),
        entry("i3", day=4, amount="300.00", direction="income"),
        entry("i4", day=4, amount="5000.00", category="Salary", direction="income", status="excluded"),
    )


def jan_plan() -> tuple[PlanLine, ...]:
    return (
        pl("p1", "2026-01", "Food", "Groceries", "200.00"),
        pl("p2", "2026-01", "Food", "Snacks", "100.00"),
        pl("p3", "2026-01", "Rent", "Flat", "500.00"),
        pl("p4", "2026-01", "Travel", "Trains", "100.00", "USD"),
        pl("p5", "2026-02", "Food", "Groceries", "9999.00"),
    )


def jan_data() -> Data:
    rates = (fx_rate(1, "99", "sell"), fx_rate(1, "41.2345", "official"))
    return make_data(ledger=jan_ledger(), plan=jan_plan(), fx=rates, summaries=(jan(),))


def cats(screen):
    return {c.category: c for c in screen.categories}


def test_cycle_headline_comes_from_the_summary_of_the_month():
    feb = summary("2026-02", date(2026, 1, 27), date(2026, 2, 23), False, 28, None)
    data = make_data(summaries=(jan(), feb))
    opened, closed = cycle_screen(data, "2026-01", "UAH").headline, cycle_screen(data, "2026-02", "UAH").headline
    assert (opened.month, opened.start, opened.end, opened.open) == ("2026-01", date(2026, 1, 1), None, True)
    assert (opened.days_total, opened.days_left) == (31, 10)
    assert (closed.month, closed.start, closed.end, closed.open) == ("2026-02", date(2026, 1, 27), date(2026, 2, 23), False)
    assert (closed.days_total, closed.days_left) == (28, None)


def test_cycle_headline_day_is_days_total_minus_days_left_and_none_when_either_is_unknown():
    data = make_data(summaries=(jan(),))
    assert cycle_screen(data, "2026-01", "UAH").headline.day == 21
    closed = make_data(summaries=(jan(open_=False),))
    assert cycle_screen(closed, "2026-01", "UAH").headline.day is None


def test_cycle_stats_in_the_uah_view():
    stats = cycle_screen(jan_data(), "2026-01", "UAH").stats
    assert stats.income == D("1500.00")  # kept 1000 + 300, unresolved 200; the excluded 5000 is out
    assert stats.income_count == 3
    assert stats.plan == D("800.00")
    assert stats.plan_categories == 2
    assert stats.spent == D("760.00")  # 180 groceries (reimbursement nets) + 50 + 500 + 30
    assert stats.spent_pct_of_plan == 95
    assert type(stats.spent_pct_of_plan) is int
    assert stats.left == D("40.00")
    assert stats.per_day_left == D("4.00")


def test_cycle_stats_in_the_usd_view():
    stats = cycle_screen(jan_data(), "2026-01", "USD").stats
    assert stats.plan == D("100.00")
    assert stats.plan_categories == 1
    assert stats.spent == D("10.00")
    assert stats.spent_pct_of_plan == 10
    assert stats.left == D("90.00")
    assert stats.per_day_left == D("9.00")
    assert (stats.income, stats.income_count) == (D("0"), 0)


def test_cycle_stats_in_the_all_view_use_amount_uah_and_convert_the_usd_plan():
    stats = cycle_screen(jan_data(), "2026-01", "ALL").stats
    assert stats.spent == D("1170.00")
    assert stats.plan == D("4923.45")  # 800 + 100 * 41.2345 at the official rate of 2026-01-01, not the sell rate
    assert stats.left == D("3753.45")
    assert stats.spent_pct_of_plan == 24  # 23.76
    assert (stats.income, stats.income_count) == (D("1500.00"), 3)


def test_cycle_stats_without_days_left_have_no_per_day_left():
    data = make_data(ledger=(entry("a", amount="-40.00"),), plan=(pl("p", "2026-01", "Food", "Groceries", "100.00"),),
                     summaries=(jan(open_=False),))
    stats = cycle_screen(data, "2026-01", "UAH").stats
    assert stats.left == D("60.00")
    assert stats.per_day_left is None


def test_cycle_stats_without_a_plan_have_no_percent():
    data = make_data(ledger=(entry("a", amount="-50.00"),), summaries=(jan(),))
    stats = cycle_screen(data, "2026-01", "UAH").stats
    assert stats.spent == D("50.00")
    assert stats.spent_pct_of_plan is None


def test_cycle_categories_carry_plan_spent_left_state_and_count():
    lines = cats(cycle_screen(jan_data(), "2026-01", "UAH"))
    assert list(lines) == ["Rent", "Food", "Fun"]  # spent desc: 500, 230, 30
    rent, food, fun = lines["Rent"], lines["Food"], lines["Fun"]
    assert (food.plan, food.spent, food.left, food.state, food.count) == (D("300"), D("230"), D("70"), "ok", 4)
    assert (rent.plan, rent.spent, rent.left, rent.state, rent.count) == (D("500"), D("500"), D("0"), "near", 1)
    assert (fun.plan, fun.spent, fun.left, fun.state, fun.count) == (D("0"), D("30"), D("-30"), "unplanned", 1)


def test_cycle_subcategory_lines_include_planned_without_spend_and_spent_without_plan():
    lines = cats(cycle_screen(jan_data(), "2026-01", "UAH"))
    assert "Food" in lines
    food = lines["Food"]
    subs = {s.subcategory: s for s in food.subcategories}
    assert [s.subcategory for s in food.subcategories] == ["Groceries", None, "Snacks"]  # spent 180, 50, 0
    groceries, loose, snacks = subs["Groceries"], subs[None], subs["Snacks"]
    assert (groceries.plan, groceries.spent, groceries.left, groceries.state, groceries.count) == (
        D("200"), D("180"), D("20"), "near", 3)  # 180 is exactly 0.9 of 200
    assert (loose.plan, loose.spent, loose.left, loose.state, loose.count) == (D("0"), D("50"), D("-50"), "unplanned", 1)
    assert (snacks.plan, snacks.spent, snacks.left, snacks.state, snacks.count) == (D("100"), D("0"), D("100"), "ok", 0)


def test_cycle_categories_in_the_all_view_convert_the_usd_plan_and_spend():
    lines = cats(cycle_screen(jan_data(), "2026-01", "ALL"))
    assert sorted(lines) == ["Food", "Fun", "Rent", "Travel"]
    assert lines["Travel"].plan == D("4123.45")
    assert lines["Travel"].spent == D("0")
    assert lines["Food"].spent == D("640.00")  # 180 + 410 + 50
    groceries = {s.subcategory: s for s in lines["Food"].subcategories}["Groceries"]
    assert groceries.spent == D("590.00")


def test_cycle_category_order_breaks_ties_by_name_and_subcategory_order_puts_null_first():
    ledger = (
        entry("a1", category="Rent", subcategory="Flat", amount="-220.00"),
        entry("b1", subcategory="Zest", amount="-50.00"),
        entry("b2", subcategory="Groceries", amount="-50.00"),
        entry("b3", subcategory=None, amount="-50.00"),
        entry("b4", subcategory="Big", amount="-70.00"),
        entry("c1", category="Ant", amount="-10.00"),
    )
    screen = cycle_screen(make_data(ledger=ledger, summaries=(jan(),)), "2026-01", "UAH")
    assert [c.category for c in screen.categories] == ["Food", "Rent", "Ant"]  # Food and Rent tie at 220
    assert [s.subcategory for s in screen.categories[0].subcategories] == ["Big", None, "Groceries", "Zest"]


def pie_data(spent_by_category: dict[str, str]) -> Data:
    ledger = tuple(entry(f"e{i}", category=c, amount=f"-{a}") for i, (c, a) in enumerate(spent_by_category.items()))
    return make_data(ledger=ledger, summaries=(jan(),))


def pie(spent_by_category: dict[str, str]) -> list[tuple[str, D, int]]:
    return [(s.label, s.spent, s.share_pct) for s in cycle_screen(pie_data(spent_by_category), "2026-01", "UAH").pie]


def test_pie_folds_everything_after_the_top_five_into_other():
    amounts = {"C": "100", "A": "400", "G": "20", "B": "300", "F": "40", "D": "80", "E": "60"}
    assert pie(amounts) == [
        ("A", D("400"), 40), ("B", D("300"), 30), ("C", D("100"), 10), ("D", D("80"), 8), ("E", D("60"), 6),
        ("Other", D("60"), 6),
    ]


def test_pie_with_exactly_five_categories_has_no_other():
    amounts = {"A": "50", "B": "40", "C": "30", "D": "20", "E": "10"}
    assert pie(amounts) == [
        ("A", D("50"), 33), ("B", D("40"), 27), ("C", D("30"), 20), ("D", D("20"), 13), ("E", D("10"), 7),
    ]


def test_pie_with_six_categories_folds_only_the_sixth_into_other():
    amounts = {"A": "50", "B": "40", "C": "30", "D": "20", "E": "10", "F": "5"}
    assert pie(amounts) == [
        ("A", D("50"), 32), ("B", D("40"), 26), ("C", D("30"), 19), ("D", D("20"), 13), ("E", D("10"), 6),
        ("Other", D("5"), 3),
    ]


def test_only_the_added_slice_of_the_pie_is_rest():
    amounts = {"Other": "100", "A": "90", "B": "80", "C": "70", "D": "60", "E": "50"}
    slices = cycle_screen(pie_data(amounts), "2026-01", "UAH").pie
    assert [(s.label, s.rest) for s in slices] == [
        ("Other", False), ("A", False), ("B", False), ("C", False), ("D", False), ("Other", True),
    ]


def test_pie_share_rounds_half_up():
    assert pie({"A": "125", "B": "875"}) == [("B", D("875"), 88), ("A", D("125"), 13)]  # 87.5 and 12.5


def test_pie_keeps_a_category_whose_spent_is_between_zero_and_one():
    assert pie({"Big": "100.00", "Tiny": "0.50"}) == [("Big", D("100.00"), 100), ("Tiny", D("0.50"), 0)]


def pie_entries(ledger: tuple[LedgerEntry, ...]) -> list[tuple[str, D, int]]:
    screen = cycle_screen(make_data(ledger=ledger, summaries=(jan(),)), "2026-01", "UAH")
    return [(s.label, s.spent, s.share_pct) for s in screen.pie]


def test_pie_gives_no_slice_to_a_category_with_spent_exactly_zero():
    ledger = (entry("a", category="A", amount="-100.00"), entry("z", category="Zero", amount="0.00"))
    assert pie_entries(ledger) == [("A", D("100.00"), 100)]


def test_pie_gives_no_slice_to_a_category_with_negative_spent():
    ledger = (
        entry("a", category="A", amount="-100.00"),
        entry("r1", category="Refund", amount="-30.00"),
        entry("r2", category="Refund", amount="50.00", direction="reimbursement"),  # net spent -20
    )
    assert pie_entries(ledger) == [("A", D("100.00"), 100)]


def test_pie_zero_and_negative_categories_count_neither_in_the_total_nor_in_other():
    ledger = (
        entry("a", category="A", amount="-400.00"), entry("b", category="B", amount="-300.00"),
        entry("c", category="C", amount="-100.00"), entry("d", category="D", amount="-80.00"),
        entry("e", category="E", amount="-60.00"), entry("f", category="F", amount="-40.00"),
        entry("z", category="Zero", amount="0.00"),
        entry("n1", category="Neg", amount="-30.00"),
        entry("n2", category="Neg", amount="130.00", direction="reimbursement"),  # net spent -100
    )
    # total 980 (not 880 with Neg, and Other is 40, not -60 with Neg folded in)
    assert pie_entries(ledger) == [
        ("A", D("400.00"), 41), ("B", D("300.00"), 31), ("C", D("100.00"), 10), ("D", D("80.00"), 8),
        ("E", D("60.00"), 6), ("Other", D("40.00"), 4),
    ]


# ---------------------------------------------------------------- Coming up: dated payments not yet made (MF-42)
# jan() starts 2026-01-01 and today is 2026-01-21 unless a test says otherwise.


def due_screen(data: Data, view: str = "UAH", month: str = "2026-01"):
    return cycle_screen(data, month, view)  # type: ignore[arg-type]


def names(screen) -> list[tuple[str, str | None]]:
    return [(c.category, c.subcategory) for c in screen.coming_up]


def figures(screen) -> list[tuple[str, str | None, D, D, D]]:
    return [(c.category, c.subcategory, c.plan, c.spent, c.left) for c in screen.coming_up]


def due_data(*plan: PlanLine, ledger=(), summaries=None, **kw) -> Data:
    return make_data(ledger=ledger, plan=plan, summaries=summaries or (jan(),), fx=kw.pop("fx", (fx_rate(1, "40"),)), **kw)


def test_coming_up_lists_only_lines_with_a_due_day():
    data = due_data(pl("a", "2026-01", "Fun", "Cinema", "5000"), pl("b", "2026-01", "Gym", "Pass", "50", due_day=25))
    assert names(due_screen(data)) == [("Gym", "Pass")]


def test_coming_up_is_ordered_by_due_date_then_category_then_subcategory():
    data = due_data(
        pl("a", "2026-01", "Food", "Snacks", "500", due_day=10), pl("b", "2026-01", "Food", "Groceries", "400", due_day=10),
        pl("c", "2026-01", "Food", "", "300", due_day=10), pl("d", "2026-01", "Auto", "Fuel", "200", due_day=10),
        pl("e", "2026-01", "Zoo", "Tickets", "100", due_day=2),
    )
    assert names(due_screen(data)) == [
        ("Zoo", "Tickets"), ("Auto", "Fuel"), ("Food", None), ("Food", "Groceries"), ("Food", "Snacks")]


def test_coming_up_has_no_cap():
    data = due_data(*(pl(f"p{i}", "2026-01", "Home", f"Bill {i}", "100", due_day=i) for i in range(1, 8)))
    assert names(due_screen(data)) == [("Home", f"Bill {i}") for i in range(1, 8)]


def test_coming_up_days_are_counted_from_today():
    data = due_data(
        pl("a", "2026-01", "Home", "Late", "100", due_day=20), pl("b", "2026-01", "Home", "Now", "100", due_day=21),
        pl("c", "2026-01", "Home", "Next", "100", due_day=22),
    )
    assert [(c.subcategory, c.due, c.days) for c in due_screen(data).coming_up] == [
        ("Late", date(2026, 1, 20), -1), ("Now", date(2026, 1, 21), 0), ("Next", date(2026, 1, 22), 1)]


def test_coming_up_due_date_is_the_first_such_day_from_the_cycle_start():
    data = due_data(
        pl("a", "2026-05", "Home", "Five", "100", due_day=5), pl("b", "2026-05", "Home", "Last", "100", due_day=31),
        summaries=(summary("2026-05", date(2026, 4, 29), None, True, 31, 10),), today=date(2026, 5, 1),
    )
    assert [(c.subcategory, c.due, c.days) for c in due_screen(data, month="2026-05").coming_up] == [
        ("Last", date(2026, 4, 30), -1), ("Five", date(2026, 5, 5), 4)]


@pytest.mark.parametrize("plan, paid, listed", [
    ("100", "98.00", True),
    ("100", "98.01", False),
    ("100", "100", False),
    ("100", "130", False),
    ("1.50", "0", True),
    ("1.50", "0.50", False),
    ("1", "0", True),
    ("0", "0", False),
], ids=["2.00-short", "1.99-short", "exactly-the-plan", "over-the-plan", "small-plan-nothing-spent",
        "small-plan-partly-spent", "plan-1", "plan-0"])
def test_coming_up_leaves_out_a_paid_line_and_a_line_without_a_plan(plan, paid, listed):
    ledger = (entry("e", category="Home", subcategory="Bill", amount=f"-{paid}"),) if D(paid) > 0 else ()
    data = due_data(
        pl("a", "2026-01", "Home", "Bill", plan, due_day=5), pl("z", "2026-01", "Zoo", "Control", "10", due_day=28),
        ledger=ledger,
    )
    assert names(due_screen(data)) == ([("Home", "Bill")] if listed else []) + [("Zoo", "Control")]


def test_coming_up_lists_a_small_line_whose_spending_was_refunded():
    ledger = (entry("e", category="Home", subcategory="Bill", amount="-5"),
              entry("r", category="Home", subcategory="Bill", amount="5"))
    data = due_data(pl("a", "2026-01", "Home", "Bill", "1.50", due_day=5), ledger=ledger)
    assert figures(due_screen(data)) == [("Home", "Bill", D("1.50"), D("0"), D("1.50"))]


def test_coming_up_leaves_out_a_paid_line_without_a_subcategory():
    line = pl("a", "2026-01", "Home", "", "100", due_day=5)
    assert names(due_screen(due_data(line))) == [("Home", None)]
    paid = (entry("e", category="Home", subcategory=None, amount="-100"),)
    assert names(due_screen(due_data(line, ledger=paid))) == []


def test_coming_up_ignores_the_day_of_the_same_line_in_another_month():
    summaries = (jan(), summary("2026-02", date(2026, 2, 1), None, False, 28, None))
    data = due_data(pl("a", "2026-01", "Home", "Rent", "100"), pl("b", "2026-02", "Home", "Rent", "100", due_day=5),
                    pl("c", "2026-01", "Zoo", "Control", "10", due_day=28), summaries=summaries)
    assert names(due_screen(data)) == [("Zoo", "Control")]


def partly_paid_data() -> Data:
    """One key planned in both currencies and partly paid in both; a second dated line, a paid one and an undated one."""
    return due_data(
        pl("a", "2026-01", "Home", "Rent", "1000", due_day=5), pl("b", "2026-01", "Home", "Rent", "100", "USD", due_day=5),
        pl("c", "2026-01", "Kids", "School", "50", due_day=8), pl("d", "2026-01", "Gym", "Pass", "70", due_day=9),
        pl("e", "2026-01", "Fun", "Cinema", "999"),
        ledger=(
            entry("h", category="Home", subcategory="Rent", amount="-300"),
            usd("u", "-25", "-1000", category="Home", subcategory="Rent"),
            entry("g", category="Gym", subcategory="Pass", amount="-70"),
        ),
    )


@pytest.mark.parametrize("view, row", [
    ("UAH", ("Home", "Rent", D("1000"), D("300"), D("700"))),
    ("USD", ("Home", "Rent", D("100"), D("25"), D("75"))),
    ("ALL", ("Home", "Rent", D("5000"), D("1300"), D("3700"))),
])
def test_coming_up_shows_a_partly_paid_line_in_the_figures_of_the_view(view, row):
    assert figures(due_screen(partly_paid_data(), view))[:1] == [row]


def test_coming_up_usd_view_decides_paid_on_all_figures():
    data = due_data(
        pl("a", "2026-01", "Home", "Paid", "10", "USD", due_day=5), pl("b", "2026-01", "Home", "Partly", "10", "USD", due_day=6),
        ledger=(
            entry("x", category="Home", subcategory="Paid", amount="-400"),
            entry("y", category="Home", subcategory="Partly", amount="-100"),
        ),
    )
    assert figures(due_screen(data, "USD")) == [("Home", "Partly", D("10"), D("0"), D("10"))]


def test_coming_up_uah_view_decides_paid_on_all_figures():
    data = due_data(
        pl("a", "2026-01", "Home", "Paid", "400", due_day=5), pl("b", "2026-01", "Home", "Partly", "400", due_day=6),
        ledger=(
            usd("x", "-10", "-400", category="Home", subcategory="Paid"),
            usd("y", "-1", "-40", category="Home", subcategory="Partly"),
        ),
    )
    assert figures(due_screen(data, "UAH")) == [("Home", "Partly", D("400"), D("0"), D("400"))]


@pytest.mark.parametrize("view, due, days", [
    ("ALL", date(2026, 1, 30), -2),
    ("UAH", date(2026, 1, 30), -2),
    ("USD", date(2026, 2, 5), 4),
])
def test_coming_up_takes_the_earliest_due_date_of_the_lines_counted_in_the_view(view, due, days):
    data = due_data(
        pl("a", "2026-02", "Home", "Rent", "1000", due_day=30), pl("b", "2026-02", "Home", "Rent", "100", "USD", due_day=5),
        summaries=(summary("2026-02", date(2026, 1, 30), None, True, 30, 10),), today=date(2026, 2, 1),
        fx=(fx_rate(30, "40"),),
    )
    assert [(c.due, c.days) for c in due_screen(data, view, "2026-02").coming_up] == [(due, days)]


def test_coming_up_ignores_the_day_of_a_line_in_the_other_currency():
    data = due_data(
        pl("a", "2026-01", "Home", "Rent", "1000", due_day=5), pl("b", "2026-01", "Home", "Rent", "100", "USD"),
        pl("c", "2026-01", "Zoo", "Control", "10", "USD", due_day=28),
    )
    assert names(due_screen(data, "USD")) == [("Zoo", "Control")]


def test_coming_up_of_a_closed_cycle_is_empty():
    line = pl("a", "2026-01", "Home", "Rent", "100", due_day=5)
    assert names(due_screen(due_data(line))) == [("Home", "Rent")]
    closed = due_screen(due_data(line, summaries=(jan(open_=False),)))
    assert (closed.coming_up, closed.due_left) == ((), D("0"))


@pytest.mark.parametrize("view, total", [("UAH", D("750")), ("USD", D("75")), ("ALL", D("3750"))])
def test_due_left_is_the_sum_of_the_listed_left_in_the_view(view, total):
    assert due_screen(partly_paid_data(), view).due_left == total


@pytest.mark.parametrize("currency", ["UAH", "USD"])
def test_due_set_is_true_in_every_view_when_any_line_of_the_month_has_a_day(currency):
    data = due_data(pl("a", "2026-01", "Home", "Rent", "100", currency, due_day=5))
    assert [due_screen(data, view).due_set for view in ("UAH", "USD", "ALL")] == [True, True, True]


def test_due_set_is_true_when_the_dated_line_is_paid():
    data = due_data(
        pl("a", "2026-01", "Home", "Rent", "100", due_day=5),
        ledger=(entry("h", category="Home", subcategory="Rent", amount="-100"),),
    )
    screen = due_screen(data)
    assert (screen.coming_up, screen.due_set) == ((), True)


def test_due_set_looks_at_the_lines_of_this_month_only():
    summaries = (jan(), summary("2026-02", date(2026, 2, 1), None, False, 28, None))
    here = pl("a", "2026-01", "Home", "Rent", "100", due_day=5)
    assert due_screen(due_data(here, summaries=summaries)).due_set is True
    other = (pl("a", "2026-01", "Home", "Rent", "100"), pl("b", "2026-02", "Home", "Rent", "100", due_day=5))
    assert due_screen(due_data(*other, summaries=summaries)).due_set is False


def sourced(tid: str, day: int, source: str):
    return dataclasses.replace(tx(id=tid), date=date(2026, 1, day), source=source)


def test_bank_to_is_the_latest_date_of_a_bank_transaction():
    rows = {t.id: t for t in (sourced("a", 9, "bank"), sourced("b", 15, "bank"), sourced("c", 20, "manual"))}
    assert due_screen(due_data(transactions=rows)).bank_to == date(2026, 1, 15)


def test_bank_to_is_none_without_bank_rows():
    assert due_screen(due_data(transactions={"a": sourced("a", 9, "bank")})).bank_to == date(2026, 1, 9)
    assert due_screen(due_data(transactions={"c": sourced("c", 20, "manual")})).bank_to is None


def test_coming_up_uah_view_needs_no_rate_for_an_undated_dollar_line():
    data = due_data(
        pl("a", "2026-01", "Home", "Rent", "100", due_day=5), pl("b", "2026-01", "Travel", "Trains", "100", "USD"), fx=())
    assert figures(due_screen(data, "UAH")) == [("Home", "Rent", D("100"), D("0"), D("100"))]


def test_coming_up_uah_view_is_refused_for_a_dated_dollar_line_without_a_rate():
    data = due_data(
        pl("a", "2026-01", "Home", "Rent", "100", due_day=5), pl("b", "2026-01", "Home", "Rent", "100", "USD", due_day=5), fx=())
    with pytest.raises(BuildRefused):
        due_screen(data, "UAH")


def test_cycle_to_review_lists_unresolved_rows_of_every_currency_newest_first():
    rows = cycle_screen(jan_data(), "2026-01", "UAH").to_review
    assert [r.transaction_id for r in rows] == ["u2", "u1", "i2"]
    assert rows[0] == TxRow(
        transaction_id="u2", part=0, date=date(2026, 1, 11), description="desc u2", account="Main card",
        category=None, subcategory=None, amount=D("-5.00"), currency="USD", amount_uah=D("-205.00"), mcc=None, editable=True, ruled=False,
        salary=False)


# ---------------------------------------------------------------- a plan line closed by hand (MF-42, spec 6a)
# jan(): today 2026-01-21, 10 days left, rate 40.


def rows(screen) -> dict[tuple[str, str | None], tuple[bool, D]]:
    """(closed, left) of every subcategory row."""
    return {(c.category, s.subcategory): (s.closed, s.left) for c in screen.categories for s in c.subcategories}


def lefts(screen) -> dict[str, D]:
    return {c.category: c.left for c in screen.categories}


def totals(screen) -> tuple[D, D | None]:
    return screen.stats.left, screen.stats.per_day_left


def short_data(closed: bool = True, **kw) -> Data:
    """Rent 700 short of its plan (closed or not), Net 150 short, School unspent."""
    return due_data(
        pl("a", "2026-01", "Home", "Rent", "1000", closed=closed), pl("b", "2026-01", "Home", "Net", "200"),
        pl("c", "2026-01", "Kids", "School", "500"),
        ledger=(entry("r", category="Home", subcategory="Rent", amount="-300"),
                entry("n", category="Home", subcategory="Net", amount="-50")), **kw)


def test_a_closed_line_short_of_its_plan_has_nothing_left():
    assert rows(due_screen(short_data())) == {
        ("Home", "Rent"): (True, D("0")), ("Home", "Net"): (False, D("150")), ("Kids", "School"): (False, D("500"))}


def test_the_rest_of_a_closed_line_leaves_left_in_plan():
    assert due_screen(short_data()).stats.left == D("650")


def test_per_day_left_follows_left_in_plan_with_a_closed_line():
    assert due_screen(short_data()).stats.per_day_left == D("65.00")


def test_categories_still_add_up_to_left_in_plan_with_a_closed_line():
    screen = due_screen(short_data())
    assert lefts(screen) == {"Home": D("150"), "Kids": D("500")}
    assert sum(lefts(screen).values()) == screen.stats.left


def one_closed(spent: str, *ledger) -> Data:
    """A closed line planned at 100 with the given spending, next to an open unspent line of 200."""
    return due_data(
        pl("a", "2026-01", "Home", "Bill", "100", closed=True), pl("b", "2026-01", "Home", "Net", "200"),
        ledger=ledger or (entry("e", category="Home", subcategory="Bill", amount=f"-{spent}"),))


def test_a_closed_line_over_its_plan_keeps_its_negative_left():
    screen = due_screen(one_closed("130"))
    assert rows(screen)[("Home", "Bill")] == (True, D("-30"))
    assert (lefts(screen), totals(screen)) == ({"Home": D("170")}, (D("170"), D("17.00")))


def test_a_closed_line_exactly_at_its_plan_has_nothing_left():
    screen = due_screen(one_closed("100"))
    assert rows(screen)[("Home", "Bill")] == (True, D("0"))
    assert totals(screen) == (D("200"), D("20.00"))


def test_a_closed_line_with_a_refund_has_nothing_left():
    screen = due_screen(one_closed(
        "0", entry("e", category="Home", subcategory="Bill", amount="-20"),
        entry("r", category="Home", subcategory="Bill", amount="50")))
    assert screen.stats.spent == D("-30")
    assert rows(screen)[("Home", "Bill")] == (True, D("0"))
    assert (lefts(screen), totals(screen)) == ({"Home": D("200")}, (D("200"), D("20.00")))


def test_undoing_the_close_gives_the_rest_back():
    assert totals(due_screen(short_data())) == (D("650"), D("65.00"))
    undone = due_screen(short_data(closed=False))
    assert rows(undone)[("Home", "Rent")] == (False, D("700"))
    assert totals(undone) == (D("1350"), D("135.00"))


def test_a_category_with_every_line_closed():
    data = due_data(
        pl("a", "2026-01", "Home", "Rent", "1000", closed=True), pl("b", "2026-01", "Home", "Net", "200", closed=True),
        pl("c", "2026-01", "Kids", "School", "500"),
        ledger=(entry("r", category="Home", subcategory="Rent", amount="-300"),
                entry("n", category="Home", subcategory="Net", amount="-250")))
    screen = due_screen(data)
    assert rows(screen) == {
        ("Home", "Rent"): (True, D("0")), ("Home", "Net"): (True, D("-50")), ("Kids", "School"): (False, D("500"))}
    assert (lefts(screen), totals(screen)) == ({"Home": D("-50"), "Kids": D("500")}, (D("450"), D("45.00")))


def two_currency_data(*marked: str) -> Data:
    """Home/Rent planned and partly paid in both currencies, the marked documents closed; one open line per currency."""
    return due_data(
        pl("a", "2026-01", "Home", "Rent", "1000", due_day=5, closed="UAH" in marked),
        pl("b", "2026-01", "Home", "Rent", "100", "USD", due_day=5, closed="USD" in marked),
        pl("c", "2026-01", "Kids", "School", "500", due_day=8), pl("d", "2026-01", "Gym", "Pass", "10", "USD", due_day=9),
        ledger=(entry("h", category="Home", subcategory="Rent", amount="-300"),
                usd("u", "-25", "-1000", category="Home", subcategory="Rent")))


VIEW_FIGURES = {"UAH": (D("500"), D("50.00")), "USD": (D("10"), D("1.00")), "ALL": (D("900"), D("90.00"))}


@pytest.mark.parametrize("view", ["UAH", "USD", "ALL"])
def test_a_closed_key_in_each_view(view):
    screen = due_screen(two_currency_data("UAH", "USD"), view)
    assert rows(screen)[("Home", "Rent")] == (True, D("0"))
    assert totals(screen) == VIEW_FIGURES[view]


@pytest.mark.parametrize("marked, view", [("USD", "UAH"), ("UAH", "USD"), ("UAH", "ALL"), ("USD", "ALL")])
def test_one_marked_document_closes_the_key_in_every_view(marked, view):
    screen = due_screen(two_currency_data(marked), view)
    assert rows(screen)[("Home", "Rent")] == (True, D("0"))
    assert totals(screen) == VIEW_FIGURES[view]


@pytest.mark.parametrize("view, listed, total", [
    ("UAH", [("Kids", "School")], D("500")),
    ("USD", [("Gym", "Pass")], D("10")),
    ("ALL", [("Kids", "School"), ("Gym", "Pass")], D("900")),
])
def test_coming_up_and_due_left_skip_a_closed_key(view, listed, total):
    screen = due_screen(two_currency_data("USD"), view)
    assert (names(screen), screen.due_left) == (listed, total)


def test_due_set_stays_true_when_the_only_dated_line_is_closed():
    screen = due_screen(due_data(pl("a", "2026-01", "Home", "Rent", "100", due_day=5, closed=True)))
    assert (screen.coming_up, screen.due_set) == ((), True)


def test_a_past_cycle_keeps_its_closed_marks():
    screen = due_screen(short_data(summaries=(jan(open_=False),)))
    assert rows(screen)[("Home", "Rent")] == (True, D("0"))
    assert totals(screen) == (D("650"), None)


def test_a_closed_line_without_a_subcategory_has_nothing_left_and_is_not_coming_up():
    screen = due_screen(due_data(pl("a", "2026-01", "Home", "", "100", due_day=5, closed=True)))
    assert (rows(screen), screen.coming_up) == ({("Home", None): (True, D("0"))}, ())


def test_a_mark_in_another_month_closes_nothing():
    summaries = (jan(), summary("2026-02", date(2026, 2, 1), None, False, 28, None))
    data = due_data(pl("a", "2026-01", "Home", "Rent", "100"), pl("b", "2026-02", "Home", "Rent", "100", closed=True),
                    summaries=summaries)
    screen = due_screen(data)
    assert (rows(screen), screen.stats.left) == ({("Home", "Rent"): (False, D("100"))}, D("100"))


def test_without_a_closed_line_the_screen_is_as_before():
    screen = due_screen(short_data(closed=False))
    assert rows(screen) == {
        ("Home", "Rent"): (False, D("700")), ("Home", "Net"): (False, D("150")), ("Kids", "School"): (False, D("500"))}
    assert (lefts(screen), totals(screen)) == ({"Home": D("850"), "Kids": D("500")}, (D("1350"), D("135.00")))


def test_closing_moves_no_plan_spending_state_or_pie():
    def kept(screen):
        stats = screen.stats
        return (stats.plan, stats.spent, stats.spent_pct_of_plan, screen.pie,
                [(c.category, c.plan, c.spent, c.state, [(s.subcategory, s.plan, s.spent, s.state) for s in c.subcategories])
                 for c in screen.categories])

    assert kept(due_screen(short_data())) == kept(due_screen(short_data(closed=False)))
    assert kept(due_screen(short_data()))[:3] == (D("1700"), D("350"), 21)


def test_closing_does_not_move_the_months_screen():
    assert months_screen(short_data(), "UAH") == months_screen(short_data(closed=False), "UAH")


# ---------------------------------------------------------------- plan rate = the cycle start of that month's summary


def rate_data() -> Data:
    summaries = (
        summary("2026-03", date(2026, 2, 24), None, True, 30, 5),
        summary("2026-02", date(2026, 1, 27), date(2026, 2, 23), False, 28, None),
    )
    rates = (
        fx_rate(27, "40", "official", month=1),
        fx_rate(1, "50", "official", month=2),
        fx_rate(24, "41.2345", "official", month=2),
        fx_rate(1, "60", "official", month=3),
    )
    plan = (pl("a", "2026-02", "Travel", "Trains", "33.33", "USD"), pl("b", "2026-03", "Travel", "Trains", "33.33", "USD"))
    return make_data(plan=plan, fx=rates, summaries=summaries, today=date(2026, 3, 5))


def test_cycle_plan_rate_is_taken_on_the_cycle_start_not_the_first_of_the_month():
    data = rate_data()
    assert cycle_screen(data, "2026-03", "ALL").stats.plan == D("1374.34")  # 24 Feb, 41.2345 (1 Mar would give 1999.80)
    assert cycle_screen(data, "2026-02", "ALL").stats.plan == D("1333.20")  # 27 Jan, 40 (1 Feb would give 1666.50)


def test_months_overview_plan_rate_comes_from_the_summary_of_each_row():
    overview = months_screen(rate_data(), "ALL").overview
    assert {row.month: row.plan for row in overview} == {"2026-03": D("1374.34"), "2026-02": D("1333.20")}


def test_cycle_in_the_all_view_without_a_rate_on_the_cycle_start_is_refused():
    data = make_data(
        plan=(pl("a", "2026-01", "Food", "Groceries", "10.00"), pl("b", "2026-01", "Travel", "Trains", "5.00", "USD")),
        fx=(fx_rate(2, "41", "official"), fx_rate(1, "41", "sell")),
        summaries=(jan(),),
    )
    assert cycle_screen(data, "2026-01", "UAH").stats.plan == D("10.00")
    with pytest.raises(BuildRefused) as caught:
        cycle_screen(data, "2026-01", "ALL")
    assert str(caught.value).startswith("no official rate")


# ---------------------------------------------------------------- Months


def months_data(order: tuple[int, ...] = (4, 8, 1, 6, 9, 2, 7, 3, 5)) -> Data:
    ledger: list[LedgerEntry] = []
    plan: list[PlanLine] = []
    summaries: list[MonthSummary] = []
    for k in order:
        month = f"2026-0{k}"
        ledger.append(entry(f"s{k}", amount=f"-{k * 100}.00", month=month))
        ledger.append(entry(f"i{k}", amount=f"{k * 1000}.00", category="Salary", direction="income", month=month))
        plan.append(pl(f"p{k}", month, "Food", "Groceries", f"{k * 200}.00"))
        if k == 9:
            summaries.append(summary(month, date(2026, k, 1), None, True, 30, 5))
        else:
            summaries.append(summary(month, date(2026, k, 1), date(2026, k, 28), False, 28, None))
    return make_data(ledger=ledger, plan=plan, summaries=summaries)


def test_months_averages_cover_the_last_six_closed_cycles_and_skip_the_open_one():
    averages = months_screen(months_data(), "UAH").averages
    # closed cycles 3..8 (the open 9 and the older 1, 2 are out): mean k = 5.5
    assert averages.cycles_counted == 6
    assert averages.income == D("5500.00")
    assert averages.plan == D("1100.00")
    assert averages.spent == D("550.00")
    assert averages.balance == D("4950.00")


def test_months_averages_over_fewer_than_six_closed_cycles_count_only_those():
    data = months_data(order=(3, 1, 2))
    data = dataclasses.replace(data, summaries=tuple(
        summary("2026-03", date(2026, 3, 1), None, True, 30, 5) if s.budget_month == "2026-03" else s
        for s in data.summaries))
    averages = months_screen(data, "UAH").averages
    assert averages.cycles_counted == 2
    assert (averages.income, averages.plan, averages.spent, averages.balance) == (
        D("1500.00"), D("300.00"), D("150.00"), D("1350.00"))


def test_months_averages_with_no_closed_cycle_are_zero_for_every_figure():
    data = make_data(ledger=(entry("s1"),), plan=(pl("p1", "2026-01", "Food", "Groceries", "50.00"),), summaries=(jan(),))
    averages = months_screen(data, "UAH").averages
    assert averages.cycles_counted == 0
    assert (averages.income, averages.plan, averages.spent, averages.balance) == (D("0"), D("0"), D("0"), D("0"))


def test_months_overview_is_newest_first_with_open_flag_and_days_left():
    overview = months_screen(months_data(), "UAH").overview
    assert [row.month for row in overview] == [f"2026-0{k}" for k in range(9, 0, -1)]
    newest, older = overview[0], overview[1]
    assert (newest.open, newest.income, newest.plan, newest.spent, newest.balance, newest.days_left) == (
        True, D("9000"), D("1800"), D("900"), D("8100"), 5)
    assert (older.open, older.income, older.plan, older.spent, older.balance, older.days_left) == (
        False, D("8000"), D("1600"), D("800"), D("7200"), None)


def test_months_history_has_a_cell_per_month_for_each_category_sorted_by_name():
    summaries = tuple(
        summary(f"2026-0{k}", date(2026, k, 1), date(2026, k, 28), False, 28, None) for k in (3, 1, 2))
    ledger = (
        entry("r1", category="Rent", subcategory="Flat", amount="-500.00", month="2026-01"),
        entry("f1", amount="-60.00", month="2026-01"),
        entry("f2", amount="-40.00", month="2026-01"),
        usd("f3", "-5.00", "-200.00", month="2026-01"),
        entry("a1", category="Auto", amount="-10.00", month="2026-01"),
        entry("r2", category="Rent", subcategory="Flat", amount="-510.00", month="2026-02"),
        entry("f4", amount="-70.00", month="2026-02"),
        entry("a2", category="Auto", amount="-20.00", month="2026-02"),
        entry("r3", category="Rent", subcategory="Flat", amount="-520.00", month="2026-03"),
        entry("f5", amount="-80.00", month="2026-03"),
        entry("a3", category="Auto", amount="-30.00", month="2026-03"),
    )
    plan = tuple(
        pl(f"{c}{k}", f"2026-0{k}", c, "x", str(p + k)) for k in (1, 2, 3)
        for c, p in (("Rent", 500), ("Food", 150), ("Auto", 20))
    )
    history = months_screen(make_data(ledger=ledger, plan=plan, summaries=summaries), "UAH").history
    assert history.months == ("2026-01", "2026-02", "2026-03")
    assert [row.category for row in history.rows] == ["Auto", "Food", "Rent"]
    cell = {(row.category, c.month): (c.spent, c.plan, c.count) for row in history.rows for c in row.cells}
    assert cell[("Food", "2026-01")] == (D("100"), D("151"), 2)  # the USD row is not in the UAH view
    assert cell[("Food", "2026-03")] == (D("80"), D("153"), 1)
    assert cell[("Rent", "2026-02")] == (D("510"), D("502"), 1)
    assert cell[("Auto", "2026-01")] == (D("10"), D("21"), 1)


# ---------------------------------------------------------------- Transactions


def tx_data() -> Data:
    ledger = (
        entry("a1", day=5, amount="-10.00", subcategory="Groceries"),
        entry("b2", part=1, day=5, amount="-30.00", subcategory="Groceries"),
        entry("b2", part=0, day=5, amount="-20.00", subcategory="Groceries"),
        entry("c3", day=9, amount="-40.00", subcategory="Groceries", account_id="acc2"),
        entry("n1", day=2, amount="-15.00"),
        entry("r1", day=1, amount="-500.00", category="Rent", subcategory="Flat"),
        usd("d1", "-10.00", "-410.00", day=14, subcategory="Groceries"),
        entry("x1", day=6, amount="-1.00", status="excluded"),
        entry("u1", day=7, amount="-2.00", status="unresolved"),
        entry("m1", day=7, amount="-3.00", month="2026-02"),
    )
    coffee = dataclasses.replace(tx(id="c3", description="Coffee"), mcc=5411)
    return make_data(ledger=ledger, summaries=(jan(),), transactions={"c3": coffee})


def groups(screen):
    return {(g.category, g.subcategory): g for g in screen.groups}


def test_transactions_groups_are_by_category_then_subcategory_null_first_with_spent_totals():
    screen = transactions_screen(tx_data(), "2026-01", "UAH", None, None)
    assert screen.month == "2026-01"
    assert [(g.category, g.subcategory) for g in screen.groups] == [("Food", None), ("Food", "Groceries"), ("Rent", "Flat")]
    found = groups(screen)
    assert (found[("Food", "Groceries")].count, found[("Food", "Groceries")].total) == (4, D("100.00"))
    assert (found[("Food", None)].count, found[("Food", None)].total) == (1, D("15.00"))
    assert (found[("Rent", "Flat")].count, found[("Rent", "Flat")].total) == (1, D("500.00"))


def test_transactions_group_total_of_spending_groups_counts_only_spent_rows():
    ledger = (
        entry("e1", amount="-100.00", category="Food"),
        entry("i1", amount="1000.00", category="Income", direction="income"),
        entry("n1", amount="-7.00", category=None),
    )
    screen = transactions_screen(make_data(ledger=ledger, summaries=(jan(),)), "2026-01", "UAH", None, None)
    found = groups(screen)
    assert found[("Income", None)].count == 1
    assert found[(None, None)].count == 1
    assert found[("Food", None)].total == D("100.00")
    assert found[("Income", None)].total == D("1000.00")
    assert found[(None, None)].total == D("0")
    assert sum((g.total for g in screen.groups if g.category != "Income"), D("0")) == D("100.00")


def test_transactions_income_group_total_is_the_sum_of_its_rows():
    ledger = (
        entry("i1", amount="2000.00", category="Income", direction="income"),
        entry("i2", amount="150.50", category="Income", direction="income"),
        entry("e1", amount="-100.00", category="Food"),
        entry("f1", amount="5.00", category="Food", direction="income"),  # money back inside a spending group
    )
    found = groups(transactions_screen(make_data(ledger=ledger, summaries=(jan(),)), "2026-01", "UAH", None, None))
    assert found[("Food", None)].total == D("100.00")
    assert found[("Income", None)].total == D("2150.50")


def test_transactions_rows_are_ordered_date_desc_then_id_then_part():
    found = groups(transactions_screen(tx_data(), "2026-01", "UAH", None, None))
    assert ("Food", "Groceries") in found
    group = found[("Food", "Groceries")]
    assert [(r.transaction_id, r.part) for r in group.rows] == [("c3", 0), ("a1", 0), ("b2", 0), ("b2", 1)]


def test_transactions_row_carries_the_transaction_text_and_the_account_name():
    found = groups(transactions_screen(tx_data(), "2026-01", "UAH", None, None))
    assert ("Food", "Groceries") in found
    group = found[("Food", "Groceries")]
    assert group.rows[:1] == (TxRow(
        transaction_id="c3", part=0, date=date(2026, 1, 9), description="Coffee", account="Savings", category="Food",
        subcategory="Groceries", amount=D("-40.00"), currency="UAH", amount_uah=D("-40.00"), mcc="5411", editable=False, ruled=False,
        salary=False),)


def test_transactions_a_part_of_a_split_row_is_not_editable():
    ledger = tuple(dataclasses.replace(entry(tid, part=part), decided_by="rule:x") for tid, part in (("one", 0), ("two", 0), ("two", 1)))
    found = groups(transactions_screen(make_data(ledger=ledger, summaries=(jan(),)), "2026-01", "UAH", None, None))
    assert {(r.transaction_id, r.part): r.editable for r in found[("Food", None)].rows} == {("one", 0): True, ("two", 0): False, ("two", 1): False}


def test_transactions_usd_view_and_all_view():
    usd_group = groups(transactions_screen(tx_data(), "2026-01", "USD", None, None))
    assert list(usd_group) == [("Food", "Groceries")]
    assert [(r.transaction_id, r.currency) for r in usd_group[("Food", "Groceries")].rows] == [("d1", "USD")]
    assert usd_group[("Food", "Groceries")].total == D("10.00")
    everything = groups(transactions_screen(tx_data(), "2026-01", "ALL", None, None))
    assert ("Food", "Groceries") in everything
    both = everything[("Food", "Groceries")]
    assert both.count == 5
    assert both.total == D("510.00")  # 100 + 410 from amount_uah


def test_transactions_to_review_is_unresolved_rows_of_the_month_in_every_currency():
    ledger = (
        entry("old", day=3, status="unresolved"),
        usd("new", "-5.00", "-205.00", day=8, status="unresolved"),
        entry("tie_b", day=8, status="unresolved"),
        entry("kept", day=9),
        entry("other", month="2026-02", status="unresolved"),
    )
    screen = transactions_screen(make_data(ledger=ledger, summaries=(jan(),)), "2026-01", "UAH", None, None)
    assert [r.transaction_id for r in screen.to_review] == ["new", "tie_b", "old"]


def text_data() -> Data:
    ledger = (
        entry("t1", subcategory="Cafe"),
        entry("t2", category="Auto", subcategory="Taxi"),
        entry("t3", category="Home"),
    )
    txs = {
        "t1": tx(id="t1", description="Coffee Shop", comment="Weekly BEANS"),
        "t2": tx(id="t2", description="Taxi", comment=""),
        "t3": tx(id="t3", description="coffee machine", comment=""),
    }
    return make_data(ledger=ledger, summaries=(jan(),), transactions=txs)


def found_ids(text: str | None, category: str | None = None) -> list[str]:
    screen = transactions_screen(text_data(), "2026-01", "UAH", category, text)
    return sorted(r.transaction_id for g in screen.groups for r in g.rows)


def test_transactions_text_filter_is_case_insensitive_over_the_description():
    assert found_ids("SHOP") == ["t1"]
    assert found_ids("coffee") == ["t1", "t3"]


def test_transactions_text_filter_looks_in_the_comment_too():
    assert found_ids("beans") == ["t1"]


def test_transactions_text_filter_joins_description_and_comment_with_one_space():
    assert found_ids("shop weekly") == ["t1"]
    assert found_ids("shopweekly") == []


def test_transactions_without_a_filter_returns_every_kept_row():
    assert found_ids(None) == ["t1", "t2", "t3"]


def test_transactions_category_filter_keeps_only_that_category():
    assert found_ids(None, "Auto") == ["t2"]
    screen = transactions_screen(text_data(), "2026-01", "UAH", "Home", None)
    assert [(g.category, g.subcategory) for g in screen.groups] == [("Home", None)]


# ---------------------------------------------------------------- Plan ahead


def plan_ahead_lines() -> tuple[PlanLine, ...]:
    return (
        pl("z3", "2026-03", "Food", "Zebra", "10.00"),
        pl("z4", "2026-04", "Food", "Zebra", "11.00"),
        pl("a3", "2026-03", "Food", "Apple", "20.00"),
        pl("a4", "2026-04", "Food", "Apple", "21.00"),
        pl("m3", "2026-03", "Food", "Mango", "30.00"),
        pl("m4", "2026-04", "Food", "Mango", "31.00"),
        pl("r3", "2026-03", "Rent", "Flat", "500.00"),
        pl("r4", "2026-04", "Rent", "Flat", "500.00"),
        pl("o1", "2026-01", "Food", "Apple", "888.00"),
        pl("o2", "2026-02", "Food", "Apple", "999.00"),
        pl("u3", "2026-03", "Food", "Apple", "5.00", "USD"),
    )


def plan_ahead_data(lines) -> Data:
    summaries = (
        summary("2026-02", date(2026, 2, 1), None, True, 28, 5),
        summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, None),
    )
    return make_data(plan=lines, summaries=summaries)


def test_plan_ahead_shows_the_months_after_the_open_cycle():
    screen = plan_screen(plan_ahead_data(plan_ahead_lines()), "UAH")
    assert set(screen.months) == {"2026-02", "2026-03", "2026-04"}
    assert len(screen.months) == 3
    found = {c.category: {cell.month: cell.amount for cell in c.cells} for c in screen.categories}
    assert found == {
        "Food": {"2026-02": D("999.00"), "2026-03": D("60.00"), "2026-04": D("63.00")},
        "Rent": {"2026-02": D("0"), "2026-03": D("500.00"), "2026-04": D("500.00")},
    }
    assert {cell.month: cell.amount for cell in screen.total} == {
        "2026-02": D("999.00"), "2026-03": D("560.00"), "2026-04": D("563.00")}


def test_plan_ahead_subcategories_are_sorted_by_subcategory_name():
    screen = plan_screen(plan_ahead_data(plan_ahead_lines()), "UAH")
    assert sorted(c.category for c in screen.categories) == ["Food", "Rent"]
    food = next(c for c in screen.categories if c.category == "Food")
    assert [s.subcategory for s in food.subcategories] == ["Apple", "Mango", "Zebra"]
    apple = food.subcategories[0]
    assert {cell.month: cell.amount for cell in apple.cells} == {
        "2026-02": D("999.00"), "2026-03": D("20.00"), "2026-04": D("21.00")}


def test_plan_ahead_without_a_later_month_shows_the_latest_month_present():
    lines = (
        pl("a", "2026-01", "Food", "Groceries", "100.00"),
        pl("b", "2026-02", "Food", "Groceries", "200.00"),
        pl("c", "2026-02", "Rent", "Flat", "300.00"),
    )
    screen = plan_screen(plan_ahead_data(lines), "UAH")
    assert screen.months == ("2026-02",)
    assert {cell.month: cell.amount for cell in screen.total} == {"2026-02": D("500.00")}


def test_plan_ahead_usd_view_takes_only_usd_lines():
    screen = plan_screen(plan_ahead_data(plan_ahead_lines()), "USD")
    found = {c.category: {cell.month: cell.amount for cell in c.cells} for c in screen.categories}
    assert set(found) == {"Food"}
    assert found["Food"]["2026-03"] == D("5.00")


def test_plan_ahead_with_several_plan_months_none_after_the_open_one_shows_only_the_latest():
    lines = (
        pl("a", "2026-01", "Food", "Groceries", "100.00"),
        pl("b", "2026-02", "Food", "Groceries", "200.00"),
        pl("c", "2026-03", "Food", "Groceries", "300.00"),
    )
    data = make_data(plan=lines, summaries=(summary("2026-04", date(2026, 4, 1), None, True, 30, 5),))
    screen = plan_screen(data, "UAH")
    assert screen.months == ("2026-03",)
    assert {cell.month: cell.amount for cell in screen.total} == {"2026-03": D("300.00")}


def test_plan_ahead_rate_day_of_a_plan_month_without_a_summary_is_the_first_of_that_month():
    lines = (pl("u", "2026-03", "Food", "Groceries", "10.00", "USD"),)
    data = make_data(plan=lines, fx=(fx_rate(1, "40", month=3),), summaries=(jan(),), today=date(2026, 3, 5))
    screen = plan_screen(data, "ALL")
    assert screen.months == ("2026-03",)
    assert {cell.month: cell.amount for cell in screen.total} == {"2026-03": D("400.00")}


def test_plan_ahead_subcategory_without_a_name_comes_first_among_named_ones():
    lines = (
        pl("n", "2026-03", "Food", "Mango", "10.00"),
        pl("x", "2026-03", "Food", None, "20.00"),  # type: ignore[arg-type]
        pl("a", "2026-03", "Food", "Apple", "30.00"),
    )
    screen = plan_screen(plan_ahead_data(lines), "UAH")
    assert [s.subcategory for s in screen.categories[0].subcategories] == [None, "Apple", "Mango"]


def test_plan_ahead_subcategories_of_a_category_follow_name_order_whatever_the_line_order():
    names = ["Pear", "Kiwi", "Fig", "Plum", "Apple", "Lime", "Date", "Mango", "Zebra"]
    lines = tuple(pl(f"f{i}", "2026-03", "Food", name, "1.00") for i, name in enumerate(names))
    lines += (pl("r1", "2026-03", "Rent", "Flat", "5.00"),)
    screen = plan_screen(plan_ahead_data(lines), "UAH")
    food = next(c for c in screen.categories if c.category == "Food")
    assert [s.subcategory for s in food.subcategories] == sorted(names)


# ---------------------------------------------------------------- Categories


def categories_data() -> Data:
    ledger = (
        entry("g1", amount="-60.00", subcategory="Groceries"),
        entry("g2", amount="-40.00", subcategory="Groceries", month="2026-02"),
        entry("s1", amount="-20.00"),
        entry("r1", amount="-500.00", category="Rent", subcategory="Flat"),
        entry("a1", amount="-10.00", category="Transport"),
        entry("u1", amount="-99.00", category="Gym", subcategory="Pool", status="unresolved"),
        entry("x1", amount="-5.00", category="Cafe", subcategory="Coffee", status="excluded"),
        entry("i1", amount="300.00", direction="income", category="Salary"),
    )
    plan = (
        pl("p1", "2026-01", "Food", "Bakery", "200.00"),
        pl("p3", "2026-02", "Travel", "Train", "1.00"),
    )
    return make_data(ledger=ledger, plan=plan, categories=("Savings", "Food"), summaries=(jan(),))


def test_categories_are_the_union_of_stored_kept_and_plan_categories_sorted_by_name():
    screen = categories_screen(categories_data())
    assert [c.category for c in screen.categories] == ["Food", "Rent", "Salary", "Savings", "Transport", "Travel"]


def test_categories_screen_carries_no_month_and_no_money():
    screen = categories_screen(categories_data())
    assert not hasattr(screen, "month")
    assert all(not hasattr(c, name) for c in screen.categories for name in ("spent", "plan", "count"))


def _subs(data: Data) -> dict[str, tuple[str | None, ...]]:
    return {c.category: c.subcategories for c in categories_screen(data).categories}


def test_categories_subcategories_are_the_union_of_kept_entries_and_plan_lines_in_name_order():
    assert _subs(categories_data()).get("Food") == (None, "Bakery", "Groceries")


def test_categories_subcategory_seen_only_in_plan_lines_is_listed():
    assert _subs(categories_data()).get("Travel") == ("Train",)


def test_categories_subcategory_seen_only_in_kept_entries_is_listed():
    assert _subs(categories_data()).get("Rent") == ("Flat",)


def test_categories_without_a_subcategory_keep_none_as_an_entry():
    subs = _subs(categories_data())
    assert (subs.get("Transport"), subs.get("Salary")) == ((None,), (None,))


def test_categories_only_in_the_stored_list_have_no_subcategories():
    assert _subs(categories_data()).get("Savings") == ()


def test_categories_unresolved_and_excluded_entries_add_no_category_and_no_subcategory():
    assert not {"Gym", "Cafe"} & set(_subs(categories_data()))
    data = make_data(
        ledger=(entry("x2", category="Food", subcategory="Coffee", status="excluded"),
                entry("u2", category="Food", subcategory="Pool", status="unresolved")),
        plan=(pl("p9", "2026-01", "Food", "Bakery", "1.00"),), categories=("Food",), summaries=(jan(),))
    assert _subs(data) == {"Food": ("Bakery",)}


def test_categories_subcategories_follow_name_order_with_none_first_whatever_the_source_order():
    ledger = (entry("a", subcategory="Mango"), entry("b", subcategory=None), entry("c", subcategory="Apple"))
    data = make_data(ledger=ledger, plan=(pl("p", "2026-01", "Food", "Cherry", "1.00"),), categories=("Food",), summaries=(jan(),))
    assert _subs(data) == {"Food": (None, "Apple", "Cherry", "Mango")}


def test_categories_screen_moves_with_today_and_the_open_month():
    # MF-15 pinned "the same whatever the open month"; MF-16 Fork 1 A (ruled 2026-12-07) makes today and the open
    # month inputs. On 2026-03-21 with no open month only g2 (2026-02-05, 44 days) keeps a subcategory in use.
    later = dataclasses.replace(categories_data(), today=date(2026, 3, 21), summaries=())
    assert _subs(later) == {"Food": ("Groceries",), "Rent": (), "Salary": (), "Savings": (), "Transport": (), "Travel": ()}


# ---------------------------------------------------------------- Categories: hide subcategories not in use (MF-16/T1)
# Every "shown" test also carries a control subcategory whose only kept entry is 65 days old, so it fails on the
# unfiltered code. today is 2026-01-21 (make_data's default); a plan test needs the open month 2026-01 (jan()).

TODAY_16 = date(2026, 1, 21)


def aged(tid: str, days: int, sub: str | None, category: str = "Food", **kw: object) -> LedgerEntry:
    return dataclasses.replace(entry(tid, category=category, subcategory=sub, **kw),  # type: ignore[arg-type]
                               date=TODAY_16 - timedelta(days=days))


def stale(tid: str = "stale", category: str = "Food") -> LedgerEntry:
    return aged(tid, 65, "Stale", category)


def subs_of(data: Data) -> dict[str, tuple[str | None, ...]]:
    return {c.category: c.subcategories for c in categories_screen(data).categories}


def test_categories_last_use_64_days_ago_is_shown():
    data = make_data(ledger=(aged("edge", 64, "Edge"), stale()))
    assert subs_of(data) == {"Food": ("Edge",)}


def test_categories_last_use_65_days_ago_is_hidden():
    data = make_data(ledger=(aged("old", 65, "Old"), aged("live", 10, "Live")))
    assert subs_of(data) == {"Food": ("Live",)}


def test_categories_last_use_today_is_shown():
    data = make_data(ledger=(aged("now", 0, "Now"), stale()))
    assert subs_of(data) == {"Food": ("Now",)}


def test_categories_no_subcategory_entry_65_days_old_is_hidden_while_a_named_one_10_days_old_stays():
    data = make_data(ledger=(aged("loose", 65, None), aged("named", 10, "Named")))
    assert subs_of(data) == {"Food": ("Named",)}


def test_categories_no_subcategory_entry_10_days_old_is_shown_next_to_a_hidden_named_one():
    data = make_data(ledger=(aged("loose", 10, None), stale()))
    assert subs_of(data) == {"Food": (None,)}


def test_categories_an_excluded_entry_1_day_old_does_not_keep_a_subcategory_in_use():
    data = make_data(ledger=(aged("old", 100, "Ghost"), aged("ex", 1, "Ghost", status="excluded"), aged("live", 3, "Live")))
    assert subs_of(data) == {"Food": ("Live",)}


def test_categories_a_category_with_every_subcategory_hidden_is_still_listed_with_no_subcategories():
    data = make_data(ledger=(aged("a", 65, "A"), aged("b", 90, None), aged("r", 5, "Rent sub", category="Rent")))
    assert subs_of(data) == {"Food": (), "Rent": ("Rent sub",)}


def test_categories_planned_above_zero_in_the_open_month_is_shown_without_a_kept_entry():
    data = make_data(ledger=(stale(),), plan=(pl("p1", "2026-01", "Food", "Planned", "100.00"),), summaries=(jan(),))
    assert subs_of(data) == {"Food": ("Planned",)}


def test_categories_planned_zero_in_the_open_month_is_hidden():
    data = make_data(ledger=(stale(),), plan=(pl("p1", "2026-01", "Food", "Zero", "0"),), summaries=(jan(),))
    assert subs_of(data) == {"Food": ()}


def test_categories_planned_only_before_the_open_month_is_hidden():
    data = make_data(ledger=(stale(),), plan=(pl("p1", "2025-12", "Food", "Past", "100.00"),), summaries=(jan(),))
    assert subs_of(data) == {"Food": ()}


def test_categories_planned_for_a_month_after_the_open_month_is_shown():
    data = make_data(ledger=(stale(),), plan=(pl("p1", "2026-02", "Food", "Ahead", "100.00"),), summaries=(jan(),))
    assert subs_of(data) == {"Food": ("Ahead",)}


def test_categories_plan_line_with_an_empty_subcategory_keeps_the_no_subcategory_key():
    data = make_data(ledger=(stale(),), plan=(pl("p1", "2026-01", "Food", "", "100.00"),), summaries=(jan(),))
    assert subs_of(data) == {"Food": (None,)}


def test_categories_without_an_open_month_a_plan_line_keeps_nothing():
    data = make_data(ledger=(stale(),), plan=(pl("p1", "2026-02", "Food", "Ahead", "100.00"),))
    assert subs_of(data) == {"Food": ()}


def test_cycle_screen_still_lists_a_subcategory_that_categories_screen_hides():
    old = dataclasses.replace(aged("old", 65, "Stale", amount="-77.00"), budget_month="2025-11")
    nov = summary("2025-11", date(2025, 11, 1), date(2025, 11, 30), False, 30, None)
    data = make_data(ledger=(old, aged("live", 3, "Live")), summaries=(nov, jan()))
    food = cats(cycle_screen(data, "2025-11", "UAH"))["Food"]
    stale_line = next(s for s in food.subcategories if s.subcategory == "Stale")
    assert stale_line.spent == D("77.00")
    assert subs_of(data) == {"Food": ("Live",)}

# ---------------------------------------------------------------- MF-20: plan ahead in All, future months


def dec_summary():
    return summary("2026-12", date(2026, 12, 1), None, True, 31, 24)


def future_lines():
    return (
        pl("f1", "2027-01", "Food", "Groceries", "100.00", "USD"),
        pl("f2", "2027-01", "Food", "Groceries", "33.33", "USD"),
    )


def future_data(fx, lines=None, today=date(2026, 12, 7)):
    return make_data(plan=future_lines() if lines is None else lines, fx=fx, summaries=(dec_summary(),), today=today)


def test_plan_ahead_all_converts_a_future_month_at_the_latest_official_rate_on_or_before_today():
    screen = plan_screen(future_data((fx_rate(5, "41.50", month=12),)), "ALL")
    assert screen.months == ("2027-01",)
    assert {cell.month: cell.amount for cell in screen.total} == {"2027-01": D("4150.00") + D("1383.19")}
    assert [c.amount for c in screen.categories[0].subcategories[0].cells] == [D("5533.19")]
    assert screen.rate == PlanRate(date(2026, 12, 5), D("41.50"))


def test_plan_ahead_all_never_uses_a_rate_dated_after_today():
    future = FxRate(id="official-2027-1-1", date=date(2027, 1, 1), rate=D("99"), kind="official", method="test")  # type: ignore[arg-type]
    screen = plan_screen(future_data((fx_rate(5, "41.50", month=12), future)), "ALL")
    assert {cell.month: cell.amount for cell in screen.total} == {"2027-01": D("5533.19")}
    assert screen.rate == PlanRate(date(2026, 12, 5), D("41.50"))


def test_plan_ahead_all_refuses_when_no_official_rate_is_on_or_before_today():
    with pytest.raises(BuildRefused, match="no official rate on or before 2026-12-07"):
        plan_screen(future_data(()), "ALL")


def test_plan_ahead_all_uses_the_latest_rate_before_when_the_month_starts_today_without_one():
    screen = plan_screen(future_data((fx_rate(5, "41.50", month=12),), today=date(2027, 1, 1)), "ALL")
    assert {cell.month: cell.amount for cell in screen.total} == {"2027-01": D("5533.19")}
    assert screen.rate == PlanRate(date(2026, 12, 5), D("41.50"))


def test_plan_ahead_rate_is_none_in_uah_and_usd_and_in_all_with_uah_lines_only():
    fx = (fx_rate(5, "41.50", month=12),)
    assert plan_screen(future_data(fx), "UAH").rate is None
    assert plan_screen(future_data(fx), "USD").rate is None
    uah_only = (pl("u1", "2027-01", "Food", "Groceries", "100.00"),)
    screen = plan_screen(future_data(fx, uah_only), "ALL")
    assert screen.rate is None
    assert {cell.month: cell.amount for cell in screen.total} == {"2027-01": D("100.00")}


def test_plan_ahead_all_keeps_the_exact_day_rule_for_the_fallback_month_and_sets_no_rate():
    lines = (pl("o1", "2026-12", "Food", "Groceries", "10.00", "USD"),)
    screen = plan_screen(future_data((fx_rate(1, "41.50", month=12),), lines), "ALL")
    assert screen.months == ("2026-12",)
    assert {cell.month: cell.amount for cell in screen.total} == {"2026-12": D("415.00")}
    assert screen.rate is None


# ---------------------------------------------------------------- the editable plan shape (MF-19/T1, spec 6)


def editable_data(lines, fx=(), today=date(2026, 2, 10)) -> Data:
    summaries = (
        summary("2026-02", date(2026, 2, 1), None, True, 28, 18),
        summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, None),
    )
    return make_data(plan=lines, fx=fx, summaries=summaries, today=today)


def sub_cells(screen, category, subcategory):
    cat = next((c for c in screen.categories if c.category == category), None)
    sub = next((s for s in cat.subcategories if s.subcategory == subcategory), None) if cat else None
    return {cell.month: (cell.currency, cell.native) for cell in sub.cells} if sub else {}


def test_plan_months_start_with_the_open_month_when_it_has_lines():
    lines = (
        pl("a", "2026-01", "Food", "Cafe", "1.00"), pl("b", "2026-02", "Food", "Cafe", "2.00"),
        pl("c", "2026-03", "Food", "Cafe", "3.00"),
    )
    screen = plan_screen(editable_data(lines), "UAH")
    assert screen.months == ("2026-02", "2026-03")
    assert [cell.month for cell in screen.total] == ["2026-02", "2026-03"]


def test_plan_months_with_lines_only_in_the_open_month_show_that_month():
    screen = plan_screen(editable_data((pl("a", "2026-02", "Food", "Cafe", "2.00"),)), "UAH")
    assert screen.months == ("2026-02",)


def test_plan_screen_carries_the_open_month():
    screen = plan_screen(editable_data((pl("a", "2026-02", "Food", "Cafe", "2.00"),)), "UAH")
    assert screen.open_month == "2026-02"


def test_plan_screen_open_month_is_none_without_an_open_cycle_GUARD():
    """Guard test, not red: the field defaults to None, so the stub passes it."""
    data = make_data(plan=(pl("a", "2026-02", "Food", "Cafe", "2.00"),), summaries=(jan(open_=False),))
    assert plan_screen(data, "UAH").open_month is None


def test_sub_cell_of_a_single_line_carries_its_currency_and_native_amount():
    lines = (
        pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "110.50"),
        pl("c", "2026-02", "Food", "Pizza", "5.00", "USD"), pl("d", "2026-03", "Food", "Pizza", "6.00", "USD"),
    )
    screen = plan_screen(editable_data(lines, fx=(fx_rate(1, "40", month=2), fx_rate(1, "41", month=3))), "ALL")
    assert sub_cells(screen, "Food", "Cafe") == {"2026-02": ("UAH", D("100.00")), "2026-03": ("UAH", D("110.50"))}
    assert sub_cells(screen, "Food", "Pizza") == {"2026-02": ("USD", D("5.00")), "2026-03": ("USD", D("6.00"))}


def test_sub_cell_native_is_the_line_amount_not_the_view_converted_one():
    lines = (pl("c", "2026-02", "Food", "Pizza", "5.00", "USD"),)
    screen = plan_screen(editable_data(lines, fx=(fx_rate(1, "40", month=2),)), "ALL")
    cell = screen.categories[0].subcategories[0].cells[0]
    assert (cell.amount, cell.currency, cell.native) == (D("200.00"), "USD", D("5.00"))


def test_sub_cell_with_no_line_in_its_month_is_uah_with_no_native_amount():
    lines = (pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Pizza", "7.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert sub_cells(screen, "Food", "Cafe") == {"2026-02": ("UAH", D("100.00")), "2026-03": ("UAH", None)}
    assert sub_cells(screen, "Food", "Pizza") == {"2026-02": ("UAH", None), "2026-03": ("UAH", D("7.00"))}


@pytest.mark.parametrize("view", ["UAH", "USD", "ALL"])
def test_sub_cell_with_two_currency_lines_on_one_key_has_no_currency_and_no_native_in_every_view(view):
    lines = (pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-02", "Food", "Cafe", "5.00", "USD"))
    screen = plan_screen(editable_data(lines, fx=(fx_rate(1, "40", month=2),)), view)
    assert sub_cells(screen, "Food", "Cafe") == {"2026-02": (None, None)}


def test_a_sub_cell_with_no_subcategory_name_is_still_editable():
    lines = (pl("x", "2026-02", "Food", None, "20.00"),)  # type: ignore[arg-type]
    screen = plan_screen(editable_data(lines), "UAH")
    assert sub_cells(screen, "Food", None) == {"2026-02": ("UAH", D("20.00"))}


def test_category_and_total_cells_carry_no_currency_and_no_native_amount_GUARD():
    """Guard test, not red: the new fields default to None, so the stub passes it."""
    lines = (pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-02", "Food", "Pizza", "7.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    cells = [*screen.total, *(cell for c in screen.categories for cell in c.cells)]
    assert [(cell.amount, cell.currency, cell.native) for cell in cells] == [
        (D("107.00"), None, None), (D("107.00"), None, None)]
    assert screen.total[0].amount == D("107.00")

# ---------------------------------------------------------------- the change against the month before (MF-51/T1.1)


def changes(screen, category, subcategory=_SAME) -> list[D | None]:
    """The `change` of each shown month, of a category row or of one of its subcategory rows."""
    row = next(c for c in screen.categories if c.category == category)
    if subcategory is not _SAME:
        row = next(s for s in row.subcategories if s.subcategory == subcategory)
    return [cell.change for cell in row.cells]


def two_month_rates_data(*lines: PlanLine) -> Data:
    """February is converted at 40 and March at 41."""
    return editable_data(lines, fx=(fx_rate(1, "40", month=2), fx_rate(1, "41", month=3)), today=date(2026, 3, 10))


def test_plan_change_is_zero_for_equal_amounts_plus_for_up_and_minus_for_down():
    lines = (
        pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "100.00"),
        pl("c", "2026-04", "Food", "Cafe", "130.00"), pl("d", "2026-02", "Food", "Pizza", "50.00"),
        pl("e", "2026-03", "Food", "Pizza", "70.00"), pl("f", "2026-04", "Food", "Pizza", "40.00"),
    )
    screen = plan_screen(editable_data(lines), "UAH")
    assert changes(screen, "Food", "Cafe")[1:] == [D("0"), D("30.00")]
    assert changes(screen, "Food", "Pizza")[1:] == [D("20.00"), D("-30.00")]
    assert changes(screen, "Food")[1:] == [D("20.00"), D("0")]


def test_plan_change_of_the_first_shown_month_is_none_GUARD():
    """Guard test, not red: the field defaults to None, so the stub passes it."""
    lines = (
        pl("p", "2026-01", "Food", "Cafe", "90.00"), pl("a", "2026-02", "Food", "Cafe", "100.00"),
        pl("b", "2026-03", "Food", "Cafe", "110.00"),
    )
    screen = plan_screen(editable_data(lines), "UAH")
    assert screen.months == ("2026-02", "2026-03")
    assert (changes(screen, "Food")[0], changes(screen, "Food", "Cafe")[0]) == (None, None)


def test_plan_change_of_a_line_that_starts_is_its_amount_and_of_one_that_ends_is_minus_its_amount():
    lines = (
        pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "100.00"),
        pl("c", "2026-03", "Food", "Pizza", "70.00"), pl("d", "2026-02", "Food", "Bar", "40.00"),
    )
    screen = plan_screen(editable_data(lines), "UAH")
    assert changes(screen, "Food", "Pizza") == [None, D("70.00")]
    assert changes(screen, "Food", "Bar") == [None, D("-40.00")]
    assert changes(screen, "Food") == [None, D("30.00")]


def test_plan_change_all_is_zero_for_an_unchanged_usd_line_across_two_rates():
    screen = plan_screen(two_month_rates_data(
        pl("a", "2026-02", "Food", "Cafe", "5.00", "USD"), pl("b", "2026-03", "Food", "Cafe", "5.00", "USD"),
    ), "ALL")
    assert [c.amount for c in screen.categories[0].subcategories[0].cells] == [D("200.00"), D("205.00")]
    assert changes(screen, "Food", "Cafe") == [None, D("0")]
    assert changes(screen, "Food") == [None, D("0")]


def test_plan_change_all_values_a_changed_usd_line_at_the_later_months_rate():
    screen = plan_screen(two_month_rates_data(
        pl("a", "2026-02", "Food", "Cafe", "5.00", "USD"), pl("b", "2026-03", "Food", "Cafe", "6.00", "USD"),
    ), "ALL")
    assert [c.amount for c in screen.categories[0].subcategories[0].cells] == [D("200.00"), D("246.00")]
    assert changes(screen, "Food", "Cafe") == [None, D("41.00")]
    assert changes(screen, "Food") == [None, D("41.00")]


def test_plan_change_all_of_a_uah_and_usd_key_with_only_the_usd_line_changed():
    screen = plan_screen(two_month_rates_data(
        pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "100.00"),
        pl("c", "2026-02", "Food", "Cafe", "5.00", "USD"), pl("d", "2026-03", "Food", "Cafe", "6.00", "USD"),
    ), "ALL")
    assert [c.amount for c in screen.categories[0].subcategories[0].cells] == [D("300.00"), D("346.00")]
    assert changes(screen, "Food", "Cafe") == [None, D("41.00")]


def test_plan_change_of_a_category_is_the_sum_over_its_subcategories():
    lines = (
        pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "130.00"),
        pl("c", "2026-02", "Food", "Pizza", "80.00"), pl("d", "2026-03", "Food", "Pizza", "50.00"),
        pl("e", "2026-02", "Food", "Bar", "10.00"), pl("f", "2026-03", "Food", "Bar", "17.00"),
    )
    screen = plan_screen(editable_data(lines), "UAH")
    assert [changes(screen, "Food", s)[1] for s in ("Bar", "Cafe", "Pizza")] == [D("7.00"), D("30.00"), D("-30.00")]
    assert changes(screen, "Food") == [None, D("7.00")]


def test_plan_change_usd_view_leaves_uah_lines_out():
    screen = plan_screen(two_month_rates_data(
        pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "900.00"),
        pl("c", "2026-02", "Food", "Cafe", "5.00", "USD"), pl("d", "2026-03", "Food", "Cafe", "6.00", "USD"),
    ), "USD")
    assert changes(screen, "Food", "Cafe") == [None, D("1.00")]
    assert changes(screen, "Food") == [None, D("1.00")]


def test_plan_change_of_total_cells_is_none_GUARD():
    """Guard test, not red: the field defaults to None, so the stub passes it."""
    lines = (pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "130.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert [c.change for c in screen.total] == [None, None]


def test_plan_change_under_one_is_not_rounded():
    lines = (pl("a", "2026-02", "Food", "Cafe", "100.00"), pl("b", "2026-03", "Food", "Cafe", "100.40"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert changes(screen, "Food", "Cafe") == [None, D("0.40")]
    assert changes(screen, "Food") == [None, D("0.40")]

# ---------------------------------------------------------------- declared subcategories (MF-18/T2, R6)


def _declared(*ages: tuple[str, int]) -> Data:
    today = date(2026, 1, 21)
    return make_data(categories=("Food",), today=today,
                     subcategories=tuple(("Food", name, today - timedelta(days=age)) for name, age in ages))


def test_a_declared_subcategory_with_no_rows_appears_on_the_categories_screen():
    assert _subs(_declared(("Bakery", 0))).get("Food") == ("Bakery",)


def test_declared_subcategories_are_listed_in_name_order_with_used_ones():
    data = make_data(
        ledger=(entry("u1", category="Food", subcategory="Groceries"),), categories=("Food",),
        subcategories=(("Food", "Bakery", date(2026, 1, 21)),))
    assert _subs(data).get("Food") == ("Bakery", "Groceries")


@pytest.mark.parametrize("age", [0, 64])
def test_a_declared_subcategory_is_shown_on_day_0_and_on_day_64_the_cutoff_is_inclusive(age):
    assert _subs(_declared(("Shown", age))).get("Food") == ("Shown",)


def test_a_declared_subcategory_is_hidden_on_day_65_while_day_64_beside_it_is_shown():
    assert _subs(_declared(("Edge", 64), ("Gone", 65))).get("Food") == ("Edge",)


# ---------------------------------------------------------------- known_subcategories (MF-22/T1)


def test_known_subcategories_is_the_union_before_the_64_day_filter():
    data = make_data(ledger=(aged("old", 65, "Old"),), plan=(pl("p1", "2026-01", "Food", "Planned", "1.00"),),
                     subcategories=(("Food", "Declared", date(2026, 1, 1)),), categories=("Food",))
    assert "Old" not in subs_of(data)["Food"]
    assert known_subcategories(data).get("Food") == {"Old", "Planned", "Declared"}


def test_known_subcategories_lists_a_stored_category_with_no_subcategories_as_an_empty_set():
    data = make_data(ledger=(), plan=(), categories=("Savings",))
    assert known_subcategories(data) == {"Savings": set()}


def test_known_subcategories_maps_an_empty_plan_subcategory_to_none():
    data = make_data(ledger=(), plan=(pl("p1", "2026-01", "Food", "", "1.00"),), categories=("Food",))
    assert known_subcategories(data).get("Food") == {None}


def test_plan_cells_keys_an_empty_subcategory_as_none():
    lines = (pl("a", "2026-01", "Home", "", "100.00"),)
    cells = plan_cells(lines, "2026-01", "UAH", date(2026, 1, 5), (), base_currency="UAH")
    assert cells == {("Home", None): D("100.00")}
    assert ("Home", "") not in cells


def test_cycle_screen_joins_an_empty_subcategory_plan_with_none_spending():
    data = make_data(
        ledger=(entry("h1", category="Home", subcategory=None, amount="-30.00"),),
        plan=(pl("p1", "2026-01", "Home", "", "100.00"),),
        summaries=(jan(),),
    )
    home = cats(cycle_screen(data, "2026-01", "UAH"))["Home"]
    assert len(home.subcategories) == 1
    sub = home.subcategories[0]
    assert (sub.subcategory, sub.plan, sub.spent, sub.left) == (None, D("100.00"), D("30.00"), D("70.00"))


def test_plan_screen_returns_none_for_an_empty_subcategory():
    screen = plan_screen(editable_data((pl("a", "2026-02", "Home", "", "100.00"),)), "UAH")
    home = next(c for c in screen.categories if c.category == "Home")
    assert [s.subcategory for s in home.subcategories] == [None]


def test_plan_screen_cell_keeps_currency_and_native_for_an_empty_subcategory():
    screen = plan_screen(editable_data((pl("a", "2026-02", "Home", "", "10.00", "USD"),), fx=(fx_rate(1, "41", "official", month=2),)), "ALL")
    home = next(c for c in screen.categories if c.category == "Home")
    sub = home.subcategories[0]
    assert sub.subcategory is None
    cell = next(c for c in sub.cells if c.month == "2026-02")
    assert (cell.currency, cell.native) == ("USD", D("10.00"))


# ---------------------------------------------------------------- Income plan lines are money in, not spending


def income_plan_ledger(*extra: LedgerEntry) -> tuple[LedgerEntry, ...]:
    return (entry("f1", category="Food", subcategory="Groceries", amount="-300.00"),
            entry("h1", category="Home", subcategory="Rent", amount="-200.00"), *extra)


def income_plan_lines(month: str = "2026-01", currency: str = "UAH", *, due: int | None = None,
                      income_due: int | None = None) -> tuple[PlanLine, ...]:
    return (pl(f"food-{month}", month, "Food", "Groceries", "1000"),
            pl(f"home-{month}", month, "Home", "Rent", "500", due_day=due),
            pl(f"inc-{month}", month, "Income", "Salary", "100000", currency, due_day=income_due))


def test_this_cycle_figures_leave_out_the_income_plan_line():
    data = make_data(ledger=income_plan_ledger(), plan=income_plan_lines(), summaries=(jan(),))
    s = cycle_screen(data, "2026-01", "UAH").stats
    assert (s.plan, s.left, s.per_day_left, s.spent_pct_of_plan, s.plan_categories) == (
        D("1500"), D("1000"), D("100.00"), 33, 2)


def test_this_cycle_has_no_income_category_line_for_a_plan_only_income_line():
    data = make_data(ledger=income_plan_ledger(), plan=income_plan_lines(), summaries=(jan(),))
    lines = cycle_screen(data, "2026-01", "UAH").categories
    assert [(c.category, c.plan, c.spent) for c in lines] == [
        ("Food", D("1000"), D("300.00")), ("Home", D("500"), D("200.00"))]


def test_this_cycle_all_view_needs_no_rate_for_a_dollar_income_line():
    data = make_data(ledger=income_plan_ledger(), plan=income_plan_lines(currency="USD"), fx=(), summaries=(jan(),))
    s = cycle_screen(data, "2026-01", "ALL").stats
    assert (s.plan, s.left) == (D("1500"), D("1000"))


def test_coming_up_leaves_out_a_dated_income_line():
    data = make_data(ledger=income_plan_ledger(), plan=income_plan_lines(due=25, income_due=23), summaries=(jan(),))
    screen = cycle_screen(data, "2026-01", "UAH")
    assert [(c.category, c.subcategory, c.left) for c in screen.coming_up] == [("Home", "Rent", D("300"))]
    assert screen.due_left == D("300")


def test_coming_up_due_is_not_set_when_only_an_income_line_is_dated():
    data = make_data(ledger=income_plan_ledger(), plan=income_plan_lines(income_due=23), summaries=(jan(),))
    screen = cycle_screen(data, "2026-01", "UAH")
    assert screen.due_set is False
    assert (screen.coming_up, screen.due_left) == ((), D("0"))


def test_coming_up_with_spending_in_income_does_not_raise_and_still_counts_it_as_spent():
    ledger = income_plan_ledger(entry("i1", category="Income", subcategory="Salary", amount="-50.00"))
    data = make_data(ledger=ledger, plan=income_plan_lines(income_due=23), summaries=(jan(),))
    screen = cycle_screen(data, "2026-01", "UAH")
    assert screen.coming_up == ()
    assert (screen.stats.spent, screen.stats.plan) == (D("550.00"), D("1500"))


def test_months_plan_average_and_history_leave_out_income_plan_lines():
    ledger = income_plan_ledger(
        entry("f0", category="Food", subcategory="Groceries", amount="-100.00", month="2025-12"))
    plan = (*income_plan_lines(), pl("food-12", "2025-12", "Food", "Groceries", "700"),
            pl("inc-12", "2025-12", "Income", "Salary", "90000"))
    summaries = (summary("2025-12", date(2025, 12, 1), date(2025, 12, 31), False, 31, None), jan(False),
                 summary("2026-02", date(2026, 2, 1), None, True, 28, 10))
    screen = months_screen(make_data(ledger=ledger, plan=plan, summaries=summaries), "UAH")
    assert [(r.month, r.plan) for r in screen.overview] == [
        ("2026-02", D("0")), ("2026-01", D("1500")), ("2025-12", D("700"))]
    assert screen.averages.plan == D("1100")
    assert [r.category for r in screen.history.rows] == ["Food", "Home"]


def test_plan_page_lists_income_apart_from_the_categories_and_leaves_it_out_of_the_total():
    plan = (*income_plan_lines(currency="USD"), *income_plan_lines("2026-02"))
    data = make_data(ledger=income_plan_ledger(), plan=plan, fx=(fx_rate(1, "40"),), summaries=(jan(),))
    screen = plan_screen(data, "ALL")
    assert screen.months == ("2026-01", "2026-02")
    assert [s.subcategory for s in screen.income] == ["Salary"]
    assert [c.amount for c in screen.income_total] == [D("4000000.00"), D("100000")]
    assert [(c.amount, c.native, c.currency) for c in screen.income[0].cells] == [
        (D("4000000.00"), D("100000"), "USD"), (D("100000"), D("100000"), "UAH")]
    assert [(c.month, c.amount) for c in screen.total] == [("2026-01", D("1500")), ("2026-02", D("1500"))]


def test_a_category_that_only_contains_the_word_income_is_ordinary_plan():
    plan = (pl("food", "2026-01", "Food", "Groceries", "1000"),
            pl("tax", "2026-01", "Income tax", "Quarterly", "400", due_day=25))
    data = make_data(ledger=(entry("f1", category="Food", subcategory="Groceries", amount="-300.00"),),
                     plan=plan, summaries=(jan(),))
    screen = cycle_screen(data, "2026-01", "UAH")
    s = screen.stats
    assert (s.plan, s.left, s.per_day_left, s.spent_pct_of_plan, s.plan_categories) == (
        D("1400"), D("1100"), D("110.00"), 21, 2)
    assert [c.category for c in screen.categories] == ["Food", "Income tax"]
    assert ([c.category for c in screen.coming_up], screen.due_left, screen.due_set) == (["Income tax"], D("400"), True)
    months = months_screen(data, "UAH")
    assert [r.plan for r in months.overview] == [D("1400")]
    assert [r.category for r in months.history.rows] == ["Food", "Income tax"]
    assert [c.amount for c in plan_screen(data, "UAH").total] == [D("1400")]


# ---------------------------------------------------------------- the income block and what is left (MF-51/T2)


def money_lines(*income: PlanLine) -> tuple[PlanLine, ...]:
    """February plans 1500.50 of spending and March 1200.25."""
    return (
        pl("f2", "2026-02", "Food", "Cafe", "1000.50"), pl("h2", "2026-02", "Home", "Rent", "500.00"),
        pl("f3", "2026-03", "Food", "Cafe", "700.25"), pl("h3", "2026-03", "Home", "Rent", "500.00"),
        *income,
    )


def inc(pid: str, month: str, source: str | None, amount: str, currency: str = "UAH", **kwargs) -> PlanLine:
    return pl(pid, month, "Income", source, amount, currency, **kwargs)  # type: ignore[arg-type]


def amounts(cells) -> list[tuple[str, D]]:
    return [(c.month, c.amount) for c in cells]


def both(feb: str, mar: str) -> list[tuple[str, D]]:
    return [("2026-02", D(feb)), ("2026-03", D(mar))]


def test_plan_income_is_listed_in_income_and_not_in_categories():
    lines = money_lines(inc("i2", "2026-02", "Main job", "2000.00"), inc("i3", "2026-03", "Main job", "2000.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert [c.category for c in screen.categories] == ["Food", "Home"]
    assert [(s.subcategory, amounts(s.cells)) for s in screen.income] == [("Main job", both("2000.00", "2000.00"))]


def test_plan_income_sources_are_sorted_like_subcategories():
    lines = money_lines(
        inc("a", "2026-02", "Side job", "1.00"), inc("b", "2026-02", "Main job", "2.00"),
        inc("c", "2026-03", None, "3.00"), inc("d", "2026-03", "Bonus", "4.00"),
    )
    screen = plan_screen(editable_data(lines), "UAH")
    assert [s.subcategory for s in screen.income] == [None, "Bonus", "Main job", "Side job"]


def test_plan_income_total_adds_the_sources_of_each_month():
    lines = money_lines(
        inc("a", "2026-02", "Main job", "2000.10"), inc("b", "2026-02", "Side job", "300.05"),
        inc("c", "2026-03", "Main job", "2000.10"),
    )
    screen = plan_screen(editable_data(lines), "UAH")
    assert amounts(screen.income_total) == both("2300.15", "2000.10")


def test_plan_income_total_is_zero_in_every_shown_month_without_income_lines():
    screen = plan_screen(editable_data(money_lines()), "UAH")
    assert amounts(screen.income_total) == both("0", "0")


@pytest.mark.parametrize("income, left", [
    ("2000.00", ("499.50", "799.75")),
    ("1500.50", ("0.00", "300.25")),
    ("1000.01", ("-500.49", "-200.24")),
])
def test_plan_left_is_income_minus_the_planned_total_to_the_kopeck(income, left):
    lines = money_lines(inc("i2", "2026-02", "Main job", income), inc("i3", "2026-03", "Main job", income))
    screen = plan_screen(editable_data(lines), "UAH")
    assert amounts(screen.left) == both(*left)


def test_plan_left_shows_only_once_an_income_line_is_above_zero():
    def left(*income: PlanLine):
        return amounts(plan_screen(editable_data(money_lines(*income)), "UAH").left)

    assert left() == []
    assert left(inc("z", "2026-02", "Main job", "0")) == []
    assert left(inc("k", "2026-02", "Main job", "0.01")) == both("-1500.49", "-1200.25")


def test_plan_left_with_income_in_one_month_covers_every_month():
    lines = money_lines(inc("i3", "2026-03", "Side job", "5000.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert amounts(screen.left) == both("-1500.50", "3799.75")


def test_plan_left_stays_in_usd_view_when_the_only_source_is_uah():
    lines = money_lines(
        inc("i2", "2026-02", "Main job", "2000.00"), pl("u", "2026-02", "Food", "Cafe", "10.00", "USD"))
    screen = plan_screen(editable_data(lines), "USD")
    assert amounts(screen.income_total) == [("2026-02", D("0")), ("2026-03", D("0"))]
    assert amounts(screen.left) == [("2026-02", D("-10.00")), ("2026-03", D("0"))]


@pytest.mark.parametrize("view, income, left", [
    ("UAH", ("0", "0"), ("-1500.50", "-1200.25")),
    ("USD", ("100.00", "100.00"), ("100.00", "100.00")),
    ("ALL", ("4000.00", "4100.00"), ("2499.50", "2899.75")),
])
def test_plan_usd_income_in_each_view(view, income, left):
    lines = money_lines(inc("i2", "2026-02", "Side job", "100.00", "USD"), inc("i3", "2026-03", "Side job", "100.00", "USD"))
    screen = plan_screen(two_month_rates_data(*lines), view)
    assert amounts(screen.income_total) == both(*income)
    assert amounts(screen.left) == both(*left)


def test_plan_income_source_cells_carry_change_currency_and_native():
    screen = plan_screen(two_month_rates_data(
        inc("a", "2026-02", "Side job", "100.00", "USD"), inc("b", "2026-03", "Side job", "90.00", "USD"),
    ), "ALL")
    assert [(s.subcategory, [(c.amount, c.change, c.currency, c.native) for c in s.cells]) for s in screen.income] == [
        ("Side job", [(D("4000.00"), None, "USD", D("100.00")), (D("3690.00"), D("-410.00"), "USD", D("90.00"))])]


def test_plan_income_source_cells_carry_the_due_day():
    lines = money_lines(inc("a", "2026-02", "Main job", "1.00", due_day=25), inc("b", "2026-03", "Main job", "1.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert [[c.due_day for c in s.cells] for s in screen.income] == [[25, None]]


def dated(line: PlanLine, day: int, prev: bool = False) -> PlanLine:
    return dataclasses.replace(line, due_day=day, due_prev_month=prev)


def payouts(cells) -> list[tuple[int | None, bool, date | None]]:
    return [(c.due_day, c.due_prev_month, c.payout_date) for c in cells]


def test_plan_income_cell_carries_day_flag_and_date():
    lines = money_lines(dated(inc("a", "2026-02", "Main job", "1.00"), 30, True),
                        dated(inc("b", "2026-03", "Main job", "1.00"), 25))
    screen = plan_screen(editable_data(lines), "UAH")
    assert payouts(screen.income[0].cells) == [(30, True, date(2026, 1, 30)), (25, False, date(2026, 3, 25))]


def test_plan_income_cell_without_a_day_has_no_payout_date():
    lines = money_lines(inc("a", "2026-02", "Main job", "1.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert payouts(screen.income[0].cells) == [(None, False, None), (None, False, None)]


@pytest.mark.parametrize("view", ["UAH", "USD", "ALL"])
def test_plan_income_cell_of_two_lines_takes_the_earliest_date_and_its_day_in_every_view(view):
    screen = plan_screen(two_month_rates_data(
        dated(inc("a", "2026-02", "Job", "1.00"), 5), dated(inc("b", "2026-02", "Job", "1.00", "USD"), 25, True),
        dated(inc("c", "2026-03", "Job", "1.00"), 20, True), dated(inc("d", "2026-03", "Job", "1.00", "USD"), 3),
    ), view)
    assert payouts(screen.income[0].cells) == [(25, True, date(2026, 1, 25)), (20, True, date(2026, 2, 20))]


def test_plan_spending_cell_has_no_payout_date():
    lines = money_lines(dated(pl("r", "2026-02", "Home", "Water", "1.00"), 5))
    screen = plan_screen(editable_data(lines), "UAH")
    cells = [c for cat in screen.categories for sub in cat.subcategories for c in sub.cells]
    assert {(c.due_prev_month, c.payout_date) for c in cells} == {(False, None)}


def test_plan_change_does_not_move_with_the_payout_date():
    plain = (inc("a", "2026-02", "Main job", "1.00"), inc("b", "2026-03", "Main job", "3.00"))
    moved = (dated(plain[0], 30, True), dated(plain[1], 2))
    changes = [[c.change for c in plan_screen(editable_data(money_lines(*lines)), "UAH").income[0].cells]
               for lines in (plain, moved)]
    assert changes == [[None, D("2.00")], [None, D("2.00")]]


def test_this_cycle_is_the_same_with_and_without_payout_dates():
    spending = pl("r", "2026-01", "Home", "Rent", "500", due_day=25)
    plain = inc("i", "2026-01", "Salary", "100000")
    screens_ = [cycle_screen(make_data(plan=(spending, line), summaries=(jan(),)), "2026-01", "UAH")
                for line in (plain, dated(plain, 30, True), dated(plain, 24))]
    assert screens_[0] == screens_[1] == screens_[2]
    assert names(screens_[0]) == [("Home", "Rent")]


def test_plan_income_total_and_left_carry_no_change():
    lines = money_lines(inc("i2", "2026-02", "Main job", "2000.00"), inc("i3", "2026-03", "Main job", "3000.00"))
    screen = plan_screen(editable_data(lines), "UAH")
    assert [c.change for c in screen.income_total] == [None, None]
    assert [c.change for c in screen.left] == [None, None]


def test_plan_income_lines_do_not_move_categories_or_total():
    lines = money_lines(inc("i2", "2026-02", "Main job", "2000.00"), inc("i3", "2026-03", "Side job", "50.00"))
    with_income = plan_screen(editable_data(lines), "UAH")
    without = plan_screen(editable_data(money_lines()), "UAH")
    assert (with_income.categories, with_income.total) == (without.categories, without.total)


def test_plan_income_only_before_the_open_month_shows_no_left_until_it_is_moved_to_a_shown_month():
    old = plan_screen(editable_data(money_lines(inc("i1", "2026-01", "Main job", "2000.00"))), "UAH")
    assert (amounts(old.left), old.income, amounts(old.income_total)) == ([], (), both("0", "0"))
    moved = plan_screen(editable_data(money_lines(inc("i1", "2026-02", "Main job", "2000.00"))), "UAH")
    assert amounts(moved.left) == both("499.50", "-1200.25")


# ---------------------------------------------------------------- a cycle that has not started


def not_started_data(rates, *, start: date = date(2026, 1, 1), today: date = date(2026, 1, 21)) -> Data:
    """January is open from `start`; February is the last cycle and has not started."""
    summaries = (
        summary("2026-02", date(2026, 2, 1), None, False, None, None),
        summary("2026-01", start, date(2026, 1, 31), True, 31, 10),
    )
    plan = (pl("a", "2026-01", "Travel", "Trains", "10.00", "USD"), pl("b", "2026-02", "Travel", "Trains", "10.00", "USD"))
    return make_data(plan=plan, fx=rates, summaries=summaries, today=today)


def test_months_averages_leave_out_a_cycle_that_has_not_started():
    ledger = (entry("s0", amount="-100.00", month="2025-12"), entry("s2", amount="-900.00", month="2026-02"))
    summaries = (
        summary("2025-12", date(2025, 12, 1), date(2025, 12, 31), False, 31, 0),
        summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), True, 31, 10),
        summary("2026-02", date(2026, 2, 1), None, False, None, None),
    )
    averages = months_screen(make_data(ledger=ledger, summaries=summaries), "UAH").averages
    assert (averages.cycles_counted, averages.spent) == (1, D("100.00"))


def test_a_future_cycle_converts_its_plan_at_the_latest_official_rate_up_to_today():
    data = not_started_data((fx_rate(1, "40"), fx_rate(20, "41"), fx_rate(25, "99")))
    assert cycle_screen(data, "2026-02", "ALL").stats.plan == D("410.00")
    assert {row.month: row.plan for row in months_screen(data, "ALL").overview}["2026-02"] == D("410.00")


def test_a_started_cycle_without_a_rate_on_its_first_day_uses_the_latest_one_before():
    data = not_started_data((fx_rate(2, "40"), fx_rate(6, "50")), start=date(2026, 1, 5))
    assert cycle_screen(data, "2026-01", "ALL").stats.plan == D("400.00")
    assert {row.month: row.plan for row in months_screen(data, "ALL").overview}["2026-01"] == D("400.00")


# ---------------------------------------------------------------- the base currency (MF-50/T3)

def _eur_budget(data: Data) -> screens.Budget:
    return dataclasses.replace(_budget(data), base_currency="EUR")


def _eur_screen(lines, fx=()):
    try:
        return screens.plan_screen(_eur_budget(editable_data(lines, fx=fx)), "ALL")
    except BuildRefused as refusal:
        pytest.fail(f"refused: {refusal.reason}")


def test_a_plan_line_in_the_base_currency_has_its_own_amount_and_no_rate_is_looked_for():
    screen = _eur_screen((pl("a", "2026-02", "Food", "Cafe", "33.33", "EUR"),))
    assert {c.month: c.amount for c in screen.total} == {"2026-02": D("33.33")}
    assert screen.rate is None


def test_an_empty_plan_cell_has_the_base_currency():
    lines = (pl("a", "2026-02", "Food", "Cafe", "2.00", "EUR"), pl("b", "2026-03", "Food", "Bar", "3.00", "EUR"))
    screen = _eur_screen(lines, fx=(fx_rate(1, "40.00", month=2), fx_rate(5, "41.50", month=2)))
    assert sub_cells(screen, "Food", "Cafe")["2026-03"] == ("EUR", None)


def test_with_a_base_of_usd_the_plan_shows_no_rate():
    data = future_data((fx_rate(5, "41.50", month=12),))
    screen = screens.plan_screen(dataclasses.replace(_budget(data), base_currency="USD"), "ALL")
    assert screen.rate is None


def _meta_with(settings):
    found = screens.meta(
        (), categories=(), category_colours={}, to_review_count=0, today=date(2026, 1, 21), waiting_salaries=(),
        settings=settings)
    return found.base_currency, found.currencies, found.months_by


def test_meta_without_a_settings_document_says_uah_and_salary():
    assert _meta_with(NO_SETTINGS) == ("UAH", ("UAH", "USD"), "salary")


def test_meta_carries_the_settings():
    assert _meta_with(by_calendar("2026-01", "EUR")) == ("EUR", ("EUR",), "calendar")


def test_a_plan_line_in_another_currency_is_not_multiplied_by_a_uah_rate_with_another_base():
    lines = (pl("a", "2026-02", "Food", "Cafe", "10.00", "UAH"),)
    data = editable_data(lines, fx=(fx_rate(1, "40.00", month=2),))
    with pytest.raises(BuildRefused):
        screens.plan_screen(dataclasses.replace(_budget(data), base_currency="USD"), "ALL")
