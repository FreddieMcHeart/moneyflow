"""Red tests for the findings of the review of MF-48/T4 (spec section 4, "Added after the review of T4").

Synthetic data only. The seeds are those of the other entry tests; a category "extra" with a subcategory "sub" is added
where a test renames or removes it.
"""

from datetime import date, datetime

import pytest

from moneyflow.core.model import BuildRefused
from moneyflow.services import category_edit, entries
from moneyflow.services.change import change, preview
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build, dump
from tests.services import test_entries as white_seed
from tests.services import test_entry_inputs as inputs_seed
from tests.services import test_entry_manual as manual_seed
from tests.services import test_entry_rulings as rulings_seed

COLLECTIONS = (*mongo.COLLECTIONS, "entry_changes")


@pytest.fixture
def make(store_conn):
    """The store seeded by one of the other test modules, with the account fields moved."""

    def seeded(module):
        store_conn.db.entry_changes.delete_many({})
        module.seed(store_conn)
        store_conn.db.build_state.update_one(
            {"_id": "inputs"}, {"$set": {"files_moved_at": datetime(2026, 2, 1)}}, upsert=True)
        return store_conn

    yield seeded
    store_conn.db.entry_changes.delete_many({})


def everything(conn):
    return dump(conn, *COLLECTIONS)


def do_set(conn, kind, raw):
    return change(conn, entries.to_set(conn, kind, raw, fetch=manual_seed.Fetch()), today=TODAY)


def remove(conn, kind, key):
    return change(conn, entries.to_remove(conn, kind, key), today=TODAY)


def undo(conn, number):
    return change(conn, entries.to_undo(conn, number), today=TODAY)


def refused(conn, call, *words):
    """EntryRefused that names every word, and nothing written."""
    before = everything(conn)
    with pytest.raises(entries.EntryRefused) as refusal:
        call()
    for word in words:
        assert word in str(refusal.value)
    assert everything(conn) == before


def category_of(conn, transaction_id):
    found = conn.db.rulings.find_one({"transaction_id": transaction_id, "kind": "category"})
    return None if found is None else found["payload"]["category"]


# ---------------------------------------------------------------- 1: white-card without a category

SPLIT = {"transaction": "leg1", "parts": [{"amount": "40.00", "category": "food"}]}
BARE = {"transaction": "leg1"}


def split_white_card(conn):
    """A white card whose category was then edited in the app, split: the remainder has that category."""
    do_set(conn, "white-card", {"transaction": "leg1", "category": "food", "subcategory": "cafe"})
    category_edit.set_category(conn, "leg1", "Income", None, today=TODAY)
    do_set(conn, "split", SPLIT)
    assert conn.db.ledger_entries.find_one({"transaction_id": "leg1", "category": "Income"}) is not None


def test_white_card_without_a_category_keeps_the_stored_one_of_a_split_row(make):
    conn = make(white_seed)
    split_white_card(conn)
    refused(conn, lambda: do_set(conn, "white-card", BARE), "category")
    assert category_of(conn, "leg1") == "Income"


def test_white_card_without_a_category_is_refused_by_the_command_not_by_the_build(make):
    conn = make(white_seed)
    do_set(conn, "white-card", {"transaction": "leg1", "category": "food"})
    refused(conn, lambda: do_set(conn, "white-card", BARE), "category")


def test_control_white_card_without_a_category_and_none_stored(make):
    conn = make(white_seed)
    do_set(conn, "white-card", {"transaction": "leg1", "category": "food"})
    do_set(conn, "split", SPLIT)
    conn.db.rulings.delete_one({"_id": "category:leg1"})  # only the split is left to carry the row
    rebuild(conn, today=TODAY)
    do_set(conn, "white-card", BARE)
    assert category_of(conn, "leg1") is None
    assert conn.db.rulings.find_one({"_id": "white_card:leg1"}) is not None
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- 2: undo after a name is gone


def _named(subcategory):
    return {"category": "extra"} | ({} if subcategory is None else {"subcategory": subcategory})


