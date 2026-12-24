"""Month cells and account movements added up from a built ledger. Synthetic data only."""

import dataclasses
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from moneyflow.core.model import BuildRefused, CashEdit, LedgerEntry, Transfer
from moneyflow.core.totals import AccountTotal, TotalCell, account_totals, month_totals
from tests.core._builders import account, debt_account, debt_ruling, inputs, investment_account, tx
from tests.core.ledger_sums import income_rows, spent_rows

_SAME = object()


def entry(
    tid: str = "t1",
    amount: str = "-100.00",
    day: date = date(2026, 1, 5),
    category: str | None = "Food",
    subcategory: str | None = None,
    currency: str = "UAH",
    status: str = "kept",
    direction: str = "expense",
    month: str | None = "2026-01",
    amount_uah: object = _SAME,
    account_id: str = "acc1",
    reason: str | None = None,
) -> LedgerEntry:
    uah = amount if amount_uah is _SAME else amount_uah
    return LedgerEntry(
        transaction_id=tid, part=0, date=day, account_id=account_id, category=category, subcategory=subcategory,
        amount=D(amount), currency=currency,
        status=status,  # type: ignore[arg-type]
        reason=reason, decided_by=None,
        direction=direction,  # type: ignore[arg-type]
        via=None, budget_month=month,
        amount_uah=None if uah is None else D(uah),  # type: ignore[arg-type]
        rate=None, rate_kind=None,
    )


def cell(
    category: str | None = "Food",
    subcategory: str | None = None,
    currency: str = "UAH",
    spent: tuple[str, str, int] = ("0", "0", 0),
    income: tuple[str, str, int] = ("0", "0", 0),
    last_kept: date | None = date(2026, 1, 5),
) -> TotalCell:
    """spent and income are (amount, amount in UAH, rows)."""
    return TotalCell(
        category=category, subcategory=subcategory, currency=currency,
        spent=D(spent[0]), spent_uah=D(spent[1]), spent_count=spent[2],
        income=D(income[0]), income_uah=D(income[1]), income_count=income[2],
        last_kept=last_kept,
    )


def debt_total(account_id: str, moved: str) -> AccountTotal:
    return AccountTotal(account_id, "debt", D(moved), None, None, None)


def investment_total(account_id: str, contributed: str, withdrawn: str) -> AccountTotal:
    return AccountTotal(account_id, "investment", None, D(contributed), D(withdrawn), None)


def cash_total(*days: tuple[date, str]) -> AccountTotal:
    return AccountTotal("cash", "cash", None, None, None, tuple((day, D(amount)) for day, amount in days))


def cash():
    return dataclasses.replace(account("cash", kind="cash", cash_from=date(2026, 1, 10)), cash_opening=D("1000.00"))


def cash_inputs(*edits):
    return dataclasses.replace(inputs(accounts=(account(), cash())), cash_edits=tuple(edits))


def cash_spending(tid: str, amount: str, day: date, **fields: object) -> LedgerEntry:
    return entry(tid, amount, day, account_id="cash", **fields)  # type: ignore[arg-type]


# ---------------------------------------------------------------- month totals


def test_kept_expense_is_spent_in_its_cell():
    ledger = (entry(amount="-100.00"),)
    assert month_totals(ledger) == {"2026-01": (cell(spent=("-100.00", "-100.00", 1)),)}


def test_kept_income_is_income_in_its_cell():
    ledger = (entry(amount="500.00", category="Income", direction="income"),)
    assert month_totals(ledger) == {"2026-01": (cell("Income", income=("500.00", "500.00", 1)),)}


def test_unresolved_income_is_income_without_a_last_kept_date():
    ledger = (entry(amount="70.00", category=None, direction="income", status="unresolved"),)
    assert month_totals(ledger) == {"2026-01": (cell(None, income=("70.00", "70.00", 1), last_kept=None),)}


