"""MF-36/T2 spec section 5: the mint (core.transfers.expand) and the build with transfers. Synthetic data only."""

import dataclasses
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.build import build
from moneyflow.core.kinds import debt, reimbursement
from moneyflow.core.model import BuildRefused, Inputs, Transfer
from moneyflow.core.transfers import expand
from tests.core._builders import (
    account, attribute_ruling, debt_account, inputs, investment_account, owner, reimbursement_ruling, tx,
)
from tests.settings_helpers import in_currency

CATS = frozenset({"Debts", "Food"})
CASH_FROM = date(2026, 1, 1)


def cash(currency: str = "UAH"):
    return dataclasses.replace(
        account("cash", currency=currency, kind="cash", cash_from=CASH_FROM), cash_opening=Decimal("1000.00"))


def transfer(id="t1", frm="alice", to="cash", amount="200.00", day=20, month=1, currency="UAH", note="back"):
    return Transfer(
        id=id, date=date(2026, month, day), time=datetime(2026, month, day, 14, 30), from_account=frm, to_account=to,
        amount=Decimal(amount), currency=currency, note=note, created_at=datetime(2026, month, day, 14, 30))


def make(*transfers, accounts=None, opening="500.00", extra_tx=(), extra_rulings=()) -> Inputs:
    """An income account anchors the 2026-01 cycle from 5 January; cash from 1 January; Alice owes 'opening'."""
    accts = accounts or (
        account("acc1"), account("inc", role="income"), cash(), account("inv", kind="investment"),
        debt_account("alice", "Alice", opening), debt_account("bob", "Bob", "0"))
    salary = tx("salary", account_id="inc", direction="income", amount="500.00", day=5, hour=9)
    base = inputs(
        transactions=(salary, *extra_tx), rulings=(attribute_ruling("salary", "2026-01"), *extra_rulings),
        accounts=accts, categories=CATS)
    return dataclasses.replace(base, transfers=tuple(transfers))


def refused(ins: Inputs, fn=expand) -> str:
    with pytest.raises(BuildRefused) as caught:
        fn(ins)
    return str(caught.value)


# ---------------------------------------------------------------- the mint


def test_expand_mints_a_repayment_as_income_on_the_cash_account_with_a_debt_ruling():
    out = expand(make(transfer("t1", "alice", "cash", "200.00", note="back")))
    minted = next(t for t in out.transactions if t.id == "transfer:t1")
    assert minted.account_id == "cash"
    assert (minted.date, minted.time) == (date(2026, 1, 20), datetime(2026, 1, 20, 14, 30))
    assert (minted.amount, minted.currency, minted.direction) == (Decimal("200.00"), "UAH", "income")
    assert (minted.mcc, minted.description, minted.comment, minted.source) == (None, "Alice", "back", "manual")
    ruling = next(r for r in out.rulings if r.id == "transfer:t1")
    assert (ruling.transaction_id, ruling.kind, ruling.created_by) == ("transfer:t1", "debt", "operator")
    assert dict(ruling.payload) == {"person": "alice", "kind": "repaid", "note": "back"}


def test_expand_mints_a_loan_as_expense_on_the_cash_account_with_kind_lent():
    out = expand(make(transfer("t2", "cash", "alice", "75.50", note=None)))
    minted = next(t for t in out.transactions if t.id == "transfer:t2")
    assert (minted.account_id, minted.direction, minted.amount, minted.comment) == ("cash", "expense", Decimal("75.50"), None)
    ruling = next(r for r in out.rulings if r.id == "transfer:t2")
    assert dict(ruling.payload) == {"person": "alice", "kind": "lent", "note": None}


def test_expand_keeps_the_rest_of_the_inputs_and_adds_one_transaction_and_one_ruling_per_transfer():
    ins = make(transfer("t1"), transfer("t2", "cash", "bob", "10.00", day=21))
    out = expand(ins)
    assert len(out.transactions) == len(ins.transactions) + 2
    assert len(out.rulings) == len(ins.rulings) + 2
    assert out.accounts == ins.accounts and out.today == ins.today


@pytest.mark.parametrize("frm,to,kinds", [
    ("acc1", "alice", "bank -> debt"), ("alice", "acc1", "debt -> bank"),
    ("cash", "acc1", "cash -> bank"), ("acc1", "cash", "bank -> cash"),
    ("alice", "bob", "debt -> debt"), ("cash", "cash", "cash -> cash"),
    ("acc1", "inc", "bank -> bank"),
    ("inv", "alice", "investment -> debt"), ("alice", "inv", "debt -> investment"),
])
def test_expand_refuses_every_pair_but_cash_and_debt(frm, to, kinds):
    message = refused(make(transfer("t1", frm, to)))
    assert f"transfer t1: only cash <-> debt and cash <-> investment are supported ({kinds})" in message


def test_expand_refuses_a_non_uah_transfer():
    assert "transfer t1: debts are UAH only (USD)" in refused(make(transfer("t1", currency="USD")))


