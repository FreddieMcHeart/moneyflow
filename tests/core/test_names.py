"""Name changes (MF-18): the name check, and how an import applies the operator's renames and removes."""

from dataclasses import replace

import pytest

from moneyflow.core.model import PlanLine
from moneyflow.core.names import FIXED_CATEGORIES, BadName, InUse, NameChange, apply_changes, clean_name
from tests.core._builders import rule, ruling


def line(month: str, category: str, subcategory: str, currency: str = "UAH", amount: str = "10.00") -> PlanLine:
    from decimal import Decimal

    return PlanLine(f"{month}|{category}|{subcategory}|{currency}", month, category, subcategory, currency, Decimal(amount), None, False)


def rename(seq: int, old: str, new: str) -> NameChange:
    return NameChange(seq, old, None, new, None)


def rename_sub(seq: int, category: str, old: str, new: str) -> NameChange:
    return NameChange(seq, category, old, category, new)


def remove(seq: int, name: str) -> NameChange:
    return NameChange(seq, name, None, None, None)


def apply(changes, *, categories=("Alpha", "Beta"), colours=None, rules=(), rulings=(), plan_lines=None):
    return apply_changes(
        changes,
        categories=frozenset(categories),
        category_colours=dict(colours or {}),
        rules=tuple(rules),
        rulings=tuple(rulings),
        plan_lines=plan_lines,
    )


# R1: the name check

def test_clean_name_trims():
    assert clean_name("  Fun  ") == "Fun"


@pytest.mark.parametrize(
    ("raw", "expected"), [(" A", "A"), ("x" * 60 + " ", "x" * 60), ("\tDining out", "Dining out"), (" Cafe & Bar ", "Cafe & Bar")]
)
def test_clean_name_accepts_1_to_60_characters_after_trimming(raw, expected):
    assert clean_name(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "x" * 61, "  " + "x" * 61 + "  ", "a/b", "a|b", "a\nb", "a\tb", "a\x00b", "a\x7fb"])
def test_clean_name_refuses_what_r1_names(raw):
    with pytest.raises(BadName):
        clean_name(raw)


@pytest.mark.parametrize("raw", [None, 5, ["Fun"], b"Fun"])
def test_clean_name_refuses_a_value_that_is_not_a_string(raw):
    with pytest.raises(BadName):
        clean_name(raw)


def test_fixed_categories_are_the_four_named_in_code():
    assert FIXED_CATEGORIES == frozenset({"Credit", "Debts", "Income", "Investments"})


def test_the_investments_name_is_the_one_exclude_late_checks():
    from moneyflow.core.stages import exclude_late

    assert getattr(exclude_late, "CATEGORY", None) in FIXED_CATEGORIES


# R5: the detail text of a refused remove

def test_in_use_detail_lists_the_non_zero_parts_in_r5_order():
    counts = {"ledger rows": 3, "plan lines": 0, "rules": 1, "rulings": 0, "subcategories": 2}
    assert InUse(counts).detail == "used by: 3 ledger rows, 1 rules, 2 subcategories"


def test_in_use_detail_with_every_part():
    counts = {"ledger rows": 1, "plan lines": 2, "rules": 3, "rulings": 4, "subcategories": 5}
    assert InUse(counts).detail == "used by: 1 ledger rows, 2 plan lines, 3 rules, 4 rulings, 5 subcategories"


def test_in_use_detail_names_cash_edits_last():
    counts = {"cash edits": 2, "ledger rows": 1, "subcategories": 3}
    assert InUse(counts).detail == "used by: 1 ledger rows, 3 subcategories, 2 cash edits"


# apply_changes: each kind

