"""Budget cycles (A23, A24): income attributed to a month by hand decides where each cycle starts.

A cycle starts on the earliest anchor of its attributed month and ends the day before the next cycle starts;
the last cycle has no end. A row, or one split part, goes by its counted day: the `counted_on` ruling's date,
else its own. Months start in month order. Derived from the entries on every call, never stored.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from moneyflow.core.model import BuildRefused, Inputs, LedgerEntry, Ruling

_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_PART = re.compile(r"[1-9]\d*")


@dataclass(frozen=True)
class Cycle:
    budget_month: str
    start: date
    end: date | None  # None: the last cycle


def _income_account_ids(inputs: Inputs) -> frozenset[str]:
    return frozenset(a.id for a in inputs.accounts if a.role == "income")


def parse_day(value: object) -> date | None:
    """A strict YYYY-MM-DD day, or None; `date.fromisoformat` alone also takes 20260201."""
    if not isinstance(value, str) or not _DAY.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def is_part(value: str | None) -> bool:
    """None is the whole row; a split part is a number of 1 or more."""
    return value is None or _PART.fullmatch(value) is not None


def _counted_on(ruling: Ruling) -> tuple[tuple[str, int], date]:
    day = parse_day(ruling.payload.get("date"))
    if day is None:
        raise BuildRefused("counted_on ruling needs a date of the form YYYY-MM-DD", ruling.transaction_id)
    part = ruling.payload.get("part")
    if not is_part(part):
        raise BuildRefused("counted_on ruling needs a part number of 1 or more", ruling.transaction_id)
    return (ruling.transaction_id, 0 if part is None else int(part)), day


def counted_days(inputs: Inputs) -> dict[tuple[str, int], date]:
    """(transaction id, part) -> the ruled day; part 0 is the unsplit row."""
    return dict(_counted_on(r) for r in inputs.rulings if r.kind == "counted_on")


def counted_day(entry: LedgerEntry, days: dict[tuple[str, int], date]) -> date:
    return days.get((entry.transaction_id, entry.part), entry.date)


def _anchor_dates(entries: list[LedgerEntry], inputs: Inputs) -> dict[str, date]:
    """Earliest date per candidate transaction: income on an income-role account that is still counted."""
    accounts = _income_account_ids(inputs)
    days = counted_days(inputs)
    dates: dict[str, date] = {}
    for e in entries:
        if e.direction != "income" or e.account_id not in accounts or e.status not in ("kept", "unresolved"):
            continue
        dates[e.transaction_id] = min(counted_day(e, days), dates.get(e.transaction_id, date.max))
    return dates


def _month_of(ruling: Ruling) -> str:
    month = ruling.payload.get("budget_month")
    if not isinstance(month, str) or not _MONTH.fullmatch(month):
        raise BuildRefused("attribute ruling needs a budget_month of the form YYYY-MM", ruling.transaction_id)
    return month


def _attribution(inputs: Inputs) -> dict[str, str]:
    return {r.transaction_id: _month_of(r) for r in inputs.rulings if r.kind == "attribute"}


def salaries_without_month(entries: list[LedgerEntry], inputs: Inputs) -> tuple[str, ...]:
    """The ids, sorted, of the counted income rows on an income account that no attribute ruling gives a month."""
    return tuple(sorted(_anchor_dates(entries, inputs).keys() - _attribution(inputs).keys()))


def _anchors(entries: list[LedgerEntry], inputs: Inputs) -> dict[str, date]:
    """Budget month -> start date, refusing an attribution on a non-candidate; a candidate without one starts nothing."""
    candidates = _anchor_dates(entries, inputs)
    attribution = _attribution(inputs)
    for transaction_id in sorted(attribution):
        if transaction_id not in candidates:
            raise BuildRefused(f"attribute ruling {transaction_id} is not on an income-account income row", transaction_id)
    starts: dict[str, date] = {}
    for transaction_id, month in attribution.items():
        day = candidates[transaction_id]
        starts[month] = min(day, starts.get(month, day))
    return starts


def build_cycles(entries: list[LedgerEntry], inputs: Inputs) -> tuple[Cycle, ...]:
    ordered = sorted(_anchors(entries, inputs).items())
    for (before, first), (month, start) in zip(ordered, ordered[1:]):
        if start <= first:
            raise BuildRefused(f"{month} would start on {start}, but {before} starts on {first}", None)
    ends = [start - timedelta(days=1) for _, start in ordered[1:]] + [None]
    return tuple(Cycle(month, start, end) for (month, start), end in zip(ordered, ends))


def cycle_of(cycles: tuple[Cycle, ...], day: date) -> Cycle | None:
    for cycle in cycles:
        if day >= cycle.start and (cycle.end is None or day <= cycle.end):
            return cycle
    return None


def describe(cycle: Cycle) -> str:
    """`start..end`, or `start..open` for the open cycle."""
    return f"{cycle.start}..{cycle.end if cycle.end is not None else 'open'}"


def outside_text(entry: LedgerEntry, cycles: tuple[Cycle, ...]) -> str:
    return f"{entry.date}, first cycle starts {cycles[0].start}"
