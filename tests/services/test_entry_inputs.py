"""Entries of rule, person, account and owner.

Synthetic data only. Owner o has the budget, owner p has not. Salaries pay1 and pay2 on the account inc start the cycles
2026-01 and 2026-02. The rows of February on acc1 are one for each kind of rule, a cash withdrawal (atm) and a leg to
the partner, whose income gift is on p's account pacc. x1 is the only row of the account extra, spare has none. alice is
a debt account, fund an investment account. The import's rules put shop (priority 10, ordinal 0) and Cafe (ordinal 1)
into food.
"""

import dataclasses
import re
from datetime import datetime

import pytest
from bson.decimal128 import Decimal128

from moneyflow.core.model import BuildRefused
from moneyflow.core.names import NoSuchName
from moneyflow.services import entries
from moneyflow.services.change import Preview, change, preview
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import (
    account, attribute_ruling, debt_account, exclude_ruling, investment_account, owner, rule, tx,
)
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build, dump
from tests.services.test_entries import ledger_effect
from tests.settings_helpers import in_currency, put_settings
from tests.store_rows import insert_row

COLLECTIONS = (*mongo.COLLECTIONS, "entry_changes")
OLD = datetime(2020, 1, 2, 3, 4, 5, 6000)
KINDS = ("rule", "person", "account", "owner")
STORED_IN = {"rule": "rules", "person": "accounts", "account": "accounts", "owner": "owners"}
KEY = {"rule": "id", "person": "name", "account": "id", "owner": "id"}