# kind -> seed, the key, the entry with the given subcategory of "extra"
NAMED = {
    "rule": (inputs_seed, "r-x", lambda sub: inputs_seed.a_rule(
        "r-x", "categorize", {"description_contains": "shop"}, _named(sub), priority=5)),
    "split": (rulings_seed, "e1", lambda sub: {"transaction": "e1", "parts": [{"amount": "40.00", **_named(sub)}]}),
    "reimbursement": (rulings_seed, "back", lambda sub: {"transaction": "back", "category": "extra"}),
    "white-card": (white_seed, "leg1", lambda sub: {"transaction": "leg1", **_named(sub)}),
    "manual": (manual_seed, "m1", lambda sub: manual_seed.entry(**{**_named(None), "subcategory": sub})),
}
# way -> the subcategory the entry names, what the app does to the names once no entry uses them
GONE = {
    "category-renamed": ("sub", lambda conn: store.rename_category(conn, "extra", "extra2")),
    "category-removed": (None, lambda conn: store.remove_category(conn, "extra")),
    "subcategory-renamed": ("sub", lambda conn: store.rename_subcategory(conn, "extra", "sub", "sub2")),
    "subcategory-removed": ("sub", lambda conn: store.remove_subcategory(conn, "extra", "sub")),
}
# a reimbursement has no subcategory
PAIRS = [(k, w) for k in NAMED for w in GONE if not (k == "reimbursement" and w.startswith("subcategory"))]


def set_and_removed(make, kind, subcategory):
    """Change 1 sets the entry with the names of "extra", change 2 removes it."""
    module, key, raw = NAMED[kind]
    conn = make(module)
    store.add_category(conn, "extra")
    if subcategory is not None:
        store.add_subcategory(conn, "extra", subcategory)
    do_set(conn, kind, raw(subcategory))
    remove(conn, kind, key)
    return conn


@pytest.mark.parametrize(("kind", "way"), PAIRS)
def test_undo_does_not_bring_back_a_name_that_is_gone(make, kind, way):
    subcategory, lose = GONE[way]
    conn = set_and_removed(make, kind, subcategory)
    lose(conn)
    refused(conn, lambda: undo(conn, 2), way.split("-")[0])


@pytest.mark.parametrize("kind", NAMED)
def test_control_undo_with_every_name_there(make, kind):
    conn = set_and_removed(make, kind, "sub")
    before = len(entries.listing(conn, kind))
    undo(conn, 2)
    assert len(entries.listing(conn, kind)) == before + 1
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- 3: an empty text matches every row


@pytest.mark.parametrize("key", [
    "description_contains", "description_prefix", "description_equals", "account", "direction", "amount_lt",
    "amount_gte",
])
def test_a_rule_with_an_empty_text_in_match(make, key):
    conn = make(inputs_seed)
    raw = inputs_seed.a_rule("r-empty", "categorize", {key: ""}, {"category": "misc"}, priority=5)
    refused(conn, lambda: do_set(conn, "rule", raw), "match")


@pytest.mark.parametrize("strings", [[""], ["to q", ""]], ids=["only", "among-others"])
def test_an_owner_with_an_empty_counterparty_string(make, strings):
    conn = make(inputs_seed)
    raw = {"id": "q", "display": "Q", "counterparty_strings": strings, "budget": False}
    refused(conn, lambda: do_set(conn, "owner", raw), "counterparty_strings")


# ---------------------------------------------------------------- 4: manual with budget_month


def salary(month="2026-03", **changes):
    raw = manual_seed.entry(account="inc", direction="income", amount="5000.00", category="Income",
                            subcategory=None, **changes)
    return raw if month is None else raw | {"budget_month": month}


def listed(conn, kind="manual", key="m1"):
    field = "key" if kind == "manual" else "transaction"
    return [e for e in entries.listing(conn, kind) if e[field] == key]


def month_of(conn):
    return [r["payload"]["budget_month"] for r in conn.db.rulings.find({"transaction_id": "m1", "kind": "attribute"})]


def test_a_manual_salary_is_set_and_listed_with_its_month(make):
    conn = make(manual_seed)
    do_set(conn, "manual", salary())
    assert month_of(conn) == ["2026-03"]
    assert [e["budget_month"] for e in listed(conn)] == ["2026-03"]
    assert_results_are_a_fresh_build(conn)


