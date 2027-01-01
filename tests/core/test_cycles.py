"""A23, A24: attributed income anchors cycles; every counted row gets a budget month. Synthetic data only."""

from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.build import STAGES, build
from moneyflow.core.cycles import (
    Cycle,
    build_cycles,
    cycle_of,
    is_salary,
    month_choices,
    salaries_without_month,
    start_without,
    suggested_month,
    suggested_start,
)
from moneyflow.core.model import BuildRefused
from moneyflow.core.reports import month_summaries
from moneyflow.core.stages.cycles import cycles as cycles_stage
from moneyflow.core.stages.ingest import ingest
from moneyflow.core.totals import month_totals
from tests.core._builders import (
    account,
    attribute_ruling,
    counted_on_ruling,
    exclude_ruling,
    fx_rate,
    inputs,
    reimbursement_ruling,
    rule,
    ruling,
    split_ruling,
    tx,
)
from tests.settings_helpers import by_calendar
from dataclasses import replace
from moneyflow.core.reports import cycle_days

ACCOUNTS = (account("acc1"), account("inc", role="income"))


def _salary(id: str, month: int, day: int, **kw):
    return tx(id, account_id="inc", direction="income", amount="500.00", month=month, day=day, hour=9, **kw)


def _inputs(transactions, rulings=(), accounts=ACCOUNTS):
    return inputs(transactions=tuple(transactions), rulings=tuple(rulings), accounts=accounts)


def _cycles(transactions, rulings):
    inp = _inputs(transactions, rulings)
    return build_cycles(ingest([], inp), inp)


def _by_id(ledger):
    return {e.transaction_id: e for e in ledger}


def test_one_cycle_per_attributed_month_anchored_on_earliest_income():
    got = _cycles(
        [_salary("s2", 2, 5), _salary("s1", 2, 3), _salary("s3", 3, 1)],
        [attribute_ruling("s2", "2026-02"), attribute_ruling("s1", "2026-02"), attribute_ruling("s3", "2026-03")],
    )
    assert got == (Cycle("2026-02", date(2026, 2, 3), date(2026, 2, 28)), Cycle("2026-03", date(2026, 3, 1), None))


def test_cycle_ends_day_before_next_anchor():
    got = _cycles(
        [_salary("a", 1, 10), _salary("b", 2, 20), _salary("c", 4, 1)],
        [attribute_ruling("a", "2026-01"), attribute_ruling("b", "2026-02"), attribute_ruling("c", "2026-04")],
    )
    assert [(c.budget_month, c.start, c.end) for c in got] == [
        ("2026-01", date(2026, 1, 10), date(2026, 2, 19)),
        ("2026-02", date(2026, 2, 20), date(2026, 3, 31)),
        ("2026-04", date(2026, 4, 1), None),
    ]


def test_a_later_month_that_starts_first_is_refused_with_months_between_them():
    with pytest.raises(BuildRefused, match="2026-09 would start on 2026-03-01, but 2026-01 starts on 2026-05-01"):
        _cycles(
            [_salary("late", 5, 1), _salary("early", 3, 1)],
            [attribute_ruling("late", "2026-01"), attribute_ruling("early", "2026-09")],
        )


def test_last_cycle_is_open():
    got = _cycles([_salary("a", 1, 5)], [attribute_ruling("a", "2026-01")])
    assert got == (Cycle("2026-01", date(2026, 1, 5), None),)
    assert cycle_of(got, date(2030, 1, 1)) == got[0]


def test_no_income_account_income_means_no_cycles():
    assert _cycles([tx("e1")], []) == ()


def test_row_on_start_day_belongs_to_new_cycle():
    ledger = build(
        _inputs(
            [_salary("a", 1, 10), _salary("b", 2, 10), tx("before", month=2, day=9), tx("on", month=2, day=10), tx("after", month=3, day=1)],
            [attribute_ruling("a", "2026-01"), attribute_ruling("b", "2026-02")],
        )
    )
    got = _by_id(ledger)
    assert got["before"].budget_month == "2026-01"
    assert got["on"].budget_month == "2026-02"
    assert got["after"].budget_month == "2026-02"
    assert got["a"].budget_month == "2026-01"
    assert got["b"].budget_month == "2026-02"


def test_row_on_last_day_of_closed_cycle_stays_in_it():
    ledger = build(
        _inputs([_salary("a", 1, 10), _salary("b", 2, 10), tx("last", month=2, day=9)], [attribute_ruling("a", "2026-01"), attribute_ruling("b", "2026-02")])
    )
    assert _by_id(ledger)["last"].budget_month == "2026-01"


