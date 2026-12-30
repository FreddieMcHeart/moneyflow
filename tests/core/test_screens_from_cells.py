"""The builders fed month cells and stored rows, as a page reads them. Mock data only."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from moneyflow.core import screens
from moneyflow.core.totals import TotalCell, month_totals
from tests.core.ledger_sums import income_rows, spent_rows
from tests.core.test_screens import entry, summary, usd

TODAY = date(2026, 2, 10)
VIEWS = ("UAH", "USD", "ALL")
MONTHS = ("2026-01", "2026-02")
SUMMARIES = (
    summary("2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, 0),
    summary("2026-02", date(2026, 2, 1), None, True, 31, 21),
)


def mixed_ledger():
    """A split, a reimbursement, two currencies, unresolved rows, a sum of 0 and rows with no subcategory."""
    return (
        entry("split", part=0, subcategory="Groceries", amount="-60.00"),
        entry("split", part=1, category="Home", subcategory=None, amount="-40.00"),
        entry("shop", subcategory="Groceries", amount="-300.00"),
        entry("back", subcategory="Groceries", amount="25.00", direction="reimbursement"),
        entry("bare", amount="-15.00"),
        usd("abroad", "-10.00", "-410.00", subcategory="Groceries"),
        entry("zero-out", category="Fees", amount="-9.00"),
        entry("zero-in", category="Fees", amount="9.00", direction="reimbursement"),
        entry("pay", category="Income", amount="1000.00", direction="income"),
        usd("usdpay", "50.00", "2050.00", category="Income", direction="income"),
        entry("open", category=None, amount="-77.00", status="unresolved"),
        entry("openin", category=None, amount="11.00", direction="income", status="unresolved"),
        entry("febfood", month="2026-02", amount="-21.00"),
        usd("febusd", "-2.00", "-84.00", month="2026-02", category="Travel", subcategory="Taxi"),
        entry("febpay", month="2026-02", category="Income", amount="500.00", direction="income"),
    )


def budget(today: date = TODAY, plan=()) -> screens.Budget:
    return screens.Budget(summaries=SUMMARIES, plan_lines=tuple(plan), fx_rates=(), today=today, base_currency="UAH")


def expected_spent(ledger, month: str, view: str) -> dict[tuple[str, str | None], tuple[D, int]]:
    out: dict[tuple[str, str | None], tuple[D, int]] = {}
    for e, v in spent_rows(ledger, month, view):
        spent, count = out.get((e.category, e.subcategory), (D(0), 0))
        out[(e.category, e.subcategory)] = (spent - v, count + 1)
    return out


def expected_income(ledger, month: str, view: str) -> tuple[D, int]:
    rows = income_rows(ledger, month, view)
    return sum((v for _, v in rows), D(0)), len(rows)


def cycle(cells, view: str = "UAH", month: str = "2026-01") -> screens.CycleScreen:
    return screens.cycle_screen(
        budget(), cells, month, view, unresolved=(), account_names={}, bank_to=None, income_accounts=frozenset())


@pytest.mark.parametrize("view", VIEWS)
def test_cycle_screen_from_cells_equals_the_sums_of_the_ledger_rows(view):
    ledger = mixed_ledger()
    totals = month_totals(ledger)
    for month in MONTHS:
        screen = cycle(totals[month], view, month)
        lines = {(c.category, s.subcategory): (s.spent, s.count) for c in screen.categories for s in c.subcategories}
        assert lines == expected_spent(ledger, month, view)
        assert (screen.stats.income, screen.stats.income_count) == expected_income(ledger, month, view)
        assert screen.stats.spent == sum((spent for spent, _ in expected_spent(ledger, month, view).values()), D(0))


@pytest.mark.parametrize("view", VIEWS)
def test_months_screen_from_cells_equals_the_sums_of_the_ledger_rows(view):
    ledger = mixed_ledger()
    screen = screens.months_screen(budget(), month_totals(ledger), view)
    for row in screen.overview:
        assert row.income == expected_income(ledger, row.month, view)[0]
        assert row.spent == sum((s for s, _ in expected_spent(ledger, row.month, view).values()), D(0))
    want: dict[tuple[str, str], tuple[D, int]] = {}
    for month in MONTHS:
        for (category, _), (spent, count) in expected_spent(ledger, month, view).items():
            total, n = want.get((category, month), (D(0), 0))
            want[(category, month)] = (total + spent, n + count)
    got = {(r.category, c.month): (c.spent, c.count) for r in screen.history.rows for c in r.cells if c.count}
    assert got == want


def test_known_subcategories_from_cells_equal_those_of_the_kept_ledger_rows():
    ledger = mixed_ledger()
    want: dict[str, set[str | None]] = {"Unused": set()}
    for e in ledger:
        if e.status == "kept" and e.category is not None:
            want.setdefault(e.category, set()).add(e.subcategory)
    assert screens.known_subcategories(
        month_totals(ledger), plan_lines=(), categories=("Unused",), subcategories=()) == want


def cell(category: str, *, spent: str = "0", spent_count: int = 0, income: str = "0", income_count: int = 0) -> TotalCell:
    return TotalCell(
        category=category, subcategory=None, currency="UAH", spent=D(spent), spent_uah=D(spent), spent_count=spent_count,
        income=D(income), income_uah=D(income), income_count=income_count, last_kept=date(2026, 1, 5))


INCOME_ONLY = (cell("Food", spent="-10", spent_count=1), cell("Salary", income="900", income_count=1))


def test_cell_with_income_only_gives_no_category_line_on_the_cycle_screen():
    screen = cycle(INCOME_ONLY)
    assert [(c.category, c.spent) for c in screen.categories] == [("Food", D("10"))]
    assert (screen.stats.income, screen.stats.income_count) == (D("900"), 1)


def test_cell_with_income_only_gives_no_history_row_on_the_months_screen():
    screen = screens.months_screen(budget(), {"2026-01": INCOME_ONLY}, "UAH")
    assert [r.category for r in screen.history.rows] == ["Food"]


def test_cell_with_spent_zero_and_two_counted_rows_gives_a_category_line():
    screen = cycle((cell("Fees", spent="0", spent_count=2),))
    assert [(c.category, c.spent, c.count) for c in screen.categories] == [("Fees", D("0"), 2)]


def categories_of(ledger) -> dict[str, tuple[str | None, ...]]:
    screen = screens.categories_screen(budget(), month_totals(ledger), categories=("Food",), subcategories=())
    return {c.category: c.subcategories for c in screen.categories}


def aged(tid: str, days: int, subcategory: str):
    day = TODAY - timedelta(days=days)
    return entry(tid, subcategory=subcategory, month=f"{day.year}-{day.month:02d}", day=day.day)


def test_last_kept_on_the_64_day_cutoff_keeps_the_subcategory():
    assert categories_of((aged("edge", 64, "Edge"),)) == {"Food": ("Edge",)}


def test_last_kept_one_day_before_the_64_day_cutoff_hides_the_subcategory():
    assert categories_of((aged("edge", 65, "Edge"), aged("new", 0, "Fresh"))) == {"Food": ("Fresh",)}


def test_cell_of_unresolved_rows_only_adds_no_category():
    pending = entry("pending", category="Ghost", subcategory="Boo", status="unresolved", month="2026-02")
    assert categories_of((aged("new", 0, "Fresh"), pending)) == {"Food": ("Fresh",)}


def stored(tid: str, *, description: str, whole_row: bool = True) -> screens.StoredRow:
    row = entry(tid)
    return screens.StoredRow(
        entry=row.__class__(**{**row.__dict__, "decided_by": "rule:r1"}), description=description, comment="",
        mcc=None, whole_row=whole_row, ruling_owner=None)


def transaction_rows(rows, text: str | None = None) -> list[screens.TxRow]:
    screen = screens.transactions_screen(
        rows, "2026-01", "UAH", None, text, account_names={"acc1": "Main card"}, not_counted=(),
        income_accounts=frozenset())
    return [r for g in screen.groups for r in g.rows]


def test_search_for_none_finds_no_row_because_of_an_empty_comment():
    rows = (stored("plain", description="Transfer"), stored("named", description="Nonet cafe"))
    assert [r.transaction_id for r in transaction_rows(rows, "none")] == ["named"]


def test_row_that_is_not_the_whole_transaction_is_not_editable():
    rows = (stored("whole", description="a"), stored("piece", description="b", whole_row=False))
    assert {r.transaction_id: r.editable for r in transaction_rows(rows)} == {"whole": True, "piece": False}
