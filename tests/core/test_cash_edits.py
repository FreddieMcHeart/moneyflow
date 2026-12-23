"""MF-44/T1: the mint (core.cash_edits.expand), corrections in cash in hand, and the build. Synthetic data only."""

import dataclasses
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core import cash_edits, transfers
from moneyflow.core.build import build
from moneyflow.core.cycles import build_cycles
from moneyflow.core.model import BuildRefused, CashEdit, Inputs
from moneyflow.core.reports import month_summaries
from tests.core._builders import account, attribute_ruling, inputs, rule, ruling, tx

CATS = frozenset({"Food", "Income", "misc"})
D = Decimal


def cash():
    return dataclasses.replace(
        account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=D("1000.00"))


def cash_edit(id="c1", kind="spending", difference="-300.00", day=20, month=1, year=2026, category="Food",
              subcategory="Cafe"):
    if kind == "income":
        category, subcategory = "Income", None
    if kind == "correction":
        category, subcategory = None, None
    return CashEdit(
        id=id, date=date(year, month, day), time=datetime(year, month, day, 14, 30), kind=kind,
        difference=D(difference), counted=D("700.00"), category=category, subcategory=subcategory,
        created_at=datetime(year, month, day, 14, 30))


def make(*edits, accounts=None, rules=(), second_cycle=False, extra_tx=(), extra_rulings=()) -> Inputs:
    """An income account anchors the 2026-01 cycle from 5 January (2026-02 from 25 January); cash from 1 January."""
    accts = accounts or (account("acc1"), account("inc", role="income"), cash())
    salaries = [tx("salary", account_id="inc", direction="income", amount="500.00", day=5, hour=9)]
    rulings = [attribute_ruling("salary", "2026-01")]
    if second_cycle:
        salaries.append(tx("salary2", account_id="inc", direction="income", amount="500.00", day=25, hour=9))
        rulings.append(attribute_ruling("salary2", "2026-02"))
    base = inputs(
        transactions=(*salaries, *extra_tx), rulings=(*rulings, *extra_rulings), rules=rules, accounts=accts,
        categories=CATS)
    return dataclasses.replace(base, cash_edits=tuple(edits))


def summaries(ins: Inputs):
    ledger = build(ins)
    return month_summaries(ledger, build_cycles(list(ledger), ins), ins)


def open_cash(ins: Inputs) -> Decimal:
    return summaries(ins)[-1].cash_in_hand


def one_row(ins: Inputs, edit_id: str):
    rows = [e for e in build(ins) if e.transaction_id == f"cash-edit:{edit_id}"]
    assert len(rows) == 1, f"ledger rows for {edit_id}: {len(rows)}"
    return rows[0]


# ---------------------------------------------------------------- the mint


@pytest.mark.parametrize("kind,difference,direction,category,subcategory", [
    ("spending", "-300.00", "expense", "Food", "Cafe"),
    ("income", "300.00", "income", "Income", None),
])
def test_expand_mints_a_transaction_and_a_category_ruling(kind, difference, direction, category, subcategory):
    ins = make(cash_edit("c1", kind, difference))
    out = cash_edits.expand(ins)
    assert [t.id for t in out.transactions[len(ins.transactions):]] == ["cash-edit:c1"]
    minted = out.transactions[-1]
    assert (minted.account_id, minted.date, minted.time) == ("cash", date(2026, 1, 20), datetime(2026, 1, 20, 14, 30))
    assert (minted.amount, minted.currency, minted.direction) == (D("300.00"), "UAH", direction)
    assert (minted.mcc, minted.description, minted.comment, minted.source) == (None, "Cash edit", "", "manual")
    added = out.rulings[len(ins.rulings):]
    assert [(r.id, r.transaction_id, r.kind, r.created_by) for r in added] == [
        ("cash-edit:c1", "cash-edit:c1", "category", "operator")]
    assert dict(added[0].payload) == {"category": category, "subcategory": subcategory, "note": None}


def test_a_correction_mints_nothing_next_to_a_spending():
    ins = make(cash_edit("c1"), cash_edit("c2", "correction", "-50.00"))
    out = cash_edits.expand(ins)
    assert [t.id for t in out.transactions[len(ins.transactions):]] == ["cash-edit:c1"]
    assert [r.id for r in out.rulings[len(ins.rulings):]] == ["cash-edit:c1"]