def test_row_before_first_anchor_is_outside_cycle():
    ledger = build(_inputs([_salary("a", 1, 10), tx("old", day=9)], [attribute_ruling("a", "2026-01"), ruling("c1", "old", "food")]))
    old = _by_id(ledger)["old"]
    assert (old.status, old.budget_month, old.category) == ("outside_cycle", None, "food")


def test_row_on_first_anchor_day_is_inside():
    ledger = build(_inputs([_salary("a", 1, 10), tx("same", day=10)], [attribute_ruling("a", "2026-01")]))
    assert _by_id(ledger)["same"].budget_month == "2026-01"


def test_unresolved_before_first_anchor_is_outside_cycle():
    ledger = build(_inputs([_salary("a", 1, 10), tx("old", day=2), tx("new", day=11)], [attribute_ruling("a", "2026-01")]))
    got = _by_id(ledger)
    assert (got["old"].status, got["old"].budget_month) == ("outside_cycle", None)
    assert (got["new"].status, got["new"].budget_month) == ("unresolved", "2026-01")


def test_excluded_entry_has_no_budget_month():
    inp = _inputs([_salary("a", 1, 10), tx("off", account_id="off", day=15)], [attribute_ruling("a", "2026-01")], ACCOUNTS + (account("off", include=False),))
    off = _by_id(build(inp))["off"]
    assert (off.status, off.budget_month) == ("excluded", None)


def test_excluded_row_before_first_cycle_is_not_a_split_parent():
    """Only an excluded row WITH the split reason is a split parent; any other excluded row may sit outside every cycle."""
    inp = _inputs([_salary("a", 1, 10), tx("off", account_id="off", day=5)], [attribute_ruling("a", "2026-01")], ACCOUNTS + (account("off", include=False),))
    off = _by_id(build(inp))["off"]
    assert (off.status, off.budget_month) == ("excluded", None)


def test_reimbursement_never_anchors():
    rulings = [attribute_ruling("a", "2026-01"), reimbursement_ruling("r", "food")]
    ledger = build(_inputs([_salary("a", 1, 10), _salary("r", 2, 1)], rulings))
    got = _by_id(ledger)
    assert got["r"].direction == "reimbursement"
    assert got["r"].budget_month == "2026-01"
    assert build_cycles(list(ledger), _inputs([_salary("a", 1, 10), _salary("r", 2, 1)], rulings)) == (Cycle("2026-01", date(2026, 1, 10), None),)


def test_income_on_spending_account_never_anchors():
    ledger = build(_inputs([_salary("a", 1, 10), tx("gift", direction="income", day=12), tx("gift2", direction="income", month=2, day=12)], [attribute_ruling("a", "2026-01")]))
    got = _by_id(ledger)
    assert got["gift"].budget_month == "2026-01" and got["gift2"].budget_month == "2026-01"


def test_expense_on_income_account_never_anchors():
    ledger = build(_inputs([_salary("a", 1, 10), tx("fee", account_id="inc", day=12)], [attribute_ruling("a", "2026-01")]))
    assert _by_id(ledger)["fee"].budget_month == "2026-01"


def test_a_salary_with_no_month_waits():
    txs = [_salary("a", 1, 10), _salary("b", 2, 10), tx("e1", day=12, month=2)]
    rulings = [attribute_ruling("a", "2026-01"), ruling("c1", "b", "food"), ruling("c2", "e1", "food")]
    ledger = build(_inputs(txs, rulings))
    got = _by_id(ledger)
    assert (got["b"].status, got["b"].budget_month, got["b"].category) == ("waiting", None, "food")
    assert got["e1"].budget_month == "2026-01"
    assert [c.budget_month for c in build_cycles(list(ledger), _inputs(txs, rulings))] == ["2026-01"]


def test_the_only_salary_waits_and_the_other_rows_stay_as_they_are():
    txs = [_salary("a", 1, 10), tx("e1", day=12), tx("e2", day=13)]
    got = _by_id(build(_inputs(txs, [ruling("c1", "a", "food"), ruling("c2", "e1", "food")])))
    assert {i: (e.status, e.budget_month) for i, e in got.items()} == {
        "a": ("waiting", None), "e1": ("kept", None), "e2": ("unresolved", None)}


def test_a_salary_with_no_month_before_the_first_month_waits():
    rulings = [attribute_ruling("a", "2026-01"), ruling("c1", "b", "food")]
    got = _by_id(build(_inputs([_salary("a", 1, 10), _salary("b", 1, 5)], rulings)))["b"]
    assert (got.status, got.budget_month) == ("waiting", None)


def test_an_unresolved_salary_with_no_month_waits():
    got = _by_id(build(_inputs([_salary("a", 1, 10), _salary("b", 2, 10)], [attribute_ruling("a", "2026-01")])))["b"]
    assert (got.status, got.budget_month, got.category) == ("waiting", None, None)


