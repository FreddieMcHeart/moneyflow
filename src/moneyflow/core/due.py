"""When a planned payment is due (MF-42)."""

from calendar import monthrange
from datetime import date


def _in_month(year: int, month: int, day: int) -> date:
    """That day of the month, or the month's last day when the month is shorter."""
    return date(year, month, min(day, monthrange(year, month)[1]))


def due_date(cycle_start: date, day: int) -> date:
    """The first such day of the month on or after the cycle start."""
    due = _in_month(cycle_start.year, cycle_start.month, day)
    if due >= cycle_start:
        return due
    years, month = divmod(cycle_start.month, 12)
    return _in_month(cycle_start.year + years, month + 1, day)