def test_the_transfer_expand_also_mints_cash_edits():
    out = transfers.expand(make(cash_edit("c1")))
    assert [t.id for t in out.transactions if t.id.startswith("cash-edit:")] == ["cash-edit:c1"]


@pytest.mark.parametrize("taken", ["transaction", "ruling"])
def test_a_taken_minted_id_is_refused(taken):
    if taken == "transaction":
        ins = make(cash_edit("c1"), extra_tx=(tx("cash-edit:c1", day=10),))
    else:
        ins = make(cash_edit("c1"), extra_rulings=(ruling("cash-edit:c1", "salary", "misc"),))
    with pytest.raises(BuildRefused):
        cash_edits.expand(ins)


def test_a_spending_without_a_cash_account_is_refused():
    with pytest.raises(BuildRefused):
        cash_edits.expand(make(cash_edit("c1"), accounts=(account("acc1"), account("inc", role="income"))))


# ---------------------------------------------------------------- build


def test_build_keeps_a_spending_in_the_open_cycle_with_its_category():
    e = one_row(make(cash_edit("c1")), "c1")
    assert (e.status, e.direction, e.category, e.subcategory) == ("kept", "expense", "Food", "Cafe")
    assert (e.account_id, e.amount, e.budget_month) == ("cash", D("-300.00"), "2026-01")


def test_an_income_edit_does_not_open_or_move_a_cycle():
    with_edit, without = make(cash_edit("c1", "income", "300.00")), make()
    e = one_row(with_edit, "c1")
    assert (e.status, e.category, e.budget_month, e.amount) == ("kept", "Income", "2026-01", D("300.00"))
    assert build_cycles(list(build(with_edit)), with_edit) == build_cycles(list(build(without)), without)


def test_a_spending_keeps_the_operators_category_when_a_rule_matches():
    matching = rule("r1", 1, 0, "misc", description_contains="Cash edit")
    e = one_row(make(cash_edit("c1"), rules=(matching,)), "c1")
    assert (e.category, e.subcategory) == ("Food", "Cafe")


# ---------------------------------------------------------------- corrections in cash in hand


def test_a_correction_moves_cash_and_changes_no_ledger_row():
    with_edit, without = make(cash_edit("c1", "correction", "-300.00")), make()
    assert build(with_edit) == build(without)
    assert open_cash(with_edit) == D("700.00")


def test_a_correction_dated_the_day_before_cash_from_is_not_counted():
    before = cash_edit("c1", "correction", "-300.00", day=31, month=12, year=2025)
    counted = cash_edit("c2", "correction", "-100.00")
    assert open_cash(make(before, counted)) == D("900.00")


def test_a_correction_dated_on_cash_from_is_counted():
    assert open_cash(make(cash_edit("c1", "correction", "-300.00", day=1))) == D("700.00")


def test_a_correction_on_the_cycles_last_day_is_counted_in_that_cycle():
    ins = make(cash_edit("c1", "correction", "-300.00", day=24), second_cycle=True)
    assert [(s.cycle_end, s.cash_in_hand) for s in summaries(ins)] == [
        (date(2026, 1, 24), D("700.00")), (None, D("700.00"))]


def test_a_correction_the_day_after_a_closed_cycles_end_leaves_that_cycle_unchanged():
    ins = make(cash_edit("c1", "correction", "-300.00", day=25), second_cycle=True)
    assert [(s.cycle_end, s.cash_in_hand) for s in summaries(ins)] == [
        (date(2026, 1, 24), D("1000.00")), (None, D("700.00"))]


@pytest.mark.parametrize("kind", ["spending", "correction"])
def test_a_difference_of_one_kopeck_moves_cash_by_one_kopeck(kind):
    assert open_cash(make(cash_edit("c1", kind, "-0.01"))) == D("999.99")


def test_two_corrections_add_up():
    ins = make(cash_edit("c1", "correction", "-300.00"), cash_edit("c2", "correction", "50.00", day=21))
    assert open_cash(ins) == D("750.00")


def test_corrections_sums_only_the_correction_kind_within_both_ends():
    edits = (
        cash_edit("a", "correction", "-1.00", day=9), cash_edit("b", "correction", "-2.00", day=10),
        cash_edit("c", "correction", "-4.00", day=20), cash_edit("d", "correction", "-8.00", day=21),
        cash_edit("e", "spending", "-16.00", day=15), cash_edit("f", "income", "32.00", day=15))
    assert cash_edits.corrections(edits, date(2026, 1, 10), date(2026, 1, 20)) == D("-6.00")
