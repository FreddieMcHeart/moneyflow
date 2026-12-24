from decimal import Decimal

import pytest

from moneyflow.core.build import STAGES, build, entries_before
from moneyflow.core.model import BuildRefused
from moneyflow.core.stages.arithmetic import arithmetic
from moneyflow.core.stages.categorize import categorize
from moneyflow.core.stages.cycles import cycles
from moneyflow.core.stages.reclassify import reclassify
from moneyflow.core.stages.exclude import exclude
from moneyflow.core.stages.exclude_late import exclude_late
from moneyflow.core.stages.ingest import ingest
from moneyflow.core.stages.split import split
from tests.core._builders import account, attribute_ruling, inputs, ruling, tx


def test_ruling_on_unknown_transaction_refuses():
    with pytest.raises(BuildRefused) as e:
        build(inputs(transactions=(tx(),), rulings=(ruling("g1", "ghost", "food"),)))
    assert e.value.transaction_id == "ghost"


def test_build_is_deterministic():
    inp = inputs(transactions=(tx("b", day=2), tx("a", day=2), tx("c", day=1)))
    first = build(inp)
    assert first == build(inp)
    assert isinstance(first, tuple)
    assert [e.transaction_id for e in first] == ["c", "a", "b"]


def test_stage_order():
    assert STAGES == [ingest, exclude, reclassify, categorize, exclude_late, split, cycles, arithmetic]


def _salary_inputs():
    accounts = (account("acc1", currency="USD"), account("inc", role="income"))
    salary = tx("pay", account_id="inc", direction="income", day=1)
    return inputs(
        transactions=(salary, tx("a", currency="USD", day=2)),
        rulings=(attribute_ruling("pay", "2026-01"),),
        accounts=accounts,
    )


def _expense(entries):
    return [(e.transaction_id, e.amount, e.amount_uah) for e in entries if e.transaction_id == "a"]


def test_entries_before_arithmetic_are_unsigned_and_unconverted():
    assert _expense(entries_before(arithmetic, _salary_inputs())) == [("a", Decimal("10.00"), None)]


def test_entries_before_arithmetic_have_their_budget_month():
    got = entries_before(arithmetic, _salary_inputs())
    assert {e.transaction_id: e.budget_month for e in got} == {"pay": "2026-01", "a": "2026-01"}


def test_entries_before_cycles_have_no_budget_month():
    got = entries_before(cycles, _salary_inputs())
    assert {e.transaction_id: e.budget_month for e in got} == {"pay": None, "a": None}


def test_entries_before_refuses_a_ruling_on_an_unknown_transaction():
    with pytest.raises(BuildRefused) as e:
        entries_before(arithmetic, inputs(transactions=(tx(),), rulings=(ruling("g1", "ghost", "food"),)))
    assert e.value.transaction_id == "ghost"
