"""The days that need a USD rate before the arithmetic stage. Synthetic data only."""

from datetime import date

import pytest

from moneyflow.core.build import build
from moneyflow.core.model import BuildRefused
from moneyflow.core.rate_dates import needed_dates
from tests.core._builders import (
    account,
    attribute_ruling,
    exclude_ruling,
    fx_rate,
    inputs,
    ruling,
    split_ruling,
    tx,
)

ACCOUNTS = (account("acc1"), account("usd", currency="USD"), account("inc", role="income"))


def _usd(id: str, day: int, **kw):
    return tx(id, account_id="usd", currency="USD", day=day, **kw)


def _day(n: int) -> date:
    return date(2026, 1, n)


def _inputs(transactions, rulings=(), fx_rates=()):
    return inputs(transactions=tuple(transactions), rulings=tuple(rulings), accounts=ACCOUNTS, fx_rates=tuple(fx_rates))


def _needed(transactions, rulings=(), fx_rates=()):
    return needed_dates(_inputs(transactions, rulings, fx_rates))


def test_a_usd_expense_with_no_rate_needs_its_day():
    assert _needed([_usd("a", 5)], [ruling("r", "a", "food")]) == (_day(5),)


def test_a_sell_rate_is_enough_for_an_expense():
    got = _needed([_usd("a", 5), _usd("b", 9)], fx_rates=[fx_rate(5, "40", "sell")])
    assert got == (_day(9),)


def test_an_official_rate_is_enough_for_an_expense():
    got = _needed([_usd("a", 5), _usd("b", 9)], fx_rates=[fx_rate(5, "40")])
    assert got == (_day(9),)


@pytest.mark.parametrize("kind", ["effective", "midpoint"])
def test_a_rate_the_arithmetic_never_uses_is_not_enough(kind):
    assert _needed([_usd("a", 5)], fx_rates=[fx_rate(5, "40", kind)]) == (_day(5),)


def test_usd_income_with_only_a_sell_rate_needs_the_day():
    got = _needed([_usd("a", 5, direction="income")], fx_rates=[fx_rate(5, "40", "sell")])
    assert got == (_day(5),)


def test_usd_income_with_an_official_rate_needs_nothing():
    got = _needed([_usd("a", 5, direction="income"), _usd("b", 9)], fx_rates=[fx_rate(5, "40")])
    assert got == (_day(9),)


def test_an_excluded_usd_row_needs_no_rate():
    got = _needed([_usd("a", 5), _usd("b", 9)], [exclude_ruling("x", "a", "duplicate")])
    assert got == (_day(9),)


def test_an_unresolved_usd_row_needs_its_day():
    inp = _inputs([_usd("a", 5)], fx_rates=[fx_rate(5, "40")])
    assert [e.status for e in build(inp)] == ["unresolved"]
    assert _needed([_usd("a", 5)]) == (_day(5),)


def test_a_usd_row_before_the_first_cycle_needs_its_day():
    salary = tx("pay", account_id="inc", direction="income", day=10)
    got = _needed([salary, _usd("a", 5)], [attribute_ruling("pay", "2026-01")])
    assert got == (_day(5),)


def test_each_split_part_needs_the_rate_of_its_own_day():
    parts = [
        split_ruling("a", 1, "4.00", "food", date="2026-01-07"),
        split_ruling("a", 2, "6.00", "misc", date="2026-01-09"),
    ]
    assert _needed([_usd("a", 3)], parts) == (_day(7), _day(9))


def test_uah_rows_need_no_rate():
    assert _needed([tx("a", day=5), _usd("b", 9)]) == (_day(9),)


def test_two_rows_of_one_day_give_it_once():
    assert _needed([_usd("a", 5), _usd("b", 5)]) == (_day(5),)


def test_the_days_are_sorted():
    assert _needed([_usd("a", 20), _usd("b", 3), _usd("c", 11)]) == (_day(3), _day(11), _day(20))


def test_a_rate_of_a_neighbouring_day_does_not_help():
    got = _needed([_usd("a", 5)], fx_rates=[fx_rate(4, "40", "sell"), fx_rate(6, "40")])
    assert got == (_day(5),)


def test_official_rates_for_the_named_days_are_what_the_build_needs():
    rows = [_usd("a", 5), _usd("b", 9, direction="income"), _usd("c", 12)]
    days = _needed(rows)
    assert days == (_day(5), _day(9), _day(12))
    rates = [fx_rate(d.day, "40") for d in days]
    assert build(_inputs(rows, fx_rates=rates))
    for left_out in range(len(rates)):
        with pytest.raises(BuildRefused):
            build(_inputs(rows, fx_rates=rates[:left_out] + rates[left_out + 1:]))
