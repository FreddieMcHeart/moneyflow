"""The due date of a planned payment (MF-42, spec 6): the first such day on or after the cycle start."""

from datetime import date

import pytest

from moneyflow.core.due import due_date

_DAYS = (1, 5, 15, 29, 30, 31)
_TABLE = {
    date(2026, 8, 31): (date(2026, 9, 1), date(2026, 9, 5), date(2026, 9, 15), date(2026, 9, 29), date(2026, 9, 30), date(2026, 8, 31)),
    date(2026, 9, 30): (date(2026, 10, 1), date(2026, 10, 5), date(2026, 10, 15), date(2026, 10, 29), date(2026, 9, 30), date(2026, 9, 30)),
    date(2026, 11, 30): (date(2026, 12, 1), date(2026, 12, 5), date(2026, 12, 15), date(2026, 12, 29), date(2026, 11, 30), date(2026, 11, 30)),
}


@pytest.mark.parametrize(
    ("start", "day", "expected"),
    [(start, day, expected) for start, row in _TABLE.items() for day, expected in zip(_DAYS, row, strict=True)],
)
def test_due_date_is_the_first_such_day_on_or_after_the_cycle_start(start, day, expected):
    assert due_date(start, day) == expected


def test_day_30_from_a_31_january_start_is_the_last_day_of_february():
    assert due_date(date(2026, 1, 31), 30) == date(2026, 2, 28)


def test_29_february_exists_in_a_leap_year():
    assert due_date(date(2028, 2, 1), 29) == date(2028, 2, 29)


def test_a_cycle_that_starts_in_december_can_be_due_in_january_of_the_next_year():
    assert due_date(date(2026, 12, 31), 5) == date(2027, 1, 5)