def test_every_part_of_a_split_salary_with_no_month_waits():
    rulings = [attribute_ruling("a", "2026-01"), split_ruling("b", 1, "100.00", "food"), split_ruling("b", 2, "150.00", "misc")]
    ledger = build(_inputs([_salary("a", 1, 10), _salary("b", 2, 10)], rulings))
    got = {e.part: (e.status, e.budget_month) for e in ledger if e.transaction_id == "b"}
    assert got.pop(0) == ("excluded", None)
    assert set(got) >= {1, 2}
    assert set(got.values()) == {("waiting", None)}


def test_a_split_salary_with_no_month_before_the_first_month_waits():
    rulings = [attribute_ruling("a", "2026-01"), split_ruling("b", 1, "100.00", "food"), split_ruling("b", 2, "150.00", "misc")]
    ledger = build(_inputs([_salary("a", 1, 10), _salary("b", 1, 5)], rulings))
    assert {(e.status, e.budget_month) for e in ledger if e.transaction_id == "b" and e.part} == {("waiting", None)}


def test_counted_on_on_a_waiting_salary_is_accepted():
    rulings = [attribute_ruling("a", "2026-01"), counted_on_ruling("b", "2026-03-01")]
    got = _by_id(build(_inputs([_salary("a", 1, 10), _salary("b", 2, 25)], rulings)))["b"]
    assert (got.status, got.budget_month) == ("waiting", None)


def test_an_excluded_salary_with_no_month_stays_excluded():
    rulings = [attribute_ruling("a", "2026-01"), exclude_ruling("x", "b", "internal-transfer")]
    got = _by_id(build(_inputs([_salary("a", 1, 10), _salary("b", 2, 10)], rulings)))["b"]
    assert (got.status, got.reason, got.budget_month) == ("excluded", "internal-transfer", None)


def _two_months(december: tuple[int, int], january: tuple[int, int]):
    txs = [_salary("dec", *december), _salary("jan", *january)]
    return build(_inputs(txs, [attribute_ruling("dec", "2026-12"), attribute_ruling("jan", "2027-01")]))


@pytest.mark.parametrize("january", [(11, 30), (11, 29)], ids=["same-day", "day-before"])
def test_a_month_that_does_not_start_after_the_one_before_is_refused(january):
    message = f"2027-01 would start on 2026-11-{january[1]}, but 2026-12 starts on 2026-11-30"
    with pytest.raises(BuildRefused, match=message):
        _two_months((11, 30), january)


def test_a_month_that_starts_one_day_after_the_one_before_is_accepted():
    got = _by_id(_two_months((11, 30), (12, 1)))
    assert (got["dec"].budget_month, got["jan"].budget_month) == ("2026-12", "2027-01")


def test_attribute_on_non_candidate_refuses():
    with pytest.raises(BuildRefused, match="is not on an income-account income row") as refused:
        build(_inputs([_salary("a", 1, 10), tx("e1")], [attribute_ruling("a", "2026-01"), attribute_ruling("e1", "2026-01")]))
    assert refused.value.transaction_id == "e1"


def test_attribute_on_income_of_spending_account_refuses():
    with pytest.raises(BuildRefused, match="is not on an income-account income row"):
        build(_inputs([tx("gift", direction="income")], [attribute_ruling("gift", "2026-01")]))


@pytest.mark.parametrize("month", ["2026-13", "2026-00", "2026-1", "26-01", "", "2026-01-01", "x2026-01", "2026-01x", None])
def test_attribute_payload_malformed_refuses(month):
    with pytest.raises(BuildRefused, match="YYYY-MM") as refused:
        build(_inputs([_salary("a", 1, 10)], [attribute_ruling("a", month)]))
    assert refused.value.transaction_id == "a"


@pytest.mark.parametrize("month", ["2026-01", "2026-09", "2026-10", "2026-12"])
def test_attribute_payload_well_formed_builds(month):
    assert _cycles([_salary("a", 1, 10)], [attribute_ruling("a", month)])[0].budget_month == month


def test_attribution_decides_budget_month_not_category():
    ledger = build(
        _inputs(
            [_salary("a", 1, 10), tx("e1", day=12)],
            [attribute_ruling("a", "2026-03"), ruling("c1", "e1", "food")],
        )
    )
    got = _by_id(ledger)
    assert got["e1"].budget_month == "2026-03"
    assert got["e1"].category == "food"
    assert got["a"].category is None and got["a"].budget_month == "2026-03"


def test_no_cycles_leaves_entries_untouched():
    ledger = build(inputs(transactions=(tx("e1"),), rulings=(ruling("c1", "e1", "food"),)))
    assert (ledger[0].status, ledger[0].budget_month) == ("kept", None)