def seed(conn):
    def on_card(id, amount, description, day, **more):
        return tx(id, amount=amount, description=description, day=day, month=2, **more)

    salaries = tuple(
        tx(f"pay{month}", account_id="inc", amount="5000.00", description="salary", direction="income", day=1,
           month=month)
        for month in (1, 2))
    rows = (
        dataclasses.replace(on_card("e1", "100.00", "shop", 10), mcc=5411),
        on_card("e2", "50.00", "Cafe", 11),
        dataclasses.replace(on_card("atm", "300.00", "cash machine", 14), mcc=6011),
        on_card("draw", "150.00", "Store", 5, direction="income"),
        on_card("rep", "200.00", "Repay Store", 13),
        on_card("back", "30.00", "Bob pays back", 12, direction="income"),
        on_card("cancel", "40.00", "Cancel. Cafe", 15, direction="income"),
        on_card("invest", "60.00", "Deposit return", 16, direction="income"),
        on_card("leg", "70.00", "to partner", 18),
        on_card("gift", "70.00", "from orig", 18, direction="income", account_id="pacc"),
        on_card("x1", "20.00", "odd thing", 17, account_id="extra"),
    )
    rulings = (
        *(attribute_ruling(f"pay{month}", f"2026-{month:02}") for month in (1, 2)),
        exclude_ruling("exclude:credit-drawdown:draw", "draw", "credit-drawdown"),
    )
    base = (
        rule("r-shop", 10, 0, "food", description_contains="shop"),
        rule("r-cafe", 10, 1, "food", description_contains="Cafe"),
    )
    store.replace_imported(
        conn,
        owners=(owner(counterparty_strings=("orig",)), owner("p", budget=False)),
        accounts=(
            account("acc1"), account("inc", role="income"), account("extra"), account("spare"),
            dataclasses.replace(account("pacc"), owner="p"),
            debt_account("alice", "alice", "500.00"), investment_account("fund", "Fund", "10.00"),
        ),
        transactions=salaries + rows,
        rules=tuple(dataclasses.replace(r, created_by="import") for r in base),
        rulings=tuple(dataclasses.replace(r, created_by="import") for r in rulings),
        categories=("Credit", "Debts", "Income", "food", "misc"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)
    store.add_subcategory(conn, "food", "cafe")
    store.add_subcategory(conn, "misc", "fee")


@pytest.fixture
def conn(store_conn):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


# ---------------------------------------------------------------- the entries


def a_rule(id, kind, match, result, priority=0, ordinal=0, active=True, note=None):
    return {
        "id": id, "kind": kind, "priority": priority, "ordinal": ordinal, "match": match, "result": result,
        "active": active, "note": note,
    }


def an_account(id, **changes):
    return {
        "id": id, "name": id, "currency": "UAH", "owner": "o", "role": "main", "include": True, "pull": "never",
        "token_env": None, "kind": "bank", "fx_income_floor_step": "5.00", "cash_from": None, "cash_opening": None,
        **changes,
    }


def cash_account():
    return an_account("wallet", kind="cash", cash_from="2026-02-01", cash_opening="100.00")


CATEGORIZE = a_rule(
    "r-new", "categorize", {"description_contains": "shop"}, {"category": "misc", "subcategory": "fee"}, priority=5)
# name -> kind, the JSON of set
CASES = {
    "categorize": ("rule", CATEGORIZE),
    "categorize-all-keys": ("rule", a_rule(
        "r-keys", "categorize",
        {"mcc": 5411, "account": "acc1", "direction": "expense", "amount_lt": "200.00", "amount_gte": "10"},
        {"category": "misc"}, priority=5)),
    "exclude": ("rule", a_rule(
        "import-exclude-cashback-roundup-1", "exclude", {"description_contains": "Cafe"},
        {"reason": "cashback-roundup"}, ordinal=1)),
    "exclude-paired": ("rule", a_rule(
        "import-exclude-miles-to-charity-1", "exclude", {"description_contains": "Miles", "direction": "income"},
        {"reason": "miles-to-charity", "paired": True})),
    "person_return": ("rule", a_rule(
        "alice-return", "person_return", {"description_equals": "Bob pays back"},
        {"person": "alice", "category": "food"})),
    "credit_repayment": ("rule", a_rule(
        "import-credit-repayment", "credit_repayment", {"description_prefix": "Repay "}, {})),
    "cancellation": ("rule", a_rule(
        "import-cancellation", "cancellation", {"description_prefix": "Cancel. "}, {})),
    "investment_withdrawal": ("rule", a_rule(
        "import-investment-withdrawal", "investment_withdrawal",
        {"description_contains": "Deposit", "direction": "income"}, {})),
    "person": ("person", {"name": "Bob", "opening_balance": "500.00", "note": "till spring"}),
    "person-nothing-owed": ("person", {"name": "Carol", "opening_balance": "0.00", "note": None}),
    "account-bank": ("account", an_account("new1", name="New one", currency="USD", include=False)),
    "account-cash": ("account", cash_account()),
    "owner": ("owner", {"id": "q", "display": "Q", "counterparty_strings": ["to q", "Q."], "budget": False}),
}
# a second valid entry under the same key
OTHER = {
    **{name: {**raw, "priority": 7, "note": "second"} for name, (kind, raw) in CASES.items() if kind == "rule"},
    "person": {"name": "Bob", "opening_balance": "20.00", "note": None},
    "person-nothing-owed": {"name": "Carol", "opening_balance": "1.00", "note": None},
    "account-bank": an_account("new1", name="Renamed", owner="p", pull="always", token_env="NEW_TOKEN"),
    "account-cash": {**cash_account(), "cash_opening": "7.00"},
    "owner": {"id": "q", "display": "Q two", "counterparty_strings": [], "budget": False},
}


def key_of(kind, raw):
    return raw[KEY[kind]]


def everything(conn):
    return dump(conn, *COLLECTIONS)


def stored(conn, kind, key):
    return conn.db[STORED_IN[kind]].find_one({"_id": key})


def bare(doc):
    """Without who and when; an empty note on a rule counts as none."""
    dropped = ("created_by", "created_at")
    return {k: v for k, v in doc.items() if k not in dropped and not (k == "note" and v is None and "match" in doc)}


def do_set(conn, kind, raw):
    return change(conn, entries.to_set(conn, kind, raw), today=TODAY)


def set_(conn, kind, raw):
    result = do_set(conn, kind, raw)
    assert stored(conn, kind, key_of(kind, raw)) is not None, "not stored"
    return result


def remove(conn, kind, key):
    return change(conn, entries.to_remove(conn, kind, key), today=TODAY)


def undo(conn, number):
    return change(conn, entries.to_undo(conn, number), today=TODAY)


def listed(conn, kind, key):
    return [e for e in entries.listing(conn, kind) if e[KEY[kind]] == key]


def no_nulls(entry):
    """A rule's result may show an empty optional field as null or leave it out."""
    if "result" not in entry:
        return entry
    return {**entry, "result": {k: v for k, v in entry["result"].items() if v is not None}}


def full(kind, raw):
    """What listing gives for this JSON; only rules store who made them."""
    return no_nulls({**raw, "created_by": "operator"} if kind == "rule" else dict(raw))


def assert_listed(conn, kind, raw):
    assert [no_nulls(e) for e in listed(conn, kind, key_of(kind, raw))] == [full(kind, raw)]


def age(conn, kind, key):
    """Give a stored rule a creation time that no new one has; accounts and owners store none."""
    if kind == "rule":
        conn.db.rules.update_one({"_id": key}, {"$set": {"created_at": OLD}})
    return stored(conn, kind, key)


# ---------------------------------------------------------------- the stored documents


def a_document(id, **fields):
    return {"_id": id, "id": id, **fields}


def a_rule_document(id, kind, match, result, priority=0, ordinal=0):
    return a_document(id, kind=kind, priority=priority, ordinal=ordinal, match=match, result=result, active=True)


def an_account_document(id, **changes):
    return a_document(id, **{
        "name": id, "currency": "UAH", "owner": "o", "role": "main", "include": True, "cash_from": None,
        "fx_income_floor_step": Decimal128("5.00"), "cash_opening": None, "kind": "bank", "opening_balance": None,
        "note": None, "pull": "never", "token_env": None, **changes,
    })


def a_person_document(name, opening, note):
    return an_account_document(
        name, role="debt", include=False, fx_income_floor_step=Decimal128("1.00"), kind="debt",
        opening_balance=Decimal128(opening), note=note)


# the documents without who and when (see `bare`)
DOCUMENTS = {
    "categorize": a_rule_document(
        "r-new", "categorize", {"description_contains": "shop"}, {"category": "misc", "subcategory": "fee"}, priority=5),
    "categorize-all-keys": a_rule_document(
        "r-keys", "categorize",
        {"mcc": 5411, "account": "acc1", "direction": "expense", "amount_lt": "200.00", "amount_gte": "10"},
        {"category": "misc", "subcategory": None}, priority=5),
    "exclude": a_rule_document(
        "import-exclude-cashback-roundup-1", "exclude", {"description_contains": "Cafe"},
        {"reason": "cashback-roundup"}, ordinal=1),
    "exclude-paired": a_rule_document(
        "import-exclude-miles-to-charity-1", "exclude", {"description_contains": "Miles", "direction": "income"},
        {"reason": "miles-to-charity", "paired": True}),
    "person_return": a_rule_document(
        "alice-return", "person_return", {"description_equals": "Bob pays back"},
        {"person": "alice", "category": "food"}),
    "credit_repayment": a_rule_document(
        "import-credit-repayment", "credit_repayment", {"description_prefix": "Repay "}, {}),
    "cancellation": a_rule_document("import-cancellation", "cancellation", {"description_prefix": "Cancel. "}, {}),
    "investment_withdrawal": a_rule_document(
        "import-investment-withdrawal", "investment_withdrawal",
        {"description_contains": "Deposit", "direction": "income"}, {}),
    "person": a_person_document("Bob", "500.00", "till spring"),
    "person-nothing-owed": a_person_document("Carol", "0.00", None),
    "account-bank": an_account_document("new1", name="New one", currency="USD", include=False),
    "account-cash": an_account_document(
        "wallet", kind="cash", cash_from=datetime(2026, 2, 1), cash_opening=Decimal128("100.00")),
    "owner": a_document("q", display="Q", counterparty_strings=["to q", "Q."], budget=False),
}


@pytest.mark.parametrize("name", CASES)
def test_set_stores_the_document(conn, name):
    kind, raw = CASES[name]

    set_(conn, kind, raw)

    doc = stored(conn, kind, key_of(kind, raw))
    assert bare(doc) == DOCUMENTS[name]
    if kind == "rule":
        assert doc["created_by"] == "operator" and isinstance(doc["created_at"], datetime)
    else:
        assert "created_by" not in doc and "created_at" not in doc


# ---------------------------------------------------------------- list, replace, remove, undo


@pytest.mark.parametrize("name", CASES)
def test_listing_gives_back_what_set_takes(conn, name):
    kind, raw = CASES[name]
    set_(conn, kind, raw)
    assert_listed(conn, kind, raw)
    found = listed(conn, kind, key_of(kind, raw))
    set_(conn, kind, {k: v for k, v in found[0].items() if k != "created_by"})
    assert listed(conn, kind, key_of(kind, raw)) == found


IMPORTED = {
    "rule": {**a_rule("r-shop", "categorize", {"description_contains": "shop"}, {"category": "food"}, priority=10),
             "created_by": "import"},
    "person": {"name": "alice", "opening_balance": "500.00", "note": None},
    "account": an_account("spare"),
    "owner": {"id": "o", "display": "o", "counterparty_strings": ["orig"], "budget": True},
}


@pytest.mark.parametrize("kind", KINDS)
def test_what_the_import_stored_is_listed_and_can_be_set_again(conn, kind):
    raw = IMPORTED[kind]
    key = key_of(kind, raw)
    found = listed(conn, kind, key)
    assert [no_nulls(e) for e in found] == [no_nulls(raw)]
    do_set(conn, kind, {k: v for k, v in found[0].items() if k != "created_by"})
    assert_listed(conn, kind, {k: v for k, v in raw.items() if k != "created_by"})
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("name", CASES)
def test_set_over_an_entry_replaces_it_and_undo_goes_both_ways(conn, name):
    kind, raw = CASES[name]
    key = key_of(kind, raw)
    set_(conn, kind, raw)
    first = age(conn, kind, key)
    set_(conn, kind, OTHER[name])
    second = stored(conn, kind, key)
    assert_listed(conn, kind, OTHER[name])
    assert bare(second) != bare(first)
    undo(conn, 2)
    assert stored(conn, kind, key) == first
    undo(conn, 3)
    assert stored(conn, kind, key) == second
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("name", CASES)
def test_remove_and_its_undo(conn, name):
    kind, raw = CASES[name]
    key = key_of(kind, raw)
    set_(conn, kind, raw)
    doc = age(conn, kind, key)
    result = remove(conn, kind, key)
    assert (result.key, result.after) == (key, ())
    assert stored(conn, kind, key) is None
    assert_results_are_a_fresh_build(conn)
    undo(conn, 2)
    assert stored(conn, kind, key) == doc
    undo(conn, 3)
    assert stored(conn, kind, key) is None
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- the ledger shows the entry


def row(conn, transaction_id, part=0):
    return conn.db.ledger_entries.find_one({"transaction_id": transaction_id, "part": part}) or {}


def shows(conn, transaction_id, *fields, part=0):
    found = row(conn, transaction_id, part)
    return tuple(found.get(f) for f in fields)


EFFECTS = {
    "categorize": lambda c: shows(c, "e1", "category", "subcategory", "decided_by")
    == ("misc", "fee", "rule:r-new"),
    "categorize-all-keys": lambda c: shows(c, "e1", "category", "decided_by") == ("misc", "rule:r-keys"),
    "exclude": lambda c: shows(c, "e2", "status", "reason") == ("excluded", "cashback-roundup"),
    "person_return": lambda c: shows(c, "back", "direction", "category") == ("reimbursement", "food"),
    "credit_repayment": lambda c: (shows(c, "rep", "status", "reason"), shows(c, "rep", "category", part=1))
    == (("excluded", "credit-principal"), ("Credit",)),
    "cancellation": lambda c: shows(c, "cancel", "direction", "category") == ("reimbursement", "food"),
    "investment_withdrawal": lambda c: shows(c, "invest", "direction") == ("reimbursement",),
    "account-cash": lambda c: shows(c, "atm", "status", "reason") == ("excluded", "cash-withdrawal"),
}


@pytest.mark.parametrize("name", EFFECTS)
def test_the_ledger_after_set_is_a_fresh_build_with_the_effect(conn, name):
    kind, raw = CASES[name]
    assert not EFFECTS[name](conn), "the seed already shows the effect"
    set_(conn, kind, raw)
    assert EFFECTS[name](conn)
    assert_results_are_a_fresh_build(conn)


def test_a_higher_priority_number_does_not_win(conn):
    set_(conn, "rule", {**CATEGORIZE, "priority": 20})
    assert shows(conn, "e1", "category", "decided_by") == ("food", "rule:r-shop")
    set_(conn, "rule", CATEGORIZE)
    assert shows(conn, "e1", "category", "decided_by") == ("misc", "rule:r-new")


def test_a_new_person_can_have_a_debt(conn):
    debt = {"transaction": "e2", "person": "Bob", "kind": "lent"}
    with pytest.raises(entries.EntryRefused, match="person"):
        do_set(conn, "debt", debt)
    set_(conn, "person", CASES["person"][1])
    do_set(conn, "debt", debt)
    assert shows(conn, "e2", "category") == ("Debts",)
    assert_results_are_a_fresh_build(conn)


def test_the_strings_of_an_owner_pair_a_transfer(conn):
    assert shows(conn, "leg", "status") == ("unresolved",)
    do_set(conn, "owner", {"id": "p", "display": "p", "counterparty_strings": ["partner"], "budget": False})
    assert shows(conn, "leg", "status", "reason") == ("excluded", "cross-owner-transfer")
    assert shows(conn, "gift", "reason") == ("cross-owner-transfer",)
    assert_results_are_a_fresh_build(conn)


def test_an_account_that_is_not_included_drops_its_rows(conn):
    do_set(conn, "account", an_account("extra", include=False))
    assert shows(conn, "x1", "status", "reason") == ("excluded", "account-not-included")
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- the ordinal


def without_ordinal(raw):
    return {k: v for k, v in raw.items() if k != "ordinal"}


def test_a_new_rule_without_an_ordinal_is_last_of_its_priority(conn):
    """An inactive rule counts, a rule of another priority does not."""
    for id, priority, ordinal, active in (("z-off", 10, 7, False), ("z-other", 11, 90, True)):
        insert_row(conn, "rules", {
            **a_rule(id, "categorize", {"description_contains": "nothing"}, {"category": "food"}, priority, ordinal,
                     active), "created_by": "import", "created_at": OLD})
    set_(conn, "rule", without_ordinal({**CATEGORIZE, "priority": 10}))
    assert stored(conn, "rule", "r-new")["ordinal"] == 8


def test_the_first_rule_of_a_priority_gets_ordinal_zero(conn):
    set_(conn, "rule", without_ordinal(CATEGORIZE))
    assert stored(conn, "rule", "r-new")["ordinal"] == 0


def test_replacing_a_rule_without_an_ordinal_keeps_its_own(conn):
    set_(conn, "rule", {**CATEGORIZE, "priority": 10, "ordinal": 0})
    set_(conn, "rule", without_ordinal({**CATEGORIZE, "priority": 10, "note": "again"}))
    assert (stored(conn, "rule", "r-new")["ordinal"], stored(conn, "rule", "r-new")["note"]) == (0, "again")


@pytest.mark.parametrize(("priority", "last"), [(11, 5), (12, 0)], ids=["used-priority", "empty-priority"])
def test_a_rule_moved_without_an_ordinal_is_last_of_its_new_priority(conn, priority, last):
    insert_row(conn, "rules", {
        **a_rule("z-other", "categorize", {"description_contains": "nothing"}, {"category": "food"}, 11, 4),
        "created_by": "import", "created_at": OLD})
    set_(conn, "rule", {**CATEGORIZE, "priority": 10, "ordinal": 9})
    set_(conn, "rule", without_ordinal({**CATEGORIZE, "priority": priority}))
    doc = stored(conn, "rule", "r-new")
    assert (doc["priority"], doc["ordinal"]) == (priority, last)


# ---------------------------------------------------------------- paired


def cafe_exclude(**result):
    return a_rule(
        "r-paired", "exclude", {"description_contains": "Cafe"}, {"reason": "cashback-roundup", **result})


def test_paired_false_is_stored_and_excludes_without_a_partner(conn):
    set_(conn, "rule", cafe_exclude(paired=False))
    assert stored(conn, "rule", "r-paired")["result"] == {"reason": "cashback-roundup", "paired": False}
    assert shows(conn, "e2", "status", "reason") == ("excluded", "cashback-roundup")
    assert listed(conn, "rule", "r-paired")[0]["result"]["paired"] is False
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("result", [{}, {"paired": None}], ids=["left-out", "null"])
def test_an_absent_paired_is_not_stored(conn, result):
    set_(conn, "rule", cafe_exclude(**result))
    assert stored(conn, "rule", "r-paired")["result"] == {"reason": "cashback-roundup"}


# ---------------------------------------------------------------- an inactive rule


def ledger(conn):
    return dump(conn, "ledger_entries")["ledger_entries"]


def test_an_inactive_rule_is_stored_and_listed_and_has_no_effect(conn):
    off = {**CATEGORIZE, "active": False}
    before = ledger(conn)
    assert preview(conn, entries.to_set(conn, "rule", CATEGORIZE), today=TODAY) != Preview(0, ())
    assert preview(conn, entries.to_set(conn, "rule", off), today=TODAY) == Preview(0, ())
    set_(conn, "rule", off)
    assert stored(conn, "rule", "r-new")["active"] is False
    assert ledger(conn) == before
    assert_listed(conn, "rule", off)
    assert preview(conn, entries.to_remove(conn, "rule", "r-new"), today=TODAY) == Preview(0, ())
    remove(conn, "rule", "r-new")
    assert stored(conn, "rule", "r-new") is None
    undo(conn, 2)
    assert stored(conn, "rule", "r-new")["active"] is False
    assert ledger(conn) == before


def test_a_rule_set_active_over_inactive_and_back(conn):
    before = ledger(conn)
    set_(conn, "rule", {**CATEGORIZE, "active": False})
    set_(conn, "rule", CATEGORIZE)
    assert EFFECTS["categorize"](conn)
    assert_results_are_a_fresh_build(conn)
    set_(conn, "rule", {**CATEGORIZE, "active": False})
    assert ledger(conn) == before
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- the order in a preview


@pytest.mark.parametrize(("priority", "ordinal"), [(5, 3), (10, 0)], ids=["priority", "tie-by-id"])
def test_a_preview_orders_the_rules_as_the_save_does(conn, priority, ordinal):
    """Both rules match e1; r-new sorts before r-shop by priority, or by id when the numbers are equal."""
    raw = {**CATEGORIZE, "priority": priority, "ordinal": ordinal}
    before = everything(conn)
    previewed = preview(conn, entries.to_set(conn, "rule", raw), today=TODAY)
    assert everything(conn) == before
    set_(conn, "rule", raw)
    assert previewed == ledger_effect(before, everything(conn)) == Preview(1, ("2026-02",))
    assert shows(conn, "e1", "decided_by") == ("rule:r-new",)


# ---------------------------------------------------------------- bad input


def assert_refused(conn, kind, raw, words, errors=(entries.EntryRefused,)):
    before = everything(conn)
    with pytest.raises(errors) as refused:
        do_set(conn, kind, raw)
    for word in words:
        assert re.search(rf"\b{word}\b", str(refused.value)), f"{word} is not in: {refused.value}"
    assert everything(conn) == before
    return str(refused.value)


GOOD = {
    "rule": CATEGORIZE, "person": CASES["person"][1], "account": CASES["account-bank"][1], "owner": CASES["owner"][1],
}
REQUIRED = {
    "rule": ("id", "kind", "priority", "match", "result", "active"),
    "person": ("name", "opening_balance"),
    "account": ("id", "name", "currency", "owner", "role", "include", "pull", "kind", "fx_income_floor_step"),
    "owner": ("id", "display", "counterparty_strings", "budget"),
}
WRONG_TYPE = {
    "rule": [("id", 5), ("kind", 5), ("priority", "5"), ("priority", True), ("priority", 5.0), ("ordinal", "1"),
             ("ordinal", True), ("match", []), ("result", "misc"), ("active", 1), ("active", "yes"), ("note", 5)],
    "person": [("name", 5), ("opening_balance", 500), ("opening_balance", 12.5), ("note", 5)],
    "account": [("id", 5), ("name", 5), ("currency", 5), ("owner", 5), ("role", 5), ("include", 1), ("pull", 5),
                ("token_env", 5), ("kind", 5), ("fx_income_floor_step", 5), ("cash_from", 20260201),
                ("cash_opening", 100)],
    "owner": [("id", 5), ("display", 5), ("counterparty_strings", "to q"), ("counterparty_strings", ["a", 5]),
              ("budget", 1)],
}


@pytest.mark.parametrize("kind", KINDS)
def test_an_unknown_field_is_refused(conn, kind):
    assert_refused(conn, kind, {**GOOD[kind], "colour": "red"}, ["colour"])


@pytest.mark.parametrize(("kind", "field"), [(k, f) for k in KINDS for f in REQUIRED[k]])
def test_a_missing_field_is_refused(conn, kind, field):
    assert_refused(conn, kind, {k: v for k, v in GOOD[kind].items() if k != field}, [field])


@pytest.mark.parametrize(("kind", "field", "value"), [(k, f, v) for k in KINDS for f, v in WRONG_TYPE[k]])
def test_a_wrong_type_is_refused(conn, kind, field, value):
    assert_refused(conn, kind, {**GOOD[kind], field: value}, [field])


@pytest.mark.parametrize("kind", KINDS)
def test_an_entry_that_is_not_an_object_is_refused(conn, kind):
    assert_refused(conn, kind, ["x"], ["object"])


@pytest.mark.parametrize(("kind", "field", "value"), [
    ("rule", "kind", "rename"),
    ("account", "pull", "daily"),
    ("account", "kind", "debt"),
    ("account", "kind", "investment"),
    ("account", "kind", "wallet"),
    ("account", "owner", "nobody"),
    *(("account", "fx_income_floor_step", money) for money in ("0", "-5", "1.234", "NaN", "five")),
    *(("person", "opening_balance", money) for money in ("-1.00", "1.234", "NaN", "Infinity", "ten")),
])
def test_a_bad_value_is_refused(conn, kind, field, value):
    assert_refused(conn, kind, {**GOOD[kind], field: value}, [field])


@pytest.mark.parametrize(("field", "value"), [
    ("cash_opening", "ten"), ("cash_opening", "1.234"), ("cash_from", "2026-02-30"), ("cash_from", "20260201"),
])
def test_a_bad_cash_field_is_refused(conn, field, value):
    assert_refused(conn, "account", {**cash_account(), field: value}, [field])


CASH_FIELDS = ("cash_from", "cash_opening")


@pytest.mark.parametrize("field", CASH_FIELDS)
@pytest.mark.parametrize("absent", [True, False], ids=["left-out", "null"])
def test_a_cash_account_needs_its_start_and_opening(conn, field, absent):
    raw = {k: v for k, v in cash_account().items() if not (absent and k == field)}
    if not absent:
        raw[field] = None
    assert_refused(conn, "account", raw, [field])


@pytest.mark.parametrize(("field", "value"), [("cash_from", "2026-02-01"), ("cash_opening", "100.00")])
def test_a_bank_account_has_no_cash_field(conn, field, value):
    assert_refused(conn, "account", an_account("new1", **{field: value}), [field])


def test_a_second_cash_account_is_refused_by_the_build(conn):
    set_(conn, "account", cash_account())
    before = everything(conn)
    with pytest.raises(BuildRefused, match="more than one cash account"):
        do_set(conn, "account", {**cash_account(), "id": "wallet2"})
    assert everything(conn) == before


@pytest.mark.parametrize("currency", ["uah", "US", "USDT", "U1H", ""])
def test_a_currency_is_three_capital_letters(conn, currency):
    assert_refused(conn, "account", an_account("new1", currency=currency), ["currency"])


def test_a_token_env_left_out_is_stored_as_null(conn):
    set_(conn, "account", {k: v for k, v in an_account("new1").items() if k != "token_env"})
    doc = stored(conn, "account", "new1")
    assert "token_env" in doc and doc["token_env"] is None


def test_a_pulled_account_needs_its_token_env(conn):
    raw = {k: v for k, v in an_account("new1", pull="always").items() if k != "token_env"}
    said = assert_refused(conn, "account", raw, [], (entries.EntryRefused, StoreRefused))
    assert "token_env" in said


@pytest.mark.parametrize("match", [
    {}, {"colour": "red"}, {"description_contains": "shop", "colour": "red"},
    {"description_contains": 5}, {"description_prefix": None}, {"description_equals": ["x"]},
    {"mcc": "5411"}, {"mcc": True}, {"account": 5}, {"direction": "out"}, {"direction": 5},
    {"amount_lt": 200}, {"amount_lt": "ten"}, {"amount_gte": 10.5}, {"amount_gte": "NaN"},
], ids=str)
def test_a_bad_match_is_refused(conn, match):
    assert_refused(conn, "rule", {**CATEGORIZE, "match": match}, ["match"])


@pytest.mark.parametrize(("kind", "result"), [
    ("categorize", {}),
    ("categorize", {"category": "misc", "reason": "x"}),
    ("categorize", {"category": 5}),
    ("categorize", {"category": "misc", "subcategory": 5}),
    ("exclude", {}),
    ("exclude", {"category": "misc"}),
    ("exclude", {"reason": 5}),
    ("exclude", {"reason": "x", "paired": "yes"}),
    ("person_return", {"category": "food"}),
    ("person_return", {"person": "alice"}),
    ("person_return", {"person": "alice", "category": "food", "subcategory": "cafe"}),
    ("credit_repayment", {"category": "food"}),
    ("cancellation", {"reason": "x"}),
    ("investment_withdrawal", {"person": "alice"}),
])
def test_a_result_of_another_shape_is_refused(conn, kind, result):
    assert_refused(conn, "rule", {**CATEGORIZE, "kind": kind, "result": result}, ["result"])


@pytest.mark.parametrize(("kind", "result", "word"), [
    ("categorize", {"category": "nothing"}, "category"),
    ("categorize", {"category": "misc", "subcategory": "cafe"}, "subcategory"),
    ("person_return", {"person": "alice", "category": "nothing"}, "category"),
])
def test_an_unknown_name_in_a_result_is_refused(conn, kind, result, word):
    """The match hits no row, so the build alone would accept the rule."""
    raw = {**CATEGORIZE, "kind": kind, "match": {"description_equals": "no such row"}, "result": result}
    assert_refused(conn, "rule", raw, [word], (entries.EntryRefused, NoSuchName))


@pytest.mark.parametrize(("kind", "raw"), [
    ("rule", {**CATEGORIZE, "match": {"description_contains": "SECRETTEXT", "colour": "red"}}),
    ("rule", {**CATEGORIZE, "match": {"amount_lt": 987654}, "note": "SECRETTEXT"}),
    ("rule", {**CATEGORIZE, "match": {"description_contains": ["SECRETTEXT"]}}),
    ("person", {"name": "Bob", "opening_balance": "987654.321", "note": "SECRETTEXT"}),
    ("account", {**cash_account(), "cash_opening": "987654.321", "name": "SECRETTEXT"}),
    ("owner", {**CASES["owner"][1], "counterparty_strings": ["SECRETTEXT", 987654]}),
], ids=["match-key", "match-amount", "match-text", "person", "account", "owner"])
def test_a_refusal_never_shows_an_amount_or_a_description(conn, kind, raw):
    said = assert_refused(conn, kind, raw, [])
    assert "SECRETTEXT" not in said and "987654" not in said


@pytest.mark.parametrize(("changes", "word"), [
    ({"kind": "person_return", "result": {"person": "nobody", "category": "food"},
      "match": {"description_equals": "no such row"}}, "person"),
    ({"match": {"account": "nobody"}}, "account"),
], ids=["person", "account"])
def test_a_rule_that_names_what_does_not_exist_is_refused(conn, changes, word):
    assert_refused(conn, "rule", {**CATEGORIZE, **changes}, [word])


# ---------------------------------------------------------------- accounts


def keys(conn, kind):
    return {e[KEY[kind]] for e in entries.listing(conn, kind)}


def test_account_lists_bank_and_cash_and_person_lists_debt(conn):
    set_(conn, "account", cash_account())
    assert keys(conn, "account") == {"acc1", "inc", "extra", "spare", "pacc", "wallet"}
    assert keys(conn, "person") == {"alice"}


@pytest.mark.parametrize("id", ["alice", "fund"])
def test_a_debt_or_investment_account_is_not_set_by_account(conn, id):
    assert_refused(conn, "account", an_account(id), ["id"])


@pytest.mark.parametrize("name", ["acc1", "fund"])
def test_a_person_cannot_take_the_id_of_another_account(conn, name):
    assert_refused(conn, "person", {"name": name, "opening_balance": "1.00"}, ["name"])


@pytest.mark.parametrize(("kind", "key"), [
    ("account", "alice"), ("account", "fund"), ("person", "acc1"), ("person", "fund"),
    ("rule", "nobody"), ("person", "nobody"), ("account", "nobody"), ("owner", "nobody"),
])
def test_remove_of_what_the_kind_does_not_hold_is_refused(conn, kind, key):
    assert keys(conn, kind), "the kind lists nothing"
    before = everything(conn)
    with pytest.raises(entries.EntryRefused):
        remove(conn, kind, key)
    assert everything(conn) == before


@pytest.mark.parametrize("id", ["extra", "acc1", "inc"])
def test_an_account_with_transactions_is_not_removed(conn, id):
    assert id in keys(conn, "account")
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, BuildRefused, StoreRefused)):
        remove(conn, "account", id)
    assert everything(conn) == before


