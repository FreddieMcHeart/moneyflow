"""MF-40/T1: an investment account's position is read from the ledger. Mock names only."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.build import build
from moneyflow.core.kinds.investment import Position, position
from moneyflow.core.model import BuildRefused, LedgerEntry
from tests.core._builders import account, inputs, investment_account, ruling, tx

FUND = investment_account("fund", "Fund", "0")


def _entry(tid: str, amount: str, **fields) -> LedgerEntry:
    money = Decimal(amount)
    base = LedgerEntry(
        tid, 0, date(2026, 1, 1), "acc1", "Investments", "Fund", money, "UAH", "kept", None, "rule:r1",
        "expense" if money < 0 else "reimbursement", None, "2026-01", money, None, None,
    )
    return replace(base, **fields)


def _position(opening: str, contributed: str, withdrawn: str, balance: str, over: str = "0") -> Position:
    return Position(Decimal(opening), Decimal(contributed), Decimal(withdrawn), Decimal(balance), Decimal(over))


def test_t1_opening_plus_put_in_minus_taken_out():
    ledger = (_entry("t1", "-20000.00"), _entry("t2", "-5000.00"), _entry("t3", "12000.00"))
    got = position(investment_account("fund", "Fund", "5000.00"), ledger)
    assert got == _position("5000.00", "25000.00", "12000.00", "18000.00")


def test_t1_a_row_outside_every_cycle_counts():
    got = position(FUND, (_entry("t1", "-100.00", status="outside_cycle", budget_month=None),))
    assert got == _position("0", "100.00", "0", "100.00")


@pytest.mark.parametrize("status", ["excluded", "unresolved"])
def test_t1_an_excluded_or_unresolved_row_does_not_count(status):
    ledger = (_entry("t1", "-100.00"), _entry("t2", "-7.00", status=status))
    assert position(FUND, ledger) == _position("0", "100.00", "0", "100.00")


@pytest.mark.parametrize("category, subcategory", [("Investments", "Bonds"), ("Investments", None), ("Food", "Fund")])
def test_t1_a_row_booked_elsewhere_does_not_count(category, subcategory):
    ledger = (_entry("t1", "-100.00"), _entry("t2", "-7.00", category=category, subcategory=subcategory))
    assert position(FUND, ledger) == _position("0", "100.00", "0", "100.00")


def test_t1_a_plus_row_booked_as_income_is_taken_out():
    ledger = (_entry("t1", "-100.00"), _entry("t2", "30.00", direction="income"))
    assert position(FUND, ledger) == _position("0", "100.00", "30.00", "70.00")


def test_t1_taking_out_more_than_was_put_in_gives_balance_zero_and_the_excess():
    ledger = (_entry("t1", "-1000.00"), _entry("t2", "2250.00"))
    assert position(FUND, ledger) == _position("0", "1000.00", "2250.00", "0", "1250.00")


def test_t1_a_net_of_zero_has_no_balance_and_no_excess():
    ledger = (_entry("t1", "-100.00"), _entry("t2", "100.00"))
    assert position(FUND, ledger) == _position("0", "100.00", "100.00", "0", "0")


def test_t1_a_counted_row_without_a_uah_amount_is_refused_by_name():
    with pytest.raises(BuildRefused) as refusal:
        position(FUND, (_entry("t9", "-100.00", currency="USD", amount_uah=None),))
    assert refusal.value.transaction_id == "t9"


def test_t1_build_gives_the_same_ledger_with_the_investment_account():
    def built(*extra):
        return build(inputs(
            transactions=(tx("t1", amount="100.00"),), rulings=(ruling("g1", "t1", "Investments", "Fund"),),
            accounts=(account(), *extra), categories=frozenset({"Investments"}),
        ))

    without = built()
    assert [(e.category, e.subcategory) for e in without] == [("Investments", "Fund")]
    assert built(investment_account("fund", "Fund", "5.00")) == without
