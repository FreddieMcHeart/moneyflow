"""When a planned payment is due (MF-42) and when an income is paid (MF-51)."""

from calendar import monthrange
from datetime import date


def _in_month(year: int, month: int, day: int) -> date:
    """That day of the month, or the month's last day when the month is shorter."""
    return date(year, month, min(day, monthrange(year, month)[1]))


def payout_date(budget_month: str, day: int, prev_month: bool) -> date:
    """That day of the budget month, or of the calendar month before; the month's last day when it is shorter."""
    year, month = map(int, budget_month.split("-"))
    if prev_month:
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return _in_month(year, month, day)


def due_date(cycle_start: date, day: int) -> date:
    """The first such day of the month on or after the cycle start."""
    due = _in_month(cycle_start.year, cycle_start.month, day)
    if due >= cycle_start:
        return due
    years, month = divmod(cycle_start.month, 12)
    return _in_month(cycle_start.year + years, month + 1, day)