def test_category_rename_reaches_every_place_a_name_lives():
    out = apply(
        [rename(1, "Alpha", "Groceries")],
        categories=("Alpha", "Beta"),
        colours={"Alpha": "#111111", "Beta": "#222222"},
        rules=(rule("r1", 1, 0, "Alpha", "cafe", description_contains="x"), rule("r2", 1, 1, "Beta")),
        rulings=(ruling("g1", "t1", "Alpha", "cafe"), ruling("g2", "t2", "Beta")),
        plan_lines=[line("2026-01", "Alpha", "cafe"), line("2026-01", "Beta", "")],
    )
    assert out.categories == frozenset({"Groceries", "Beta"})
    assert out.category_colours == {"Groceries": "#111111", "Beta": "#222222"}
    assert [(r.id, r.result["category"], r.result["subcategory"]) for r in out.rules] == [
        ("r1", "Groceries", "cafe"), ("r2", "Beta", None),
    ]
    assert [(g.id, g.payload["category"], g.payload["subcategory"]) for g in out.rulings] == [
        ("g1", "Groceries", "cafe"), ("g2", "Beta", None),
    ]
    assert [(p.id, p.category, p.subcategory) for p in out.plan_lines] == [
        ("2026-01|Groceries|cafe|UAH", "Groceries", "cafe"), ("2026-01|Beta||UAH", "Beta", ""),
    ]


def test_category_rename_keeps_every_other_field_of_a_rule_a_ruling_and_a_plan_line():
    r = rule("r1", 7, 3, "Alpha", None, description_contains="x")
    g = ruling("g1", "t1", "Alpha")
    p = line("2026-01", "Alpha", "", "USD", "5.50")
    out = apply([rename(1, "Alpha", "Groceries")], rules=(r,), rulings=(g,), plan_lines=[p])
    (r2,), (g2,), (p2,) = out.rules, out.rulings, out.plan_lines
    assert (r2.id, r2.kind, r2.priority, r2.ordinal, dict(r2.match), r2.active, r2.created_by) == (
        "r1", "categorize", 7, 3, {"description_contains": "x"}, True, "test",
    )
    assert (g2.id, g2.transaction_id, g2.kind, g2.created_by) == ("g1", "t1", "category", "test")
    assert (r2.result["category"], g2.payload["category"], p2.category) == ("Groceries",) * 3
    assert (p2.budget_month, p2.currency, p2.amount, p2.source, p2.handed_over) == ("2026-01", "USD", p.amount, None, False)


def test_subcategory_rename_changes_the_pair_and_nothing_else():
    out = apply(
        [rename_sub(1, "Alpha", "cafe", "coffee")],
        colours={"Alpha": "#111111"},
        rules=(
            rule("r1", 1, 0, "Alpha", "cafe"), rule("r2", 1, 1, "Alpha", "bar"), rule("r3", 1, 2, "Beta", "cafe"),
            rule("r4", 1, 3, "Alpha"),
        ),
        rulings=(ruling("g1", "t1", "Alpha", "cafe"), ruling("g2", "t2", "Beta", "cafe")),
        plan_lines=[line("2026-01", "Alpha", "cafe"), line("2026-01", "Beta", "cafe")],
    )
    assert out.categories == frozenset({"Alpha", "Beta"})
    assert out.category_colours == {"Alpha": "#111111"}
    assert [(r.result["category"], r.result["subcategory"]) for r in out.rules] == [
        ("Alpha", "coffee"), ("Alpha", "bar"), ("Beta", "cafe"), ("Alpha", None),
    ]
    assert [(g.payload["category"], g.payload["subcategory"]) for g in out.rulings] == [("Alpha", "coffee"), ("Beta", "cafe")]
    assert [(p.id, p.subcategory) for p in out.plan_lines] == [
        ("2026-01|Alpha|coffee|UAH", "coffee"), ("2026-01|Beta|cafe|UAH", "cafe"),
    ]


def test_category_remove_drops_the_name_and_its_colour():
    out = apply([remove(1, "Alpha")], colours={"Alpha": "#111111", "Beta": "#222222"})
    assert out.categories == frozenset({"Beta"})
    assert out.category_colours == {"Beta": "#222222"}