def test_what_list_prints_of_a_manual_salary_goes_back_into_set(make):
    conn = make(manual_seed)
    do_set(conn, "manual", salary())
    first = listed(conn)
    do_set(conn, "manual", {k: v for k, v in first[0].items() if k != "created_by"})
    assert listed(conn) == first and month_of(conn) == ["2026-03"]


def test_a_manual_salary_is_replaced_removed_and_undone(make):
    conn = make(manual_seed)
    before = dump(conn, *mongo.INPUT_COLLECTIONS)
    do_set(conn, "manual", salary())
    do_set(conn, "manual", salary("2026-04"))
    assert month_of(conn) == ["2026-04"]
    remove(conn, "manual", "m1")
    assert month_of(conn) == [] and listed(conn) == []
    assert dump(conn, *mongo.INPUT_COLLECTIONS) == before
    undo(conn, 3)
    assert month_of(conn) == ["2026-04"]
    undo(conn, 2)
    assert month_of(conn) == ["2026-03"]
    assert_results_are_a_fresh_build(conn)


def test_undo_of_a_new_manual_salary_leaves_no_month_ruling(make):
    conn = make(manual_seed)
    before = dump(conn, *mongo.INPUT_COLLECTIONS)
    do_set(conn, "manual", salary())
    undo(conn, 1)
    assert dump(conn, *mongo.INPUT_COLLECTIONS) == before


@pytest.mark.parametrize("month", ["2026-13", "2026-3", "March"])
def test_a_manual_row_with_a_bad_month(make, month):
    conn = make(manual_seed)
    refused(conn, lambda: do_set(conn, "manual", salary(month)), "bad value", "budget_month")


def test_a_manual_row_with_a_month_set_without_it(make):
    conn = make(manual_seed)
    do_set(conn, "manual", salary())
    refused(conn, lambda: do_set(conn, "manual", salary(None)), "budget_month")


def test_a_new_manual_salary_without_a_month_is_refused(make):
    conn = make(manual_seed)
    refused(conn, lambda: do_set(conn, "manual", salary(None)), "budget_month is needed for income on this account")


def test_a_stored_month_left_out_keeps_its_own_message(make):
    conn = make(manual_seed)
    do_set(conn, "manual", salary())
    refused(conn, lambda: do_set(conn, "manual", salary(None)), "missing field: budget_month, one is stored")


def test_a_manual_expense_on_the_income_account_needs_no_month(make):
    conn = make(manual_seed)
    do_set(conn, "manual", manual_seed.entry(account="inc"))
    assert month_of(conn) == [] and [e["account"] for e in listed(conn)] == ["inc"]
    assert_results_are_a_fresh_build(conn)


def test_a_month_on_a_manual_expense_is_refused_by_the_build(make):
    conn = make(manual_seed)
    before = everything(conn)
    with pytest.raises(BuildRefused, match="income-account"):
        do_set(conn, "manual", manual_seed.entry(budget_month="2026-03"))
    assert everything(conn) == before


def test_the_month_kind_lists_and_replaces_the_month_of_a_manual_salary(make):
    conn = make(manual_seed)
    do_set(conn, "manual", salary())
    assert [e["budget_month"] for e in listed(conn, "month")] == ["2026-03"]
    do_set(conn, "month", {"transaction": "m1", "budget_month": "2026-04"})
    assert month_of(conn) == ["2026-04"]
    assert [e["budget_month"] for e in listed(conn)] == ["2026-04"]


def test_a_manual_row_without_a_month_lists_null(make):
    conn = make(manual_seed)
    do_set(conn, "manual", manual_seed.entry())
    assert listed(conn)[0].get("budget_month", "left out") is None


# ---------------------------------------------------------------- 5: split parts that counted-on names


def parts(n):
    return {"transaction": "e1", "parts": [{"amount": f"{10 + i}.00", "category": "misc"} for i in range(n)]}


def counted(conn, part=1):
    raw = {"transaction": "e1", "date": "2026-02-12"} | ({} if part is None else {"part": part})
    do_set(conn, "counted-on", raw)