@pytest.mark.parametrize(("field", "value", "errors"), [
    ("currency", "USD", (entries.EntryRefused, BuildRefused)),
    ("owner", "p", (entries.EntryRefused,)),
])
def test_currency_and_owner_of_a_used_account_are_fixed(conn, field, value, errors):
    assert_refused(conn, "account", an_account("extra", **{field: value}), [field], errors)


def test_an_unused_account_can_change_them_and_be_removed(conn):
    set_(conn, "account", an_account("spare", currency="USD", owner="p"))
    assert (stored(conn, "account", "spare")["currency"], stored(conn, "account", "spare")["owner"]) == ("USD", "p")
    remove(conn, "account", "spare")
    assert stored(conn, "account", "spare") is None
    assert_results_are_a_fresh_build(conn)


def test_a_used_account_can_change_its_name(conn):
    set_(conn, "account", an_account("extra", name="Other name"))
    assert stored(conn, "account", "extra")["name"] == "Other name"
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- remove of what is in use


def test_a_person_with_a_debt_is_not_removed(conn):
    do_set(conn, "debt", {"transaction": "e2", "person": "alice", "kind": "lent"})
    assert "alice" in keys(conn, "person")
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, BuildRefused)):
        remove(conn, "person", "alice")
    assert everything(conn) == before