def test_a_change_for_a_name_the_input_does_not_hold_changes_nothing():
    hit = rename(4, "Beta", "Delta")
    out = apply([rename(1, "Gamma", "Epsilon"), rename_sub(2, "Beta", "none", "other"), remove(3, "Nobody"), hit],
                colours={"Alpha": "#111111"}, rules=(rule("r1", 1, 0, "Alpha"),), plan_lines=[line("2026-01", "Alpha", "")])
    assert out.categories == frozenset({"Alpha", "Delta"})
    assert out.category_colours == {"Alpha": "#111111"}
    assert [r.result["category"] for r in out.rules] == ["Alpha"]
    assert [p.id for p in out.plan_lines] == ["2026-01|Alpha||UAH"]
    assert out.applied == ((hit, 1),)


# apply_changes: sequences

def test_a_chain_walks_in_seq_order():
    out = apply([rename(1, "Alpha", "Beta2"), rename(2, "Beta2", "Gamma")], categories=("Alpha",),
                rules=(rule("r1", 1, 0, "Alpha"),), plan_lines=[line("2026-01", "Alpha", "")])
    assert out.categories == frozenset({"Gamma"})
    assert [r.result["category"] for r in out.rules] == ["Gamma"]
    assert [p.id for p in out.plan_lines] == ["2026-01|Gamma||UAH"]


def test_changes_are_applied_in_seq_order_whatever_the_order_given():
    out = apply([rename(2, "Beta2", "Gamma"), rename(1, "Alpha", "Beta2")], categories=("Alpha",))
    assert out.categories == frozenset({"Gamma"})
    assert [c.seq for c, _ in out.applied] == [1, 2]


def test_a_rename_back_restores_the_name():
    out = apply([rename(1, "Alpha", "Groceries"), rename(2, "Groceries", "Alpha")], categories=("Alpha", "Beta"),
                colours={"Alpha": "#111111"}, rulings=(ruling("g1", "t1", "Alpha"),))
    assert out.categories == frozenset({"Alpha", "Beta"})
    assert out.category_colours == {"Alpha": "#111111"}
    assert [g.payload["category"] for g in out.rulings] == ["Alpha"]
    assert [(c.seq, n) for c, n in out.applied] == [(1, 3), (2, 3)]


def test_a_colour_already_given_for_the_new_name_wins():
    out = apply([rename(1, "Alpha", "Beta")], categories=("Alpha", "Beta"), colours={"Alpha": "#111111", "Beta": "#222222"})
    assert out.category_colours == {"Beta": "#222222"}


def test_the_new_name_takes_the_old_colour_when_it_has_none_of_its_own():
    out = apply([rename(1, "Alpha", "Groceries")], categories=("Alpha", "Beta"), colours={"Alpha": "#111111"})
    assert out.category_colours == {"Groceries": "#111111"}


def test_an_older_remove_then_a_rename_onto_the_removed_name_gives_that_name():
    """R7: the remove drops an incoming Beta, the later rename Alpha to Beta then yields Beta."""
    out = apply([remove(1, "Beta"), rename(2, "Alpha", "Beta")], categories=("Alpha", "Beta"),
                colours={"Alpha": "#111111", "Beta": "#222222"})
    assert out.categories == frozenset({"Beta"})
    assert out.category_colours == {"Beta": "#111111"}


# apply_changes: R9, None, no mutation

def test_two_plan_lines_meeting_after_a_rename_refuse_and_name_the_id():
    lines = [line("2026-01", "Alpha", "cafe"), line("2026-01", "Beta", "cafe")]
    with pytest.raises(ValueError, match=r"^plan lines collide after name changes: 2026-01\|Beta\|cafe\|UAH$"):
        apply([rename(1, "Alpha", "Beta")], plan_lines=lines)


def test_two_plan_lines_meeting_after_a_subcategory_rename_refuse():
    lines = [line("2026-01", "Alpha", "cafe"), line("2026-01", "Alpha", "coffee")]
    with pytest.raises(ValueError, match="plan lines collide after name changes"):
        apply([rename_sub(1, "Alpha", "cafe", "coffee")], plan_lines=lines)


def test_plan_lines_of_none_stay_none():
    out = apply([rename(1, "Alpha", "Groceries")], plan_lines=None)
    assert out.plan_lines is None
    assert out.categories == frozenset({"Groceries", "Beta"})