def test_unresolved_expense_gives_a_cell_with_zeros_and_no_last_kept_date():
    ledger = (entry(amount="-40.00", category=None, status="unresolved"),)
    assert month_totals(ledger) == {"2026-01": (cell(None, last_kept=None),)}


def test_a_kept_expense_without_a_category_is_not_spent():
    (only,) = month_totals((entry(category=None),))["2026-01"]
    assert (only.spent, only.spent_count) == (D(0), 0)


def test_excluded_and_outside_cycle_rows_give_no_cell():
    ledger = (
        entry("a", "-100.00"),
        entry("b", "-7.00", category="Excluded", status="excluded", amount_uah=None),
        entry("c", "-9.00", category="Outside", status="outside_cycle", month=None),
    )
    assert month_totals(ledger) == {"2026-01": (cell(spent=("-100.00", "-100.00", 1)),)}


def test_a_waiting_row_gives_no_cell():
    ledger = (
        entry("a", "-100.00"),
        entry("b", "500.00", category="Income", direction="income", status="waiting", month=None),
    )
    assert month_totals(ledger) == {"2026-01": (cell(spent=("-100.00", "-100.00", 1)),)}


def test_a_reimbursement_lowers_spent_of_its_category_and_counts_as_a_row():
    ledger = (entry("a", "-100.00"), entry("b", "30.00", direction="reimbursement"))
    assert month_totals(ledger) == {"2026-01": (cell(spent=("-70.00", "-70.00", 2)),)}


def test_two_currencies_give_two_cells():
    ledger = (entry("a", "-100.00"), entry("b", "-2.00", currency="USD", amount_uah="-83.00"))
    assert month_totals(ledger) == {"2026-01": (
        cell(spent=("-100.00", "-100.00", 1)),
        cell(currency="USD", spent=("-2.00", "-83.00", 1)),
    )}


def test_a_cell_that_adds_up_to_zero_stays():
    ledger = (entry("a", "-100.00"), entry("b", "100.00", direction="reimbursement"))
    assert month_totals(ledger) == {"2026-01": (cell(spent=("0.00", "0.00", 2)),)}


def test_no_subcategory_is_its_own_cell():
    ledger = (entry("a", "-10.00", subcategory="Cafe"), entry("b", "-3.00"))
    assert month_totals(ledger) == {"2026-01": (
        cell(spent=("-3.00", "-3.00", 1)),
        cell(subcategory="Cafe", spent=("-10.00", "-10.00", 1)),
    )}


def test_cells_are_sorted_by_category_subcategory_and_currency_with_none_first():
    ledger = (
        entry("a", category="Transport"),
        entry("b", subcategory="Cafe", currency="USD"),
        entry("c", subcategory="Cafe"),
        entry("d", subcategory="Bar"),
        entry("e"),
        entry("f", category=None, status="unresolved"),
    )
    cells = month_totals(ledger).get("2026-01", ())
    assert [(c.category, c.subcategory, c.currency) for c in cells] == [
        (None, None, "UAH"),
        ("Food", None, "UAH"),
        ("Food", "Bar", "UAH"),
        ("Food", "Cafe", "UAH"),
        ("Food", "Cafe", "USD"),
        ("Transport", None, "UAH"),
    ]


def test_last_kept_is_the_latest_kept_date_and_an_unresolved_later_row_does_not_move_it():
    ledger = (
        entry("a", day=date(2026, 1, 3)),
        entry("b", day=date(2026, 1, 9)),
        entry("c", day=date(2026, 1, 6)),
        entry("d", day=date(2026, 1, 20), status="unresolved"),
    )
    assert month_totals(ledger) == {
        "2026-01": (cell(spent=("-300.00", "-300.00", 3), last_kept=date(2026, 1, 9)),)
    }


@pytest.mark.parametrize("direction", ["expense", "income"])
def test_a_counted_row_without_a_uah_amount_is_refused_by_name(direction):
    ledger = (entry("nouah", "-2.00", currency="USD", direction=direction, amount_uah=None),)
    with pytest.raises(BuildRefused, match="not converted to UAH") as refused:
        month_totals(ledger)
    assert refused.value.transaction_id == "nouah"