# Cycle-dependent refusals (split parts, manual rows, debts). Cycles: 2026-01 starts Jan 10, 2026-02 starts Feb 10 (open).
_TWO_CYCLES = [attribute_ruling("a", "2026-01"), attribute_ruling("b", "2026-02")]


def _split_build(parent_day, parent_month, part_date, accounts=ACCOUNTS):
    parts = (split_ruling("p", 1, "4.00", "food", date=part_date),)
    txs = [_salary("a", 1, 10), _salary("b", 2, 10), tx("p", amount="10.00", month=parent_month, day=parent_day)]
    return build(_inputs(txs, [*_TWO_CYCLES, *parts], accounts))


def test_split_part_before_cycle_start_refuses():
    with pytest.raises(BuildRefused, match=r"part 1 dated 2026-01-05, outside the row's cycle 2026-01-10\.\.2026-02-09") as refused:
        _split_build(20, 1, "2026-01-05")
    assert refused.value.transaction_id == "p"


def test_split_part_after_closed_cycle_end_refuses():
    with pytest.raises(BuildRefused, match=r"part 1 dated 2026-02-10, outside the row's cycle 2026-01-10\.\.2026-02-09") as refused:
        _split_build(20, 1, "2026-02-10")
    assert refused.value.transaction_id == "p"


def test_split_part_before_open_cycle_start_refuses():
    with pytest.raises(BuildRefused, match=r"part 1 dated 2026-02-09, outside the row's cycle 2026-02-10\.\.open") as refused:
        _split_build(15, 2, "2026-02-09")
    assert refused.value.transaction_id == "p"


def test_split_part_inside_cycle_builds():
    got = _by_id(_split_build(20, 1, "2026-02-09"))
    assert (got["p"].status, got["p"].budget_month) == ("kept", "2026-01")


def test_split_part_inside_open_cycle_builds():
    ledger = _split_build(15, 2, "2026-03-20")
    parts = [e for e in ledger if e.transaction_id == "p" and e.status == "kept"]
    assert {e.budget_month for e in parts} == {"2026-02"}


def test_split_parent_outside_every_cycle_refuses():
    with pytest.raises(BuildRefused, match=r"falls outside every cycle and cannot be split") as refused:
        _split_build(5, 1, None)
    assert refused.value.transaction_id == "p"


# A row, or one split part, counted on another day than its own.
_EARLY_SALARY = [attribute_ruling("a", "2026-01"), attribute_ruling("b", "2026-02"), counted_on_ruling("b", "2026-02-01")]


def test_counted_on_salary_opens_its_cycle_on_the_counted_day():
    txs = [_salary("a", 1, 1), _salary("b", 1, 23)]
    ledger = build(_inputs(txs, _EARLY_SALARY))
    assert build_cycles(list(ledger), _inputs(txs, _EARLY_SALARY)) == (
        Cycle("2026-01", date(2026, 1, 1), date(2026, 1, 31)), Cycle("2026-02", date(2026, 2, 1), None))
    salary = _by_id(ledger)["b"]
    assert (salary.budget_month, salary.date) == ("2026-02", date(2026, 1, 23))


def test_rows_between_the_bank_date_and_the_counted_day_stay_in_the_old_month():
    txs = [_salary("a", 1, 1), _salary("b", 1, 23), tx("on", day=23), tx("mid", day=27), tx("last", day=31)]
    got = _by_id(build(_inputs(txs, _EARLY_SALARY)))
    assert [got[i].budget_month for i in ("on", "mid", "last")] == ["2026-01"] * 3


def test_counted_on_expense_moves_to_the_month_of_the_counted_day():
    txs = [_salary("a", 1, 1), _salary("b", 2, 1), tx("e1", day=25)]
    rulings = [attribute_ruling("a", "2026-01"), attribute_ruling("b", "2026-02"), counted_on_ruling("e1", "2026-02-01")]
    got = _by_id(build(_inputs(txs, rulings)))["e1"]
    assert (got.budget_month, got.date) == ("2026-02", date(2026, 1, 25))


def test_counted_on_split_part_moves_and_the_remainder_stays():
    txs = (_salary("a", 1, 10), _salary("b", 2, 1), tx("p", amount="10.00", day=20))
    rulings = (attribute_ruling("a", "2026-01"), attribute_ruling("b", "2026-02"), split_ruling("p", 1, "4.00", "food"),
               counted_on_ruling("p", "2026-02-01", part=1))
    rules = (rule("r1", 10, 0, "misc", description_contains="shop"),)
    ledger = build(inputs(transactions=txs, rulings=rulings, rules=rules, accounts=ACCOUNTS))
    got = {e.part: (e.budget_month, e.category, e.date) for e in ledger if e.transaction_id == "p" and e.status == "kept"}
    assert got == {1: ("2026-02", "food", date(2026, 1, 20)), 2: ("2026-01", "misc", date(2026, 1, 20))}