def test_the_input_is_not_mutated():
    colours = {"Alpha": "#111111"}
    lines = [line("2026-01", "Alpha", "cafe")]
    rules = (rule("r1", 1, 0, "Alpha", "cafe"),)
    rulings = (ruling("g1", "t1", "Alpha", "cafe"),)
    categories = frozenset({"Alpha", "Beta"})
    out = apply_changes(
        [rename(1, "Alpha", "Groceries"), rename_sub(2, "Groceries", "cafe", "coffee"), remove(3, "Beta")],
        categories=categories, category_colours=colours, rules=rules, rulings=rulings, plan_lines=lines,
    )
    assert out.categories == frozenset({"Groceries"}) and out.category_colours == {"Groceries": "#111111"}
    assert colours == {"Alpha": "#111111"}
    assert [p.id for p in lines] == ["2026-01|Alpha|cafe|UAH"]
    assert rules[0].result["category"] == "Alpha" and rulings[0].payload["category"] == "Alpha"
    assert categories == frozenset({"Alpha", "Beta"})


# apply_changes: what was applied

def test_applied_counts_every_value_a_change_rewrote():
    change = rename(1, "Alpha", "Groceries")
    out = apply(
        [change], categories=("Alpha", "Beta"), colours={"Alpha": "#111111"},
        rules=(rule("r1", 1, 0, "Alpha"), rule("r2", 1, 1, "Beta")),
        rulings=(ruling("g1", "t1", "Alpha"), ruling("g2", "t2", "Alpha")),
        plan_lines=[line("2026-01", "Alpha", ""), line("2026-02", "Alpha", ""), line("2026-01", "Beta", "")],
    )
    # 1 category name + 1 colour key + 1 rule + 2 rulings + 2 plan lines
    assert out.applied == ((change, 7),)


def test_applied_leaves_out_a_change_that_matched_nothing_and_keeps_seq_order():
    first, miss, last = rename(1, "Alpha", "Groceries"), rename(2, "Nobody", "Other"), rename_sub(3, "Groceries", "cafe", "coffee")
    out = apply([first, miss, last], categories=("Alpha",), rules=(rule("r1", 1, 0, "Alpha", "cafe"),))
    assert out.applied == ((first, 2), (last, 1))


def test_applied_counts_a_removed_name_once_per_value_dropped():
    change = remove(1, "Alpha")
    out = apply([change], colours={"Alpha": "#111111"})
    assert out.applied == ((change, 2),)


def test_a_chain_is_counted_per_change():
    one, two = rename(1, "Alpha", "Beta2"), rename(2, "Beta2", "Gamma")
    out = apply([one, two], categories=("Alpha",), rulings=(ruling("g1", "t1", "Alpha"),))
    assert out.applied == ((one, 2), (two, 2))


@pytest.mark.parametrize("change", [rename(1, "Alpha", "Groceries"), rename_sub(1, "Alpha", "cafe", "coffee")],
                         ids=["category", "subcategory"])
def test_a_rename_keeps_the_due_day_of_a_plan_line(change):
    out = apply([change], plan_lines=[replace(line("2026-01", "Alpha", "cafe"), due_day=15)])
    assert [p.due_day for p in out.plan_lines] == [15]


@pytest.mark.parametrize("change", [rename(1, "Alpha", "Groceries"), rename_sub(1, "Alpha", "cafe", "coffee")],
                         ids=["category", "subcategory"])
def test_a_rename_keeps_the_closed_mark_of_a_plan_line(change):
    out = apply([change], plan_lines=[replace(line("2026-01", "Alpha", "cafe"), closed=True)])
    assert [p.closed for p in out.plan_lines] == [True]


def test_income_is_named_in_code():
    assert "Income" in FIXED_CATEGORIES


def test_in_use_params_have_all_six_counts_zeros_too():
    assert InUse({"ledger rows": 3}).params == {
        "ledger_rows": 3, "plan_lines": 0, "rules": 0, "rulings": 0, "subcategories": 0, "cash_edits": 0,
    }