def test_a_kept_row_with_no_month_goes_under_none():
    ledger = (entry(month=None),)
    assert month_totals(ledger) == {None: (cell(spent=("-100.00", "-100.00", 1)),)}


def _mixed_ledger() -> tuple[LedgerEntry, ...]:
    return (
        entry("a", "-100.00"),
        entry("b", "30.00", direction="reimbursement"),
        entry("c", "-2.00", currency="USD", amount_uah="-83.00", subcategory="Cafe"),
        entry("d", "500.00", category="Income", direction="income"),
        entry("e", "10.00", category="Income", currency="USD", direction="income", amount_uah="415.00"),
        entry("f", "70.00", category=None, direction="income", status="unresolved"),
        entry("g", "-40.00", category=None, status="unresolved"),
        entry("h", "-9.00", status="excluded", amount_uah=None),
        entry("i", "-11.00", month="2026-02"),
        entry("j", "900.00", category="Income", direction="income", month="2026-02"),
    )


def _by_key(pairs) -> dict:
    found: dict = {}
    for e, v in pairs:
        total, count = found.get((e.category, e.subcategory), (D(0), 0))
        found[(e.category, e.subcategory)] = (total + v, count + 1)
    return found


def _from_cells(cells, view: str, figure: str) -> dict:
    found: dict = {}
    for c in cells:
        count = getattr(c, f"{figure}_count")
        if count and view in ("ALL", c.currency):
            amount = getattr(c, f"{figure}_uah" if view == "ALL" else figure)
            total, rows = found.get((c.category, c.subcategory), (D(0), 0))
            found[(c.category, c.subcategory)] = (total + amount, rows + count)
    return found


@pytest.mark.parametrize("month", ["2026-01", "2026-02"])
@pytest.mark.parametrize("view", ["UAH", "USD", "ALL"])
def test_spent_and_income_per_view_equal_the_rows_the_screens_add_up(month, view):
    ledger = _mixed_ledger()
    totals = month_totals(ledger)
    assert month in totals
    assert _from_cells(totals[month], view, "spent") == _by_key(spent_rows(ledger, month, view))
    assert _from_cells(totals[month], view, "income") == _by_key(income_rows(ledger, month, view))


# ---------------------------------------------------------------- account totals: debt and investment


def test_debt_and_investment_accounts_with_no_movement_are_there_with_zeros_by_account_id():
    accounts = (account(), investment_account("zfund", "Fund", "50.00"), debt_account("alice", "Alice", "100.00"))
    assert account_totals((), inputs(accounts=accounts)) == (
        debt_total("alice", "0"),
        investment_total("zfund", "0", "0"),
    )


def test_a_cash_account_with_no_movement_is_there_with_no_days():
    assert account_totals((), cash_inputs()) == (cash_total(),)


def test_debt_moved_is_lent_minus_repaid_with_transfers_and_without_the_opening_balance():
    accounts = (account(), cash(), debt_account("alice", "Alice", "100.00"))
    base = inputs(
        accounts=accounts,
        transactions=(tx("lent", amount="500.00"), tx("back", amount="200.00", direction="income", day=2)),
        rulings=(debt_ruling("lent"), debt_ruling("back", kind="repaid")),
    )
    at = datetime(2026, 1, 15, 12, 0)
    transfer = Transfer("x", at.date(), at, "cash", "alice", D("50.00"), "UAH", None, at)
    totals = account_totals((), dataclasses.replace(base, transfers=(transfer,)))
    assert [t for t in totals if t.kind == "debt"] == [debt_total("alice", "350.00")]