def test_expand_refuses_a_uah_transfer_when_the_cash_account_is_not_uah():
    ins = make(transfer("t1"), accounts=(
        account("acc1"), account("inc", role="income"), cash("USD"), debt_account("alice", "Alice", "500.00")))
    assert "transfer t1: debts are UAH only" in refused(ins)


def test_expand_refuses_a_transfer_dated_before_cash_from():
    ins = make(transfer("t1"), accounts=(
        account("acc1"), account("inc", role="income"),
        dataclasses.replace(cash(), cash_from=date(2026, 1, 25)), debt_account("alice", "Alice", "500.00")))
    assert "transfer t1 is before the cash account starts (2026-01-25)" in refused(ins)


def test_expand_accepts_a_transfer_on_the_cash_from_day():
    out = expand(make(transfer("t1", day=1)))
    assert any(t.id == "transfer:t1" for t in out.transactions)


def test_expand_refuses_an_id_already_among_the_stored_transactions():
    ins = make(transfer("t1"), extra_tx=(tx("transfer:t1", account_id="cash", day=10),))
    assert "transfer:t1" in refused(ins)


def test_expand_refuses_an_id_already_among_the_stored_rulings():
    from tests.core._builders import debt_ruling
    ins = make(transfer("t1"), extra_tx=(tx("x1", account_id="cash", day=10),),
               extra_rulings=(debt_ruling("x1", "alice", "lent", id="transfer:t1"),))
    assert "transfer:t1" in refused(ins)


# ---------------------------------------------------------------- the build with transfers


def _entry(ledger, tid):
    return next(e for e in ledger if e.transaction_id == tid)


def test_build_books_a_repayment_under_debts_as_a_reimbursement_on_the_cash_account():
    e = _entry(build(make(transfer("t1", "alice", "cash", "200.00"))), "transfer:t1")
    assert (e.status, e.direction, e.category, e.subcategory) == ("kept", "reimbursement", "Debts", "Alice")
    assert (e.account_id, e.amount, e.budget_month) == ("cash", Decimal("200.00"), "2026-01")


def test_build_books_a_loan_under_debts_as_an_expense_on_the_cash_account():
    e = _entry(build(make(transfer("t2", "cash", "alice", "75.50"))), "transfer:t2")
    assert (e.status, e.direction, e.category, e.subcategory) == ("kept", "expense", "Debts", "Alice")
    assert (e.account_id, e.amount) == ("cash", Decimal("-75.50"))


def test_debt_balances_over_the_expanded_inputs_move_by_the_amount():
    ins = make(transfer("t1", "alice", "cash", "200.00"), transfer("t2", "cash", "bob", "30.00", day=21))
    assert debt.balances(expand(ins)) == {"alice": Decimal("300.00"), "bob": Decimal("30.00")}


def test_build_refuses_a_repayment_above_the_balance_naming_the_person_and_the_balance():
    message = refused(make(transfer("t1", "alice", "cash", "600.00")), build)
    assert "repaid 600.00 is more than Alice owes (500.00 before this row)" in message


def test_build_checks_bank_and_transfer_rows_together_in_time_order():
    # Alice owes 0; a later transfer lends 100; a repayment of 100 dated before it is refused.
    ins = make(transfer("t1", "cash", "alice", "100.00", day=20), transfer("t2", "alice", "cash", "100.00", day=10),
               opening="0.00")
    assert "repaid 100.00 is more than Alice owes (0.00 before this row)" in refused(ins, build)


def test_build_refuses_a_stored_bad_transfer_with_a_bank_account_on_a_side():
    assert "only cash <-> debt and cash <-> investment are supported (bank -> debt)" in refused(make(transfer("t1", "acc1", "alice")), build)


def test_build_refuses_a_stored_non_uah_transfer():
    assert "debts are UAH only" in refused(make(transfer("t1", currency="USD")), build)


def test_build_refuses_a_transfer_dated_outside_every_cycle():
    # cash starts on 1 January, the first cycle on 5 January
    assert refused(make(transfer("t1", "alice", "cash", "10.00", day=2)), build)


# ---------------------------------------------------------------- MF-40/T2: cash <-> investment

PAIRS = "only cash <-> debt and cash <-> investment are supported"
INV_CATS = frozenset({"Debts", "Food", "Investments"})


def make_inv(*transfers, **kw) -> Inputs:
    accounts = (
        account("acc1"), account("inc", role="income"), cash(), investment_account("fund", "Fund"),
        investment_account("bonds", "Bonds"), debt_account("alice", "Alice", "500.00"))
    return dataclasses.replace(make(*transfers, accounts=accounts, **kw), categories=INV_CATS)


def _accepted(ins: Inputs, fn=expand):
    try:
        return fn(ins)
    except BuildRefused as exc:
        raise AssertionError(f"refused: {exc}") from exc