def test_only_the_part_with_its_own_ruling_skips_the_split_date_refusal():
    txs = [_salary("a", 1, 10), _salary("b", 2, 10), tx("p", amount="10.00", day=20)]
    rulings = [*_TWO_CYCLES, split_ruling("p", 1, "4.00", "food", date="2026-01-05"),
               split_ruling("p", 2, "3.00", "food", date="2026-01-06"), counted_on_ruling("p", "2026-02-10", part=1)]
    with pytest.raises(BuildRefused, match="part 2 dated 2026-01-06, outside the row's cycle") as refused:
        build(_inputs(txs, rulings))
    assert refused.value.transaction_id == "p"


@pytest.mark.parametrize("target, part", [("off", None), ("e1", 1), ("p", 7), ("p", None)],
                         ids=["excluded-row", "part-of-unsplit-row", "unknown-part", "split-row-without-part"])
def test_counted_on_that_is_not_on_a_counted_row_refuses(target, part):
    txs = [_salary("a", 1, 10), tx("off", account_id="off", day=15), tx("e1", day=16), tx("p", amount="10.00", day=20)]
    rulings = [attribute_ruling("a", "2026-01"), split_ruling("p", 1, "4.00", "food"),
               counted_on_ruling(target, "2026-01-25", part=part)]
    with pytest.raises(BuildRefused, match="counted_on ruling is not on a counted row") as refused:
        build(_inputs(txs, rulings, ACCOUNTS + (account("off", include=False),)))
    assert refused.value.transaction_id == target


@pytest.mark.parametrize("day", ["2026-2-1", "01.02.2026", "20260201", "2026-02-30", "2026-02-01T00:00", "", None])
def test_counted_on_date_malformed_refuses(day):
    with pytest.raises(BuildRefused) as refused:
        build(_inputs([_salary("a", 1, 10)], [attribute_ruling("a", "2026-01"), counted_on_ruling("a", day)]))
    assert refused.value.transaction_id == "a"


@pytest.mark.parametrize("part", ["0", "-1", "x", ""])
def test_counted_on_part_that_is_not_a_positive_number_refuses(part):
    rulings = [attribute_ruling("a", "2026-01"), counted_on_ruling("a", "2026-01-12", part=part)]
    with pytest.raises(BuildRefused) as refused:
        build(_inputs([_salary("a", 1, 10)], rulings))
    assert refused.value.transaction_id == "a"


def test_counted_on_salary_converts_at_the_rate_of_its_bank_date():
    accounts = ACCOUNTS + (account("incusd", "USD", role="income"),)
    txs = (_salary("a", 1, 1), tx("b", account_id="incusd", currency="USD", direction="income", amount="500.00", day=23),
           tx("mid", day=27))
    rates = (fx_rate(23, "40"), fx_rate(1, "50", month=2))
    ledger = _by_id(build(inputs(transactions=txs, rulings=tuple(_EARLY_SALARY), accounts=accounts, fx_rates=rates)))
    assert (ledger["mid"].budget_month, ledger["b"].budget_month) == ("2026-01", "2026-02")
    assert (ledger["b"].date, ledger["b"].rate, ledger["b"].amount_uah) == (date(2026, 1, 23), Decimal("40"), Decimal("20000.00"))


def _unnamed(transactions, rulings=()):
    inp = _inputs(transactions, rulings)
    entries = []
    for stage in STAGES[: STAGES.index(cycles_stage)]:
        entries = stage(entries, inp)
    return salaries_without_month(entries, inp)


def test_every_salary_without_a_month_is_named_in_id_order():
    assert _unnamed([_salary("b", 1, 10), _salary("a", 2, 10)]) == ("a", "b")


def test_a_salary_with_a_month_is_not_named():
    got = _unnamed([_salary("a", 1, 10), _salary("b", 2, 10)], [attribute_ruling("a", "2026-01")])
    assert got == ("b",)


def test_an_excluded_salary_is_not_named():
    got = _unnamed([_salary("a", 1, 10), _salary("b", 2, 10)], [exclude_ruling("x", "a", "duplicate")])
    assert got == ("b",)


def test_an_expense_on_the_income_account_is_not_named():
    got = _unnamed([tx("a", account_id="inc", day=5), _salary("b", 1, 10)])
    assert got == ("b",)


def test_income_on_a_spending_account_is_not_named():
    got = _unnamed([tx("a", account_id="acc1", direction="income", day=5), _salary("b", 1, 10)])
    assert got == ("b",)


def test_a_split_salary_is_named_once():
    got = _unnamed([_salary("a", 1, 10)], [split_ruling("a", 1, "100.00", "food"), split_ruling("a", 2, "150.00", "misc")])
    assert got == ("a",)


