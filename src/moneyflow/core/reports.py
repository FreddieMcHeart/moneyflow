"""Read-side reports over a built ledger: category totals and the per-cycle month summary (A38, A40)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import chain

from moneyflow.core.cash import WITHDRAWAL
from moneyflow.core.cycles import Cycle
from moneyflow.core.model import Account, BuildRefused, Inputs, Ledger, LedgerEntry

DEPOSIT = "cash-deposit"
_COUNTED = ("kept", "unresolved")


@dataclass(frozen=True)
class CycleDays:
    """The dates of one cycle and the day counts that depend on today: what a page needs to know about it."""

    budget_month: str
    cycle_start: date
    cycle_end: date | None
    cycle_open: bool
    days_total: int | None
    days_left: int | None


@dataclass(frozen=True)
class MonthSummary(CycleDays):
    income: Mapping[str, Decimal]  # per currency, original-currency amount, never folded into one number
    total_actual: Mapping[str, Decimal]  # per currency, every non-income counted row, uncategorised included
    cash_in_hand: Decimal | None


def _in_scope(e: LedgerEntry, budget_month: str | None, start: date | None, end: date | None) -> bool:
    if e.status != "kept":
        return False
    if budget_month is not None:
        return e.budget_month == budget_month
    return start is not None and end is not None and start <= e.date <= end


def _check_scope(budget_month: str | None, start: date | None, end: date | None) -> None:
    if budget_month is not None and (start is not None or end is not None):
        raise BuildRefused("category totals take a budget month or a date range, not both", None)
    if budget_month is None and (start is None or end is None):
        raise BuildRefused("category totals need a budget month or both dates", None)


def category_totals(
    ledger: Ledger, *, budget_month: str | None = None, start: date | None = None, end: date | None = None
) -> dict[tuple[str, str | None, str], Decimal]:
    """Sum signed kept amounts per (category, subcategory, currency), by budget month or by date range (inclusive)."""
    _check_scope(budget_month, start, end)
    totals: dict[tuple[str, str | None, str], Decimal] = {}
    for e in ledger:
        if not _in_scope(e, budget_month, start, end):
            continue
        if e.category is None:
            raise BuildRefused("kept entry without a category", e.transaction_id)
        key = (e.category, e.subcategory, e.currency)
        totals[key] = totals.get(key, Decimal(0)) + e.amount
    return totals


def _length(cycle: Cycle) -> int | None:
    """Inclusive day count of a closed cycle; None while open. A length of zero or less is a data error."""
    if cycle.end is None:
        return None
    length = (cycle.end - cycle.start).days + 1
    if length <= 0:
        raise BuildRefused(f"cycle {cycle.budget_month} runs {cycle.start}..{cycle.end}, a length of {length} days", None)
    return length


def _elapsed(cycle: Cycle, today: date) -> int:
    return max(1, (today - cycle.start).days + 1)


def _open_index(cycles: tuple[Cycle, ...], today: date) -> int:
    """The open cycle is the one today falls into: the last one started, the first when none has."""
    return max((i for i, c in enumerate(cycles) if c.start <= today), default=0)


def _days(cycles: tuple[Cycle, ...], i: int, opened: int, today: date) -> tuple[int | None, int | None]:
    """(days_total, days_left): before the open cycle, its length and 0; after it, nothing; open cycle, its length
    (the previous one while it has no end) minus elapsed days."""
    if i > opened:
        return None, None
    total = _length(cycles[i])
    if i < opened:
        return total, 0
    if total is None and i:
        total = _length(cycles[i - 1])
    return total, None if total is None else max(0, total - _elapsed(cycles[i], today))


def cycle_days(cycles: tuple[Cycle, ...], today: date) -> tuple[CycleDays, ...]:
    """One entry per cycle, in cycle order, computed from the cycle dates and today alone."""
    opened = _open_index(cycles, today)
    out = []
    for i, c in enumerate(cycles):
        total, left = _days(cycles, i, opened, today)
        out.append(CycleDays(
            budget_month=c.budget_month, cycle_start=c.start, cycle_end=c.end, cycle_open=i == opened,
            days_total=total, days_left=left,
        ))
    return tuple(out)


def _sums(ledger: Ledger) -> tuple[dict[str, dict[str, Decimal]], dict[str, dict[str, Decimal]]]:
    """(income, total_actual): budget month -> currency -> amount, over every kept or unresolved row in a cycle."""
    income: dict[str, dict[str, Decimal]] = {}
    actual: dict[str, dict[str, Decimal]] = {}
    for e in ledger:
        if e.status not in _COUNTED or e.budget_month is None:
            continue
        bucket = income if e.direction == "income" else actual
        per_currency = bucket.setdefault(e.budget_month, {})
        per_currency[e.currency] = per_currency.get(e.currency, Decimal(0)) + e.amount
    return income, actual


def cash_account(inputs: Inputs) -> Account | None:
    return only_cash(inputs.accounts)


def only_cash(accounts: Iterable[Account]) -> Account | None:
    found = [a for a in accounts if a.kind == "cash"]
    if len(found) > 1:
        raise BuildRefused("more than one cash account", None, refusal="no_cash_account")
    return found[0] if found else None


def _movement(e: LedgerEntry) -> Decimal:
    """What an excluded cash row does to cash in hand: the rule decides the sign, never the row's direction."""
    if e.status == "excluded" and e.reason == WITHDRAWAL:
        return abs(e.amount)
    if e.status == "excluded" and e.reason == DEPOSIT:
        return -abs(e.amount)
    return Decimal(0)