@pytest.mark.parametrize("id", ["o", "p"])
def test_an_owner_with_accounts_is_not_removed(conn, id):
    assert id in keys(conn, "owner")
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, BuildRefused, StoreRefused)):
        remove(conn, "owner", id)
    assert everything(conn) == before


def test_a_second_budget_owner_is_refused_by_the_build_or_the_store(conn):
    before = everything(conn)
    with pytest.raises((BuildRefused, StoreRefused)):
        do_set(conn, "owner", {**CASES["owner"][1], "budget": True})
    assert everything(conn) == before


# ---------------------------------------------------------------- two holes of the other rulings


@pytest.mark.parametrize(("kind", "raw"), [
    ("split", {"transaction": "e1", "parts": [{"amount": "1.00", "category": "food", "subcategory": "bar"}]}),
    ("white-card", {"transaction": "e1", "category": "food", "subcategory": "bar"}),
    ("rule", {**CATEGORIZE, "result": {"category": "misc", "subcategory": "bar"}}),
], ids=["split", "white-card", "rule"])
def test_a_preview_of_an_unknown_subcategory_is_refused(conn, kind, raw):
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, NoSuchName), match="subcategory"):
        preview(conn, entries.to_set(conn, kind, raw), today=TODAY)
    assert everything(conn) == before