# ---------------------------------------------------------------- the month to choose for a salary (MF-52/T2)


def _started(*months: tuple[int, int]) -> tuple[Cycle, ...]:
    return tuple(Cycle(f"{y}-{m:02d}", date(y, m, 1), None) for y, m in months)


def test_the_choices_fill_the_gaps_between_the_months():
    got = month_choices(_started((2026, 2), (2026, 5)), date(2026, 5, 20))
    assert got[1:-1] == ("2026-02", "2026-03", "2026-04", "2026-05")


def test_the_choices_add_one_month_before_the_first_and_one_after_the_last():
    assert month_choices(_started((2026, 3)), date(2026, 8, 20)) == ("2026-02", "2026-03", "2026-04")


def test_the_choices_with_no_month_are_the_month_of_the_salary_and_the_next():
    assert month_choices((), date(2026, 3, 31)) == ("2026-03", "2026-04")


def test_the_choices_cross_the_year():
    assert month_choices(_started((2026, 1), (2026, 12)), date(2026, 12, 5))[::13] == ("2025-12", "2027-01")


def test_the_choices_with_no_month_cross_the_year():
    assert month_choices((), date(2026, 12, 30)) == ("2026-12", "2027-01")


def test_the_suggested_month_is_the_one_after_the_last():
    assert suggested_month(_started((2026, 2), (2026, 12)), date(2026, 3, 5)) == "2027-01"


def test_the_suggested_month_with_no_month_is_the_one_after_the_salary():
    assert suggested_month((), date(2026, 12, 30)) == "2027-01"


@pytest.mark.parametrize(("day", "expected"), [
    (date(2026, 1, 29), date(2026, 1, 29)),
    (date(2026, 1, 28), date(2026, 2, 1)),
    (date(2026, 2, 2), date(2026, 2, 2)),
], ids=["3-days-before-own-day", "4-days-before-the-1st", "after-the-1st-own-day"])
def test_the_suggested_start_of_a_new_month_goes_by_the_gap_to_the_1st(day, expected):
    assert suggested_start(day, "2026-02", None) == expected


@pytest.mark.parametrize(("day", "started", "expected"), [
    (date(2026, 1, 28), date(2026, 1, 25), date(2026, 1, 28)),
    (date(2026, 1, 28), date(2026, 1, 28), date(2026, 1, 28)),
    (date(2026, 1, 30), date(2026, 2, 1), date(2026, 2, 1)),
    (date(2026, 1, 20), date(2026, 2, 5), date(2026, 1, 20)),
], ids=["started-before-the-day", "started-on-the-day", "started-after-the-day", "started-after-both"])
def test_the_suggested_start_leaves_the_start_of_a_started_month(day, started, expected):
    assert suggested_start(day, "2026-02", started) == expected


def test_the_suggested_month_follows_the_last_of_three_months():
    assert suggested_month(_started((2026, 2), (2026, 3), (2026, 6)), date(2026, 3, 5)) == "2026-07"


def test_a_salary_is_counted_income_on_an_income_account():
    ledger = _by_id(build(_inputs(
        [_salary("counted", 1, 10), _salary("waits", 2, 10), _salary("out", 1, 11), tx("spent", account_id="inc", day=12),
         tx("gift", direction="income", day=13)],
        [attribute_ruling("counted", "2026-01"), exclude_ruling("x", "out", "duplicate")])))
    assert ledger["waits"].status == "waiting"
    assert {id for id, entry in ledger.items() if is_salary(entry, {"inc"})} == {"counted", "waits"}


def test_the_start_without_a_salary_is_the_earliest_of_the_others_of_that_month():
    inp = _inputs(
        [_salary("first", 2, 3), _salary("second", 2, 5), _salary("third", 2, 7), _salary("other", 1, 4)],
        [attribute_ruling("first", "2026-02"), attribute_ruling("second", "2026-02"), attribute_ruling("third", "2026-02"),
         attribute_ruling("other", "2026-01")])
    entries = ingest([], inp)
    assert start_without(entries, inp, "2026-02", "first") == date(2026, 2, 5)
    assert start_without(entries, inp, "2026-02", "third") == date(2026, 2, 3)
    assert start_without(entries, inp, "2026-01", "other") is None


# One salary split between two months: part 1 stays on its own day, January 23, the rest is counted on February 1.

_SPLIT_SALARY = (split_ruling("late", 1, "100.00", "food"), counted_on_ruling("late", "2026-02-01", part=2))


def _with_a_split_salary(*others):
    rows = [_salary("first", 1, 1), _salary("late", 1, 23), *(_salary("other", *day) for day in others)]
    months = [attribute_ruling(row.id, "2026-02") for row in rows[1:]]
    return rows, [attribute_ruling("first", "2026-01"), *months, *_SPLIT_SALARY]