def cash_change(e: LedgerEntry, account: Account) -> Decimal:
    """One entry's effect on cash in hand: an excluded withdrawal or deposit, or signed spending on the cash account."""
    counted = e.status in ("kept", "unresolved") and e.budget_month is not None
    spend = e.amount if counted and e.account_id == account.id else Decimal(0)
    return _movement(e) + spend


def cash_at(account: Account | None, cycle: Cycle | None, today: date, moves: Iterable[tuple[date, Decimal]]) -> Decimal | None:
    """Cash at the cycle's end, or today when that is earlier, there is no end or no cycle: opening + the moves from
    the cutover.

    None when there is no cash account, or when the cycle ended before the cutover; never 0 for those.
    """
    if account is None or account.cash_from is None:
        return None
    if account.cash_opening is None:
        raise BuildRefused(f"cash account {account.id} has no opening balance", None, refusal="no_cash_account")
    end = today if cycle is None else min(cycle.end or today, today)
    if end < account.cash_from:
        return None
    return account.cash_opening + sum((amount for day, amount in moves if account.cash_from <= day <= end), Decimal(0))


def open_cycle(cycles: tuple[Cycle, ...], today: date) -> Cycle:
    if not cycles:
        raise BuildRefused("no open cycle", None)
    return cycles[_open_index(cycles, today)]


def cash_in_hand(cycle: Cycle, ledger: Ledger, inputs: Inputs) -> Decimal | None:
    """`cash_at` over what a built ledger moved (withdrawals, deposits, signed cash spending) and the corrections."""
    account = cash_account(inputs)
    moves = chain(
        ((e.date, cash_change(e, account)) for e in ledger),
        ((c.date, c.difference) for c in inputs.cash_edits if c.kind == "correction"),
    )
    return cash_at(account, cycle, inputs.today, moves)


def month_summaries(ledger: Ledger, cycles: tuple[Cycle, ...], inputs: Inputs) -> tuple[MonthSummary, ...]:
    """One summary per cycle, in cycle order. Balance, Safe per day and Total money UAH are not built (N3)."""
    income, actual = _sums(ledger)
    return tuple(
        MonthSummary(
            **vars(days), income=income.get(c.budget_month, {}), total_actual=actual.get(c.budget_month, {}),
            cash_in_hand=cash_in_hand(c, ledger, inputs),
        )
        for c, days in zip(cycles, cycle_days(cycles, inputs.today))
    )