@pytest.mark.parametrize("n", [1, 3], ids=["fewer", "more"])
def test_set_of_a_split_that_changes_the_number_of_parts_under_counted_on(make, n):
    conn = make(rulings_seed)
    do_set(conn, "split", parts(2))
    counted(conn)
    refused(conn, lambda: do_set(conn, "split", parts(n)), "counted-on")


def test_remove_of_a_split_under_counted_on(make):
    conn = make(rulings_seed)
    do_set(conn, "split", parts(2))
    counted(conn)
    refused(conn, lambda: remove(conn, "split", "e1"), "counted-on")


def test_undo_to_another_number_of_parts_under_counted_on(make):
    conn = make(rulings_seed)
    do_set(conn, "split", parts(2))
    do_set(conn, "split", parts(3))
    counted(conn)
    refused(conn, lambda: undo(conn, 2), "counted-on")


def test_undo_of_the_first_split_under_counted_on(make):
    conn = make(rulings_seed)
    do_set(conn, "split", parts(2))
    counted(conn)
    refused(conn, lambda: undo(conn, 1), "counted-on")


def test_control_the_same_number_of_parts_under_counted_on(make):
    conn = make(rulings_seed)
    do_set(conn, "split", parts(2))
    counted(conn)
    other = parts(2)
    other["parts"][0]["amount"] = "33.00"
    do_set(conn, "split", other)
    undo(conn, 3)
    assert_results_are_a_fresh_build(conn)


def test_control_another_split_under_counted_on(make):
    conn = make(rulings_seed)
    do_set(conn, "split", {**parts(2), "transaction": "e2"})
    do_set(conn, "counted-on", {"transaction": "e2", "date": "2026-02-12", "part": 1})
    do_set(conn, "split", parts(2))
    do_set(conn, "split", parts(3))
    assert_results_are_a_fresh_build(conn)


def test_control_counted_on_on_the_whole_row(make):
    """A split row has no whole row to count, so the build refuses the split itself; we add no refusal."""
    conn = make(rulings_seed)
    counted(conn, part=None)
    before = everything(conn)
    with pytest.raises(BuildRefused, match="not on a counted row"):
        do_set(conn, "split", parts(2))
    assert everything(conn) == before


# ---------------------------------------------------------------- 6: an amount has at most 12 digits before the point


def _rule_amount(key, value):
    return inputs_seed.a_rule("r-big", "categorize", {key: value}, {"category": "misc"}, priority=5)


# name -> seed, kind, the named field, the entry with the given amount
MONEY = {
    "rule-amount_lt": (inputs_seed, "rule", "amount_lt", lambda v: _rule_amount("amount_lt", v)),
    "rule-amount_gte": (inputs_seed, "rule", "amount_gte", lambda v: _rule_amount("amount_gte", v)),
    "split": (rulings_seed, "split", "amount", lambda v: {
        "transaction": "e1", "parts": [{"amount": v, "category": "misc"}]}),
    "person": (inputs_seed, "person", "opening_balance", lambda v: {"name": "Bob", "opening_balance": v}),
    "account-step": (inputs_seed, "account", "fx_income_floor_step", lambda v: inputs_seed.an_account(
        "new1", fx_income_floor_step=v)),
    "account-cash": (inputs_seed, "account", "cash_opening", lambda v: {
        **inputs_seed.cash_account(), "cash_opening": v}),
    "manual": (manual_seed, "manual", "amount", lambda v: manual_seed.entry(amount=v)),
}


@pytest.mark.parametrize("name", MONEY)
def test_an_amount_with_13_digits_before_the_point(make, name):
    module, kind, field, raw = MONEY[name]
    conn = make(module)
    refused(conn, lambda: do_set(conn, kind, raw("1000000000000.00")), field)


@pytest.mark.parametrize("name", MONEY)
def test_control_an_amount_with_12_digits_passes_the_check(make, name):
    module, kind, field, raw = MONEY[name]
    conn = make(module)
    propose = entries.to_set(conn, kind, raw("999999999999.99"))
    try:
        preview(conn, propose, today=TODAY)
    except (BuildRefused, StoreRefused):
        pass  # the build or the store may refuse the number, the check of the field may not