def test_t2_cash_to_investment_mints_an_expense_with_a_category_ruling():
    out = _accepted(make_inv(transfer("t1", "cash", "fund", "200.00", note="in")))
    minted = next(t for t in out.transactions if t.id == "transfer:t1")
    assert (minted.account_id, minted.direction, minted.amount, minted.currency) == (
        "cash", "expense", Decimal("200.00"), "UAH")
    assert (minted.description, minted.comment, minted.source) == ("Fund", "in", "manual")
    ruling = next(r for r in out.rulings if r.id == "transfer:t1")
    assert (ruling.transaction_id, ruling.kind, ruling.created_by) == ("transfer:t1", "category", "operator")
    assert (ruling.payload["category"], ruling.payload["subcategory"]) == ("Investments", "Fund")


def test_t2_investment_to_cash_mints_an_income_with_a_reimbursement_ruling():
    out = _accepted(make_inv(transfer("t2", "fund", "cash", "75.50", note=None)))
    minted = next(t for t in out.transactions if t.id == "transfer:t2")
    assert (minted.account_id, minted.direction, minted.amount) == ("cash", "income", Decimal("75.50"))
    assert (minted.description, minted.comment, minted.source) == ("Fund", None, "manual")
    ruling = next(r for r in out.rulings if r.id == "transfer:t2")
    assert (ruling.transaction_id, ruling.kind, ruling.created_by) == ("transfer:t2", "reimbursement", "operator")
    assert (ruling.payload["category"], ruling.payload["subcategory"]) == ("Investments", "Fund")


def test_t2_build_books_a_contribution_under_investments():
    e = _entry(_accepted(make_inv(transfer("t1", "cash", "fund", "200.00")), build), "transfer:t1")
    assert (e.status, e.direction, e.category, e.subcategory) == ("kept", "expense", "Investments", "Fund")
    assert (e.account_id, e.amount, e.budget_month) == ("cash", Decimal("-200.00"), "2026-01")


def test_t2_build_books_a_withdrawal_under_investments_as_a_reimbursement():
    e = _entry(_accepted(make_inv(transfer("t1", "fund", "cash", "200.00")), build), "transfer:t1")
    assert (e.status, e.direction, e.category, e.subcategory) == ("kept", "reimbursement", "Investments", "Fund")
    assert (e.account_id, e.amount) == ("cash", Decimal("200.00"))


def test_t2_reimbursement_subcategory_is_read_from_the_payload():
    ruled = reimbursement_ruling("x1", "Investments")
    ruled = dataclasses.replace(ruled, payload={"category": "Investments", "subcategory": "Fund"})
    assert reimbursement.subcategory(ruled) == "Fund"


def test_t2_reimbursement_without_a_subcategory_has_none():
    assert reimbursement.subcategory(reimbursement_ruling("x1", "Food")) is None


@pytest.mark.parametrize("frm,to,kinds", [
    ("fund", "bonds", "investment -> investment"),
    ("acc1", "fund", "bank -> investment"), ("fund", "acc1", "investment -> bank"),
])
def test_t2_a_pair_with_an_investment_and_no_cash_is_refused_with_the_new_text(frm, to, kinds):
    assert f"transfer t1: {PAIRS} ({kinds})" in refused(make_inv(transfer("t1", frm, to)))


def test_t2_an_investment_transfer_is_uah_only():
    assert "UAH only (USD)" in refused(make_inv(transfer("t1", "cash", "fund", currency="USD")))


# ---------------------------------------------------------------- the base currency (MF-50/T3)

def _eur_accounts():
    plain = (
        account("acc1"), account("inc", role="income"), account("inv", kind="investment"),
        debt_account("alice", "Alice", "500.00"))
    return (*(dataclasses.replace(a, currency="EUR") for a in plain), cash("EUR"))


def test_a_cash_transfer_in_the_base_currency_is_counted():
    ins = dataclasses.replace(
        make(transfer("t1", currency="EUR"), accounts=_eur_accounts()), settings=in_currency("EUR"))
    ins = dataclasses.replace(
        ins, transactions=tuple(dataclasses.replace(t, currency="EUR") for t in ins.transactions))
    try:
        got = {e.transaction_id: e for e in build(ins)}["transfer:t1"]
    except BuildRefused as refusal:
        pytest.fail(f"refused: {refusal.reason}")
    assert (got.category, got.subcategory, got.currency, got.amount_uah) == ("Debts", "Alice", "EUR", Decimal("200.00"))


def test_a_cash_transfer_in_uah_is_refused_with_a_base_of_eur():
    ins = dataclasses.replace(make(transfer("t1")), settings=in_currency("EUR"))
    with pytest.raises(BuildRefused, match="EUR only"):
        expand(ins)


def test_with_a_base_of_uah_the_refusal_of_a_transfer_reads_as_before():
    said = refused(make(transfer("t1", currency="USD")))
    assert said == "transfer t1: debts are UAH only (USD)"