def test_counted_on_parts_are_listed_in_the_order_of_their_numbers(conn):
    do_set(conn, "split", {"transaction": "e1", "parts": [{"amount": "1.00", "category": "food"}] * 11})
    for part in (10, 2):
        do_set(conn, "counted-on", {"transaction": "e1", "part": part, "date": "2026-02-09"})
    assert [e["part"] for e in entries.listing(conn, "counted-on")] == [2, 10]


# ---------------------------------------------------------------- the base currency (MF-50/T3)

def _store_in(conn, base: str):
    """An empty store counted in `base`, with its owner and no rows."""
    store.replace_imported(
        conn, owners=(owner(),), accounts=(), transactions=(), rules=(), rulings=(),
        categories=("Debts", "Income", "Investments", "food"), fx_rates=(), category_colours={})
    put_settings(conn, in_currency(base))


@pytest.fixture
def empty(store_conn):
    store_conn.db.entry_changes.delete_many({})
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


@pytest.mark.parametrize("base, currency, said", [
    ("UAH", "EUR", "EUR can't be counted here, only UAH and USD"),
    ("EUR", "UAH", "UAH can't be counted here, only EUR"),
])
def test_an_included_account_in_a_currency_that_cannot_be_counted_is_refused(empty, base, currency, said):
    _store_in(empty, base)
    with pytest.raises(entries.EntryRefused, match=re.escape(f"bad value of field: currency, {said}")):
        set_(empty, "account", an_account("new1", currency=currency))
    assert empty.db.accounts.count_documents({}) == 0


def test_an_included_account_in_the_base_currency_is_accepted(empty):
    _store_in(empty, "EUR")
    set_(empty, "account", an_account("new1", currency="EUR"))
    assert empty.db.accounts.find_one({"_id": "new1"})["currency"] == "EUR"


@pytest.mark.parametrize("base", ["UAH", "EUR"])
def test_an_account_that_is_not_included_is_accepted_in_any_currency(empty, base):
    _store_in(empty, base)
    set_(empty, "account", an_account("new1", currency="GBP", include=False))
    assert empty.db.accounts.find_one({"_id": "new1"})["currency"] == "GBP"


@pytest.mark.parametrize("kind, raw, key", [
    ("person", {"name": "Bob", "opening_balance": "5.00", "note": None}, "Bob"),
    ("investment", {"id": "fund", "name": "Fund", "opening": "5.00", "note": None}, "fund"),
])
def test_a_person_and_an_investment_get_the_base_currency(empty, kind, raw, key):
    _store_in(empty, "EUR")
    change(empty, entries.to_set(empty, kind, raw), today=TODAY)
    assert empty.db.accounts.find_one({"_id": key})["currency"] == "EUR"