def test_a_salary_split_between_two_months_leaves_its_first_part_in_the_month_before():
    rows, rulings = _with_a_split_salary()
    ledger = build(_inputs([*rows, tx("same-day", day=23), tx("last-day", day=31), tx("first-day", month=2, day=1)], rulings))
    months = {(e.transaction_id, e.part): e.budget_month for e in ledger if e.status != "excluded"}
    assert months == {("first", 0): "2026-01", ("late", 1): "2026-01", ("late", 2): "2026-02",
                      ("same-day", 0): "2026-01", ("last-day", 0): "2026-01", ("first-day", 0): "2026-02"}


@pytest.mark.parametrize("other, start", [((1, 30), date(2026, 1, 30)), ((2, 5), date(2026, 2, 1))],
                         ids=["the-other-is-earlier", "the-split-one-is-earlier"])
def test_a_month_with_a_split_salary_and_another_starts_on_the_earlier_of_the_two(other, start):
    inp = _inputs(*_with_a_split_salary(other))
    assert [c.start for c in build_cycles(build(inp), inp)] == [date(2026, 1, 1), start]


def test_the_start_without_another_salary_is_the_start_of_the_split_one():
    inp = _inputs(*_with_a_split_salary((2, 5)))
    assert start_without(build(inp), inp, "2026-02", "other") == date(2026, 2, 1)


def _salary_in_parts(month, *days):
    """The month before is open since December 1; the two parts of the salary are counted on `days`."""
    return _inputs([_salary("first", 1, 1), _salary("late", 1, 10), _salary("other", 1, 11)], [
        attribute_ruling("first", "2025-12"), counted_on_ruling("first", "2025-12-01"), attribute_ruling("late", month),
        split_ruling("late", 1, "100.00", "food"), *(counted_on_ruling("late", day, part=n) for n, day in enumerate(days, 1)),
        attribute_ruling("other", month), counted_on_ruling("other", "2026-03-31")])


_STARTS_IN_PARTS = pytest.mark.parametrize("month, first, second, start", [
    ("2026-01", "2025-12-23", "2026-01-01", "2026-01-01"),
    ("2026-02", "2026-02-01", "2026-03-01", "2026-02-01"),
    ("2026-02", "2026-01-30", "2026-03-01", "2026-01-30"),
    ("2026-02", "2026-02-01", "2026-02-10", "2026-02-01"),
    ("2026-01", "2025-12-23", "2026-01-05", "2026-01-05"),
    ("2026-02", "2026-01-23", "2026-01-30", "2026-01-30"),
    ("2026-02", "2026-03-01", "2026-03-05", "2026-03-01"),
    ("2026-02", "2026-02-10", "2026-02-01", "2026-02-01"),
    ("2026-02", "2026-01-30", "2026-01-23", "2026-01-30"),
    ("2026-02", "2026-03-05", "2026-03-01", "2026-03-01"),
], ids=["before-and-inside", "inside-and-after", "before-and-after", "both-inside", "before-and-later-inside", "both-before", "both-after",
        "inside-later-first", "before-later-first", "after-later-first"])


@_STARTS_IN_PARTS
def test_a_split_salary_starts_its_month_by_the_days_of_its_parts(month, first, second, start):
    inp = _salary_in_parts(month, first, second)
    assert {c.budget_month: str(c.start) for c in build_cycles(build(inp), inp)} == {"2025-12": "2025-12-01", month: start}


@_STARTS_IN_PARTS
def test_the_start_without_another_salary_goes_by_the_days_of_the_parts(month, first, second, start):
    inp = _salary_in_parts(month, first, second)
    assert str(start_without(build(inp), inp, month, "other")) == start


@pytest.mark.parametrize("moved, start", [((), date(2026, 1, 23)), ((counted_on_ruling("late", "2026-02-01"),), date(2026, 2, 1))],
                         ids=["own-day", "counted-day"])
def test_a_salary_with_no_split_starts_its_month_on_its_counted_day(moved, start):
    months = [attribute_ruling("first", "2026-01"), attribute_ruling("late", "2026-02")]
    assert [c.start for c in _cycles([_salary("first", 1, 1), _salary("late", 1, 23)], [*months, *moved])] == [date(2026, 1, 1), start]


# ---------------------------------------------------------------- months by the calendar (MF-50/T3)

def _calendar(first: str, today: date, transactions=(), rulings=()):
    base = inputs(
        transactions=tuple(transactions), rulings=tuple(rulings), accounts=ACCOUNTS, settings=by_calendar(first))
    return replace(base, today=today)


def _months_of(inp):
    return build_cycles(ingest([], inp), inp)


