"""What the pages add up, added up once from a built ledger: month cells and account movements.

Pure: no I/O and no clock, so nothing here depends on the day it runs.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from moneyflow.core.cash_edits import corrections
from moneyflow.core.kinds import debt, investment
from moneyflow.core.model import Account, BuildRefused, Inputs, Ledger, LedgerEntry
from moneyflow.core.reports import cash_account, cash_change
from moneyflow.core.transfers import expand

ZERO = Decimal(0)


@dataclass(frozen=True)
class TotalCell:
    """One (category, subcategory, currency) of a month."""

    category: str | None
    subcategory: str | None
    currency: str
    spent: Decimal  # signed as in the ledger
    spent_uah: Decimal
    spent_count: int
    income: Decimal
    income_uah: Decimal
    income_count: int
    last_kept: date | None


@dataclass(frozen=True)
class AccountTotal:
    """The movements of one account, without its opening balance; only the fields of its kind are set."""

    account_id: str
    kind: Literal["debt", "investment", "cash"]
    moved: Decimal | None  # debt
    contributed: Decimal | None  # investment
    withdrawn: Decimal | None  # investment
    days: tuple[tuple[date, Decimal], ...] | None  # cash, in date order


def counts_as_spent(e: LedgerEntry) -> bool:
    return e.status == "kept" and e.direction != "income" and e.category is not None


def counts_as_income(e: LedgerEntry) -> bool:
    return e.status in ("kept", "unresolved") and e.direction == "income"


def cell_order(category: str | None, subcategory: str | None, currency: str) -> tuple:
    """The sort key of a cell, None first."""
    return category is not None, category or "", subcategory is not None, subcategory or "", currency


def _uah(e: LedgerEntry) -> Decimal:
    if e.amount_uah is None:
        raise BuildRefused("not converted to UAH", e.transaction_id)
    return e.amount_uah


def _sum(rows: list[LedgerEntry]) -> tuple[Decimal, Decimal, int]:
    """(original currency, base currency, row count)."""
    return sum((e.amount for e in rows), ZERO), sum((_uah(e) for e in rows), ZERO), len(rows)


def _cell(category: str | None, subcategory: str | None, currency: str, rows: list[LedgerEntry]) -> TotalCell:
    spent, spent_uah, spent_count = _sum([e for e in rows if counts_as_spent(e)])
    income, income_uah, income_count = _sum([e for e in rows if counts_as_income(e)])
    return TotalCell(
        category=category, subcategory=subcategory, currency=currency,
        spent=spent, spent_uah=spent_uah, spent_count=spent_count,
        income=income, income_uah=income_uah, income_count=income_count,
        last_kept=max((e.date for e in rows if e.status == "kept"), default=None),
    )


def month_totals(ledger: Ledger) -> dict[str | None, tuple[TotalCell, ...]]:
    """The cells of every budget month over the kept and unresolved rows."""
    months: dict[str | None, dict[tuple[str | None, str | None, str], list[LedgerEntry]]] = {}
    for e in ledger:
        if e.status in ("kept", "unresolved"):
            cells = months.setdefault(e.budget_month, {})
            cells.setdefault((e.category, e.subcategory, e.currency), []).append(e)
    return {
        month: tuple(_cell(*key, cells[key]) for key in sorted(cells, key=lambda k: cell_order(*k)))
        for month, cells in months.items()
    }


def _debt_totals(inputs: Inputs) -> Iterable[AccountTotal]:
    balances = debt.balances(expand(inputs))
    for account_id, account in debt.debt_accounts(inputs).items():
        moved = balances[account_id] - (account.opening_balance or ZERO)
        yield AccountTotal(account_id, "debt", moved=moved, contributed=None, withdrawn=None, days=None)


def _investment_total(account: Account, ledger: Ledger) -> AccountTotal:
    p = investment.position(account, ledger)
    return AccountTotal(account.id, "investment", moved=None, contributed=p.contributed, withdrawn=p.withdrawn, days=None)


def _cash_days(account: Account, ledger: Ledger, inputs: Inputs) -> tuple[tuple[date, Decimal], ...]:
    """Every day from the cash account's start that had a movement, a day that cancels out included."""
    start = account.cash_from
    if start is None:
        return ()
    days: dict[date, Decimal] = {}
    for e in ledger:
        change = cash_change(e, account)
        if change and e.date >= start:
            days[e.date] = days.get(e.date, ZERO) + change
    for day in {edit.date for edit in inputs.cash_edits if edit.kind == "correction" and edit.date >= start}:
        days[day] = days.get(day, ZERO) + corrections(inputs.cash_edits, day, day)
    return tuple(sorted(days.items()))


def account_totals(ledger: Ledger, inputs: Inputs) -> tuple[AccountTotal, ...]:
    """One total for every cash, debt and investment account, by account id."""
    totals = list(_debt_totals(inputs))
    totals += [_investment_total(a, ledger) for a in inputs.accounts if a.kind == "investment"]
    cash = cash_account(inputs)
    if cash is not None:
        days = _cash_days(cash, ledger, inputs)
        totals.append(AccountTotal(cash.id, "cash", moved=None, contributed=None, withdrawn=None, days=days))
    return tuple(sorted(totals, key=lambda total: total.account_id))
