"""MF-40/T1: an investment account's position is read from the ledger. Mock names only."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.build import build
from moneyflow.core.kinds.investment import Position, position, position_of, same_movement
from moneyflow.core.model import BuildRefused, LedgerEntry
from tests.core._builders import account, inputs, investment_account, ruling, tx
from tests.settings_helpers import in_currency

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


# ---------------------------------------------------------------- MF-40/T2: the same money twice

DAY = date(2026, 1, 15)
PUT_IN = Decimal("-100.00")


def _found(*ledger, day=DAY, amount=PUT_IN):
    return same_movement(FUND, ledger, day, amount)


@pytest.mark.parametrize("status", ["kept", "outside_cycle"])
def test_t2_a_counted_row_of_the_same_day_and_amount_is_found(status):
    row = _entry("t1", "-100.00", date=DAY, status=status)
    assert _found(row) == row


def test_t2_a_withdrawal_of_the_same_day_and_amount_is_found():
    row = _entry("t1", "100.00", date=DAY)
    assert _found(row, amount=Decimal("100.00")) == row


@pytest.mark.parametrize("day", [date(2026, 1, 14), date(2026, 1, 16)])
def test_t2_a_row_of_another_day_is_not_found(day):
    assert _found(_entry("t1", "-100.00", date=day)) is None


def test_t2_a_row_of_another_amount_is_not_found():
    assert _found(_entry("t1", "-100.01", date=DAY)) is None


def test_t2_a_row_of_the_other_sign_is_not_found():
    assert _found(_entry("t1", "100.00", date=DAY)) is None


@pytest.mark.parametrize("status", ["excluded", "unresolved"])
def test_t2_an_excluded_or_unresolved_row_is_not_found(status):
    assert _found(_entry("t1", "-100.00", date=DAY, status=status)) is None


@pytest.mark.parametrize("category, subcategory", [("Investments", "Bonds"), ("Food", "Fund")])
def test_t2_a_row_booked_elsewhere_is_not_found(category, subcategory):
    assert _found(_entry("t1", "-100.00", date=DAY, category=category, subcategory=subcategory)) is None


def test_t2_a_transfers_own_row_is_not_found():
    assert _found(_entry("transfer:t1", "-100.00", date=DAY)) is None


def test_t2_a_bank_row_is_found_past_a_transfers_own_row():
    row = _entry("t1", "-100.00", date=DAY)
    assert _found(_entry("transfer:t0", "-100.00", date=DAY), row) == row


@pytest.mark.parametrize("parts,expected", [
    (("100.00", "50.00", "30.00"), _position("100.00", "50.00", "30.00", "120.00")),
    (("100.00", "0", "100.00"), _position("100.00", "0", "100.00", "0")),
    (("100.00", "0", "100.01"), _position("100.00", "0", "100.01", "0", "0.01")),
], ids=["held", "all taken out", "one cent over"])
def test_position_of_never_goes_below_zero_and_says_by_how_much(parts, expected):
    assert position_of(*(Decimal(p) for p in parts)) == expected


# ---------------------------------------------------------------- the base currency (MF-50/T3)

def test_an_investment_in_the_base_currency_works():
    ruled = ruling("g1", "t1", "Investments", "Fund")
    ins = inputs(
        transactions=(tx(currency="EUR", amount="50.00"),), rulings=(ruled,), categories=frozenset({"Investments"}),
        accounts=(account(currency="EUR"), replace(investment_account("fund", "Fund"), currency="EUR")),
        settings=in_currency("EUR"))
    try:
        (got,) = build(ins)
    except BuildRefused as refusal:
        pytest.fail(f"refused: {refusal.reason}")
    assert (got.status, got.category, got.subcategory, got.amount_uah) == ("kept", "Investments", "Fund", Decimal("-50.00"))