def test_an_investment_row_outside_every_cycle_counts_in_the_account_and_in_no_month():
    ledger = (
        entry("in", "-300.00", category="Investments", subcategory="Fund", status="outside_cycle", month=None),
        entry("out", "40.00", category="Investments", subcategory="Fund", direction="reimbursement"),
    )
    accounts = (account(), investment_account("fund", "Fund", "50.00"))
    assert account_totals(ledger, inputs(accounts=accounts)) == (investment_total("fund", "300.00", "40.00"),)
    assert month_totals(ledger) == {
        "2026-01": (cell("Investments", "Fund", spent=("40.00", "40.00", 1)),)
    }


# ---------------------------------------------------------------- account totals: cash


def test_cash_on_cash_from_counts_and_the_day_before_does_not():
    ledger = (
        cash_spending("before", "-7.00", date(2026, 1, 9)),
        cash_spending("first", "-5.00", date(2026, 1, 10)),
        entry("card", "-3.00", date(2026, 1, 12)),
    )
    assert account_totals(ledger, cash_inputs()) == (cash_total((date(2026, 1, 10), "-5.00")),)


def test_a_cash_movement_dated_after_today_is_stored():
    ledger = (cash_spending("tomorrow", "-5.00", date(2026, 2, 1)),)
    assert account_totals(ledger, cash_inputs()) == (cash_total((date(2026, 2, 1), "-5.00")),)


def test_cash_days_add_up_one_day_and_come_in_date_order():
    ledger = (
        cash_spending("late", "-5.00", date(2026, 1, 20)),
        cash_spending("early", "-2.00", date(2026, 1, 11)),
        cash_spending("open", "-1.00", date(2026, 1, 20), category=None, status="unresolved"),
    )
    assert account_totals(ledger, cash_inputs()) == (
        cash_total((date(2026, 1, 11), "-2.00"), (date(2026, 1, 20), "-6.00")),
    )


def test_a_cash_day_whose_movements_cancel_out_stays():
    day = date(2026, 1, 11)
    ledger = (cash_spending("out", "-5.00", day), cash_spending("back", "5.00", day, direction="reimbursement"))
    assert account_totals(ledger, cash_inputs()) == (cash_total((day, "0")),)


def test_a_cash_account_with_no_start_date_has_no_days():
    ledger = (cash_spending("spent", "-5.00", date(2026, 1, 11)),)
    accounts = (account(), dataclasses.replace(cash(), cash_from=None))
    assert account_totals(ledger, inputs(accounts=accounts)) == (cash_total(),)


def _correction(edit_id: str, difference: str, day: date):
    at = datetime(day.year, day.month, day.day, 14, 30)
    return CashEdit(edit_id, day, at, "correction", D(difference), D("700.00"), None, None, at)


def test_a_cash_correction_is_a_movement_from_cash_from_on():
    edits = (
        _correction("old", "-99.00", date(2026, 1, 9)),
        _correction("first", "25.00", date(2026, 1, 10)),
        _correction("later", "-4.00", date(2026, 1, 15)),
    )
    assert account_totals((), cash_inputs(*edits)) == (
        cash_total((date(2026, 1, 10), "25.00"), (date(2026, 1, 15), "-4.00")),
    )


def test_a_withdrawal_adds_cash_and_a_deposit_takes_it_away():
    ledger = (
        entry("atm", "-200.00", date(2026, 1, 11), status="excluded", reason="cash-withdrawal", amount_uah=None),
        entry("paid_in", "300.00", date(2026, 1, 12), status="excluded", reason="cash-deposit",
              direction="income", amount_uah=None),
    )
    assert account_totals(ledger, cash_inputs()) == (
        cash_total((date(2026, 1, 11), "200.00"), (date(2026, 1, 12), "-300.00")),
    )


def test_with_no_cash_account_there_is_no_cash_total():
    ledger = (entry("atm", "-200.00", status="excluded", reason="cash-withdrawal", amount_uah=None),)
    accounts = (account(), debt_account())
    assert account_totals(ledger, inputs(accounts=accounts)) == (debt_total("alice", "0"),)
