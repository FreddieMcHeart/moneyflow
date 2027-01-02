"""Budget cycles (A23, A24): income attributed to a month by hand decides where each cycle starts.

A cycle starts on the earliest anchor of its attributed month and ends the day before the next cycle starts;
a split salary anchors on the earliest day of its parts inside that calendar month, else the latest before it, else the earliest after;
the last cycle has no end. With calendar months a cycle is a calendar month, from the first month of the settings
to the month of today, each to its last day, and no attribute ruling is read. A row, or one split part, goes by its counted day: the `counted_on` ruling's date,
else its own. Months start in month order. Derived from the entries on every call, never stored.
"""

import re
from collections.abc import Collection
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


def is_salary(entry: LedgerEntry, income_accounts: Collection[str]) -> bool:
    """A counted income row on an income account, one waiting for its month included."""
    counted = entry.status in ("kept", "unresolved", "waiting")
    return counted and entry.direction == "income" and entry.account_id in income_accounts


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


def _anchor_days(entries: list[LedgerEntry], inputs: Inputs) -> dict[str, list[date]]:
    """The counted days of the parts per candidate transaction: income on an income-role account that is still counted."""
    accounts = _income_account_ids(inputs)
    days = counted_days(inputs)
    found: dict[str, list[date]] = {}
    for e in entries:
        if e.direction != "income" or e.account_id not in accounts or e.status not in ("kept", "unresolved"):
            continue
        found.setdefault(e.transaction_id, []).append(counted_day(e, days))
    return found


def _anchor(days: list[date], month: str) -> date:
    """The day a salary given to `month` starts it: the earliest day of its parts inside that calendar month,
    with none the latest before it, with none of those either the earliest after it.
    """
    nearest = max((m for m in map(_calendar_month, days) if m <= month), default=min(map(_calendar_month, days)))
    there = [day for day in days if _calendar_month(day) == nearest]
    return max(there) if nearest < month else min(there)


def _calendar_month(day: date) -> str:
    return f"{day:%Y-%m}"


def _month_of(ruling: Ruling) -> str:
    month = ruling.payload.get("budget_month")
    if not isinstance(month, str) or not _MONTH.fullmatch(month):
        raise BuildRefused("attribute ruling needs a budget_month of the form YYYY-MM", ruling.transaction_id)
    return month


def _attribution(inputs: Inputs) -> dict[str, str]:
    return {r.transaction_id: _month_of(r) for r in inputs.rulings if r.kind == "attribute"}


def salaries_without_month(entries: list[LedgerEntry], inputs: Inputs) -> tuple[str, ...]:
    """The ids, sorted, of the counted income rows on an income account that no attribute ruling gives a month.

    With calendar months there are none: a row has the month of its day.
    """
    if inputs.settings.months == "calendar":
        return ()
    return tuple(sorted(_anchor_days(entries, inputs).keys() - _attribution(inputs).keys()))


def _anchors(entries: list[LedgerEntry], inputs: Inputs) -> dict[str, date]:
    """Budget month -> start date, the earliest of its salaries. Refuses an attribution on a non-candidate;
    a candidate without one starts nothing.
    """
    candidates = _anchor_days(entries, inputs)
    attribution = _attribution(inputs)
    for transaction_id in sorted(attribution):
        if transaction_id not in candidates:
            raise BuildRefused(f"attribute ruling {transaction_id} is not on an income-account income row", transaction_id)
    starts: dict[str, date] = {}
    for transaction_id, month in attribution.items():
        day = _anchor(candidates[transaction_id], month)
        starts[month] = min(day, starts.get(month, day))
    return starts


def calendar_cycles(first_month: str, today: date) -> tuple[Cycle, ...]:
    """One cycle per calendar month from `first_month` to the month of `today`, each to its last day."""
    found, month = [], first_month
    while month <= f"{today:%Y-%m}":
        following = _shift(month, 1)
        end = date.fromisoformat(f"{following}-01") - timedelta(days=1)
        found.append(Cycle(month, date.fromisoformat(f"{month}-01"), end))
        month = following
    return tuple(found)


def build_cycles(entries: list[LedgerEntry], inputs: Inputs) -> tuple[Cycle, ...]:
    if inputs.settings.months == "calendar":
        return calendar_cycles(inputs.settings.first_month, inputs.today)
    ordered = sorted(_anchors(entries, inputs).items())
    for (before, first), (month, start) in zip(ordered, ordered[1:]):
        if start <= first:
            raise BuildRefused(
                f"{month} would start on {start}, but {before} starts on {first}", None, refusal="month_order",
                params={"month": month, "start": start.isoformat(), "before": before, "first": first.isoformat()},
            )
    ends = [start - timedelta(days=1) for _, start in ordered[1:]] + [None]
    return tuple(Cycle(month, start, end) for (month, start), end in zip(ordered, ends))


def cycle_of(cycles: tuple[Cycle, ...], day: date) -> Cycle | None:
    for cycle in cycles:
        if day >= cycle.start and (cycle.end is None or day <= cycle.end):
            return cycle
    return None


def start_without(entries: list[LedgerEntry], inputs: Inputs, month: str, transaction_id: str) -> date | None:
    """The start `month` has from the salaries other than this one, None when there is no other."""
    attribution = _attribution(inputs)
    others = [days for t, days in _anchor_days(entries, inputs).items() if t != transaction_id and attribution.get(t) == month]
    return min((_anchor(days, month) for days in others), default=None)


def _shift(month: str, by: int) -> str:
    year, index = divmod(int(month[:4]) * 12 + int(month[5:]) - 1 + by, 12)
    return f"{year:04d}-{index + 1:02d}"


def month_choices(cycles: tuple[Cycle, ...], day: date) -> tuple[str, ...]:
    """From the month before the first to the one after the last; with none, the month of `day` and the next."""
    own = f"{day:%Y-%m}"
    last = _shift(cycles[-1].budget_month if cycles else own, 1)
    months = [_shift(cycles[0].budget_month, -1) if cycles else own]
    while months[-1] < last:
        months.append(_shift(months[-1], 1))
    return tuple(months)


def suggested_month(cycles: tuple[Cycle, ...], day: date) -> str:
    """The month after the last one; with none, the month after `day`."""
    return _shift(cycles[-1].budget_month if cycles else f"{day:%Y-%m}", 1)


def suggested_start(day: date, month: str, started: date | None) -> date:
    """For a salary of `day` given to `month`. A month already `started` keeps its start where one of the two
    choices allows; a new one starts on `day` when that is at most 3 days before the 1st, else on the 1st.
    """
    first = date(int(month[:4]), int(month[5:]), 1)
    if started is None:
        return day if (first - day).days <= 3 else first
    return first if day < started <= first else day


def describe(cycle: Cycle) -> str:
    """`start..end`, or `start..open` for the open cycle."""
    return f"{cycle.start}..{cycle.end if cycle.end is not None else 'open'}"


def outside_text(entry: LedgerEntry, cycles: tuple[Cycle, ...]) -> str:
    last = cycles[-1].end  # only a calendar month's last cycle has an end
    ends = "" if last is None else f", last cycle ends {last}"
    return f"{entry.date}, first cycle starts {cycles[0].start}{ends}"