def test_calendar_months_run_from_the_first_month_to_the_month_of_today():
    assert _months_of(_calendar("2026-01", date(2026, 3, 10))) == (
        Cycle("2026-01", date(2026, 1, 1), date(2026, 1, 31)),
        Cycle("2026-02", date(2026, 2, 1), date(2026, 2, 28)),
        Cycle("2026-03", date(2026, 3, 1), date(2026, 3, 31)))


def test_a_first_month_equal_to_the_month_of_today_gives_that_month_only():
    assert _months_of(_calendar("2026-03", date(2026, 3, 10))) == (Cycle("2026-03", date(2026, 3, 1), date(2026, 3, 31)),)


def test_a_first_month_later_than_today_gives_no_month():
    inp = _calendar("2026-04", date(2026, 3, 10), [_salary("s", 3, 1)], [attribute_ruling("s", "2026-03")])
    assert _months_of(inp) == ()


def test_calendar_months_go_from_december_to_january():
    assert _months_of(_calendar("2025-12", date(2026, 1, 15))) == (
        Cycle("2025-12", date(2025, 12, 1), date(2025, 12, 31)),
        Cycle("2026-01", date(2026, 1, 1), date(2026, 1, 31)))


def test_a_leap_february_ends_on_the_29th():
    assert _months_of(_calendar("2028-02", date(2028, 3, 5))) == (
        Cycle("2028-02", date(2028, 2, 1), date(2028, 2, 29)),
        Cycle("2028-03", date(2028, 3, 1), date(2028, 3, 31)))


def test_a_row_on_the_first_or_last_day_of_a_month_is_in_that_month():
    txs = [tx("first", day=1, month=2), tx("last", day=28, month=2), tx("next", day=1, month=3)]
    got = _by_id(build(_calendar("2026-01", date(2026, 3, 10), txs)))
    assert {i: e.budget_month for i, e in got.items()} == {"first": "2026-02", "last": "2026-02", "next": "2026-03"}


def test_a_row_before_the_first_calendar_month_is_outside():
    got = _by_id(build(_calendar("2026-02", date(2026, 3, 10), [tx("early", day=31, month=1)])))
    assert (got["early"].status, got["early"].budget_month) == ("outside_cycle", None)


def test_with_calendar_months_an_income_row_has_the_month_of_its_day_and_nothing_waits():
    inp = _calendar("2026-01", date(2026, 3, 10), [_salary("s", 2, 12)])
    got = _by_id(build(inp))["s"]
    assert (got.budget_month, got.status != "waiting") == ("2026-02", True)
    assert salaries_without_month(ingest([], inp), inp) == ()


def test_counted_on_still_moves_a_row_between_calendar_months():
    inp = _calendar("2026-01", date(2026, 3, 10), [tx("e", day=31, month=1)], [counted_on_ruling("e", "2026-02-01")])
    assert _by_id(build(inp))["e"].budget_month == "2026-02"


def test_salaries_on_the_1st_give_the_same_summaries_and_totals_counted_either_way():
    txs = [_salary("s1", 1, 1), _salary("s2", 2, 1), tx("e1", day=15, amount="12.00"), tx("e2", day=10, month=2)]
    rulings = [attribute_ruling("s1", "2026-01"), attribute_ruling("s2", "2026-02")]
    by_salary = replace(_inputs(txs, rulings), today=date(2026, 2, 20))
    calendar = _calendar("2026-01", date(2026, 2, 20), txs)

    def counted(inp):
        ledger = build(inp)
        return month_summaries(ledger, build_cycles(list(ledger), inp), inp), month_totals(ledger)

    wanted_summaries, wanted_totals = counted(by_salary)
    summaries, totals = counted(calendar)
    assert len(wanted_summaries) == 2
    assert totals == wanted_totals
    assert summaries[:-1] == wanted_summaries[:-1]
    last, wanted_last = summaries[-1], wanted_summaries[-1]
    # the end of the last month, and the two day counts that follow from it, are all that differs
    assert replace(last, cycle_end=None, days_total=31, days_left=11) == wanted_last
    assert (last.cycle_end, last.days_total, last.days_left) == (date(2026, 2, 28), 28, 8)


def test_the_current_calendar_month_has_its_own_length():
    inp = _calendar("2026-01", date(2026, 3, 10))
    days = cycle_days(_months_of(inp), inp.today)
    assert (days[-1].cycle_open, days[-1].days_total, days[-1].days_left) == (True, 31, 21)


def test_the_first_calendar_month_has_a_length_too():
    inp = _calendar("2026-03", date(2026, 3, 10))
    days = cycle_days(_months_of(inp), inp.today)
    assert (days[0].days_total, days[0].days_left) == (31, 21)
