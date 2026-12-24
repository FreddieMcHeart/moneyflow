"""Entries of the other rulings: split, debt, reimbursement, month, counted-on and exclude.

Synthetic data only. One owner; salaries pay1 and pay2 on the income account start the cycles 2026-01 and 2026-02; e1
(100.00) and e2 (50.00) are unmatched expenses and back (30.00) an unmatched income on the card; alice is a debt account
and bob does not exist. The last tests are on white-card, with the seed of test_entries.
"""

import dataclasses
import json
import re
from datetime import datetime

import pytest

from moneyflow.core.model import BuildRefused
from moneyflow.core.names import NoSuchName
from moneyflow.services import entries
from moneyflow.services.change import Preview, change, preview
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from tests.core._builders import account, attribute_ruling, debt_account, owner, tx
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build, dump
from tests.services.test_entries import seed as seed_white_card
from tests.store_rows import insert_row
from tools.import_old import read

COLLECTIONS = (*mongo.COLLECTIONS, "entry_changes")
OLD = datetime(2020, 1, 2, 3, 4, 5, 6000)
STORED_KIND = {
    "split": "split", "debt": "debt", "reimbursement": "reimbursement", "month": "attribute",
    "counted-on": "counted_on", "exclude": "exclude",
}


def part(amount="40.00", category="food", subcategory="cafe", label="lunch", date="2026-02-09"):
    return {"amount": amount, "category": category, "subcategory": subcategory, "label": label, "date": date}


# name -> kind, the JSON of set, the YAML of the old repo for the same entry
CASES = {
    "split": (
        "split",
        {"transaction": "e1", "parts": [part(), {"amount": "25.50", "category": "misc"}]},
        {"splits": {"e1": {"parts": [
            {"amount": "40.00", "category": "food", "subcategory": "cafe", "description": "lunch",
             "date": "2026-02-09"},
            {"amount": "25.50", "category": "misc"}]}}},
    ),
    "debt": (
        "debt",
        {"transaction": "e1", "person": "alice", "kind": "lent", "note": "till spring"},
        {"debts": {"e1": {"person": "alice", "kind": "lent", "note": "till spring"}}},
    ),
    "debt-no-note": (
        "debt",
        {"transaction": "back", "person": "alice", "kind": "repaid"},
        {"debts": {"back": {"person": "alice", "kind": "repaid"}}},
    ),
    "reimbursement": (
        "reimbursement",
        {"transaction": "back", "category": "food"},
        {"reimbursements": {"back": "food"}},
    ),
    "month": (
        "month",
        {"transaction": "pay2", "budget_month": "2026-03"},
        {"attribution": {"pay2": "2026-03"}},
    ),
    "counted-on": (
        "counted-on",
        {"transaction": "e1", "date": "2026-01-20"},
        {"counted_on": {"e1": "2026-01-20"}},
    ),
    "counted-on-part": (
        "counted-on",
        {"transaction": "e3", "part": 1, "date": "2026-01-20"},
        {"counted_on": {"e3": {"1": "2026-01-20"}}},
    ),
    "exclude": (
        "exclude",
        {"transaction": "e1", "reason": "internal-transfer", "note": "own money"},
        {"unpaired_internal": {"e1": "own money"}},
    ),
    "exclude-cross-owner": (
        "exclude",
        {"transaction": "e1", "reason": "cross-owner-unpaired", "note": "one side"},
        {"unpaired_transfers": {"e1": "one side"}},
    ),
}
READERS = {
    "split": read.read_split_rulings,
    "debt": read.read_debt_rulings,
    "reimbursement": read.read_reimbursement_rulings,
    "month": read.read_attribute_rulings,
    "counted-on": read.read_counted_on_rulings,
}
# a second valid entry under the same key
OTHER = {
    "split": {"transaction": "e1", "parts": [{"amount": "10.00", "category": "misc"}]},
    "debt": {"transaction": "e1", "person": "alice", "kind": "lent"},
    "debt-no-note": {"transaction": "back", "person": "alice", "kind": "repaid", "note": "half"},
    "reimbursement": {"transaction": "back", "category": "misc"},
    "month": {"transaction": "pay2", "budget_month": "2026-04"},
    "counted-on": {"transaction": "e1", "date": "2026-01-21"},
    "counted-on-part": {"transaction": "e3", "part": 1, "date": "2026-01-21"},
    "exclude": {"transaction": "e1", "reason": "credit-drawdown", "note": "bank money"},
    "exclude-cross-owner": {"transaction": "e1", "reason": "internal-transfer", "note": "own money"},
}
# the build refuses a salary with no month, so a month entry can't be removed
REMOVABLE = [name for name in CASES if not name.startswith("month")]


def seed(conn):
    salaries = tuple(
        tx(f"pay{month}", account_id="inc", amount="5000.00", direction="income", day=1, month=month)
        for month in (1, 2))
    cards = (
        tx("e1", amount="100.00", day=10, month=2), tx("e2", amount="50.00", day=11, month=2),
        tx("e3", amount="60.00", day=13, month=2),
        tx("back", amount="30.00", direction="income", day=12, month=2))
    attributed = tuple(attribute_ruling(f"pay{month}", f"2026-{month:02}") for month in (1, 2))
    store.replace_imported(
        conn, owners=(owner(),),
        accounts=(account("acc1"), account("inc", role="income"), debt_account("alice", "Alice", "500.00")),
        transactions=salaries + cards, rules=(),
        rulings=tuple(dataclasses.replace(r, created_by="import") for r in attributed),
        categories=("Debts", "Income", "food", "misc"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)
    store.add_subcategory(conn, "food", "cafe")
    plant(conn, "split:e3:1", "e3", "split", {
        "amount": "20.00", "category": "food", "subcategory": None, "label": None, "date": None})
    rebuild(conn, today=TODAY)


def mark_moved(conn):
    conn.db.build_state.update_one(
        {"_id": "inputs"}, {"$set": {"files_moved_at": datetime(2026, 2, 1)}}, upsert=True)


def prepared(conn, seeding):
    conn.db.entry_changes.delete_many({})
    seeding(conn)
    mark_moved(conn)
    return conn


@pytest.fixture
def conn(store_conn):
    yield prepared(store_conn, seed)
    store_conn.db.entry_changes.delete_many({})


@pytest.fixture
def cards(store_conn):
    """The white-card seed of test_entries."""
    yield prepared(store_conn, seed_white_card)
    store_conn.db.entry_changes.delete_many({})


def everything(conn):
    return dump(conn, *COLLECTIONS)


def stored(conn, kind, transaction_id):
    """The documents of this kind on one transaction, by id."""
    query = {"transaction_id": transaction_id, "kind": STORED_KIND[kind]}
    return {d["_id"]: d for d in conn.db.rulings.find(query)}


def bare(docs):
    return {i: {k: v for k, v in d.items() if k not in ("created_by", "created_at")} for i, d in docs.items()}


def set_(conn, kind, raw):
    result = change(conn, entries.to_set(conn, kind, raw), today=TODAY)
    assert "operator" in {d["created_by"] for d in stored(conn, kind, raw["transaction"]).values()}, "not stored"
    return result


def key_of(raw):
    return raw["transaction"] if raw.get("part") is None else f"{raw['transaction']}:{raw['part']}"


def remove(conn, kind, key):
    return change(conn, entries.to_remove(conn, kind, key), today=TODAY)


def undo(conn, number):
    return change(conn, entries.to_undo(conn, number), today=TODAY)


def age(conn, kind, transaction_id):
    """Give the stored documents a creation time that no new document has."""
    conn.db.rulings.update_many(
        {"transaction_id": transaction_id, "kind": STORED_KIND[kind]}, {"$set": {"created_at": OLD}})
    return stored(conn, kind, transaction_id)


def plant(conn, ruling_id, transaction_id, kind, payload, created_by="import"):
    insert_row(conn, "rulings", {
        "id": ruling_id, "transaction_id": transaction_id, "kind": kind, "payload": payload,
        "created_by": created_by, "created_at": OLD,
    })


def listed(conn, kind, raw):
    found = entries.listing(conn, kind)
    return [e for e in found if (e["transaction"], e.get("part")) == (raw["transaction"], raw.get("part"))]


def full(kind, raw):
    """What listing gives for this JSON: every field, null for an absent optional one, and created_by."""
    if kind == "split":
        empty = {"subcategory": None, "label": None, "date": None}
        raw = {**raw, "parts": [{**empty, **p} for p in raw["parts"]]}
    optional = {"debt": {"note": None}, "counted-on": {"part": None}}
    return {**optional.get(kind, {}), **raw, "created_by": "operator"}


# ---------------------------------------------------------------- set and list


@pytest.mark.parametrize("name", CASES)
def test_set_stores_what_the_old_import_makes(conn, tmp_path, name):
    kind, raw, old = CASES[name]
    manual = tmp_path / "manual.yaml"
    manual.write_text(json.dumps(old), encoding="utf-8")  # JSON is YAML
    if kind == "exclude":
        source = tmp_path / "exclusions.py"
        source.write_text("_EXCEPTED_INSTALMENT_IDS = frozenset(())\n", encoding="utf-8")
        imported = read.read_exclude_rulings(manual, source)
    else:
        imported = READERS[kind](manual)
    expected = [store.to_document("rulings", dataclasses.asdict(r)).document for r in imported]

    set_(conn, kind, raw)

    assert bare(stored(conn, kind, raw["transaction"])) == bare({d["_id"]: d for d in expected})
    docs = stored(conn, kind, raw["transaction"]).values()
    assert all(d["created_by"] == "operator" and isinstance(d["created_at"], datetime) for d in docs)


@pytest.mark.parametrize("name", CASES)
def test_listing_gives_back_what_set_takes(conn, name):
    kind, raw, _ = CASES[name]
    set_(conn, kind, raw)
    found = listed(conn, kind, raw)
    assert found == [full(kind, raw)]
    change(conn, entries.to_set(conn, kind, {k: v for k, v in found[0].items() if k != "created_by"}), today=TODAY)
    assert listed(conn, kind, raw) == found


# ---------------------------------------------------------------- replace, remove, undo


@pytest.mark.parametrize("name", CASES)
def test_set_over_an_entry_replaces_it_and_undo_goes_both_ways(conn, name):
    kind, raw, _ = CASES[name]
    set_(conn, kind, raw)
    first = age(conn, kind, raw["transaction"])
    set_(conn, kind, OTHER[name])
    second = stored(conn, kind, raw["transaction"])
    assert listed(conn, kind, raw) == [full(kind, OTHER[name])]
    assert bare(second) != bare(first)
    undo(conn, 2)
    assert stored(conn, kind, raw["transaction"]) == first
    undo(conn, 3)
    assert stored(conn, kind, raw["transaction"]) == second
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("name", REMOVABLE)
def test_remove_and_its_undo(conn, name):
    kind, raw, _ = CASES[name]
    set_(conn, kind, raw)
    docs = age(conn, kind, raw["transaction"])
    result = remove(conn, kind, key_of(raw))
    assert (result.key, result.after) == (key_of(raw), ())
    assert stored(conn, kind, raw["transaction"]) == {}
    assert_results_are_a_fresh_build(conn)
    undo(conn, 2)
    assert stored(conn, kind, raw["transaction"]) == docs
    undo(conn, 3)
    assert stored(conn, kind, raw["transaction"]) == {}
    assert_results_are_a_fresh_build(conn)


def test_removing_the_month_of_a_salary_is_refused_by_the_build(conn):
    set_(conn, "month", CASES["month"][1])
    before = everything(conn)
    with pytest.raises(BuildRefused):
        remove(conn, "month", "pay2")
    assert everything(conn) == before


# ---------------------------------------------------------------- the ledger shows the entry


def ledger(conn, transaction_id):
    return {d["part"]: d for d in conn.db.ledger_entries.find({"transaction_id": transaction_id})}


EFFECTS = {
    "split": lambda c: {n: (d["status"], d["category"]) for n, d in ledger(c, "e1").items() if n in (1, 2)}
    == {1: ("kept", "food"), 2: ("kept", "misc")},
    "debt": lambda c: (ledger(c, "e1")[0]["status"], ledger(c, "e1")[0]["category"]) == ("kept", "Debts"),
    "reimbursement": lambda c: ledger(c, "back")[0]["direction"] == "reimbursement",
    "month": lambda c: ledger(c, "pay2")[0]["budget_month"] == "2026-03",
    "counted-on": lambda c: ledger(c, "e1")[0]["budget_month"] == "2026-01",
    "exclude": lambda c: (ledger(c, "e1")[0]["status"], ledger(c, "e1")[0]["reason"])
    == ("excluded", "internal-transfer"),
}


@pytest.mark.parametrize("name", EFFECTS)
def test_the_ledger_after_set_is_a_fresh_build_with_the_effect(conn, name):
    kind, raw, _ = CASES[name]
    set_(conn, kind, raw)
    assert EFFECTS[name](conn)
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- split


def parts_of(count):
    return [{"amount": f"{n}.00", "category": "food", "label": f"part {n}"} for n in range(1, count + 1)]


def split_of(count):
    return {"transaction": "e1", "parts": parts_of(count)}


def test_a_split_with_fewer_parts_drops_the_old_last_ones(conn):
    set_(conn, "split", split_of(3))
    set_(conn, "split", split_of(1))
    assert sorted(stored(conn, "split", "e1")) == ["split:e1:1"]
    assert_results_are_a_fresh_build(conn)


def test_a_split_of_eleven_parts_keeps_its_order(conn):
    set_(conn, "split", split_of(11))
    docs = stored(conn, "split", "e1")
    assert {i: d["payload"]["label"] for i, d in docs.items()} == {f"split:e1:{n}": f"part {n}" for n in range(1, 12)}
    (found,) = listed(conn, "split", split_of(11))
    assert [p["label"] for p in found["parts"]] == [f"part {n}" for n in range(1, 12)]
    set_(conn, "split", split_of(2))
    assert sorted(stored(conn, "split", "e1")) == ["split:e1:1", "split:e1:2"]


# ---------------------------------------------------------------- exclude


def test_another_exclude_reason_replaces_the_old_one(conn):
    set_(conn, "exclude", CASES["exclude"][1])
    set_(conn, "exclude", OTHER["exclude"])
    assert sorted(stored(conn, "exclude", "e1")) == ["exclude:credit-drawdown:e1"]
    assert_results_are_a_fresh_build(conn)


def test_a_mark_made_in_the_app_is_left_alone(conn):
    plant(conn, "exclude:operator:e2", "e2", "exclude", {"reason": "operator", "note": None}, "operator")
    mark = stored(conn, "exclude", "e2")
    set_(conn, "exclude", CASES["exclude"][1])
    assert [e["transaction"] for e in entries.listing(conn, "exclude")] == ["e1"]
    before = everything(conn)
    with pytest.raises(entries.EntryRefused):
        remove(conn, "exclude", "e2")
    with pytest.raises(BuildRefused):  # two exclude rulings on one transaction: the mark stays where it is
        change(conn, entries.to_set(conn, "exclude", {**CASES["exclude"][1], "transaction": "e2"}), today=TODAY)
    assert everything(conn) == before
    remove(conn, "exclude", "e1")
    undo(conn, 2)
    assert stored(conn, "exclude", "e2") == mark
    assert all("exclude:operator:e2" not in str((c.before, c.after)) for c in entries.log(conn))


# ---------------------------------------------------------------- counted-on


def test_a_whole_row_and_a_part_are_two_entries(conn):
    whole, one = CASES["counted-on"][1], CASES["counted-on-part"][1]
    assert set_(conn, "counted-on", whole).key == "e1"
    assert set_(conn, "counted-on", one).key == "e3:1"
    assert sorted(stored(conn, "counted-on", "e3")) == ["counted_on:e3:1"]
    assert entries.listing(conn, "counted-on") == [full("counted-on", whole), full("counted-on", one)]
    remove(conn, "counted-on", "e1")
    assert stored(conn, "counted-on", "e1") == {}
    assert sorted(stored(conn, "counted-on", "e3")) == ["counted_on:e3:1"]
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- bad input


def assert_refused(conn, kind, raw, words, errors=(entries.EntryRefused,)):
    before = everything(conn)
    with pytest.raises(errors) as refused:
        change(conn, entries.to_set(conn, kind, raw), today=TODAY)
    for word in words:
        assert re.search(rf"\b{word}\b", str(refused.value)), f"{word} is not in: {refused.value}"
    assert everything(conn) == before
    return str(refused.value)


KINDS = ("split", "debt", "reimbursement", "month", "counted-on", "exclude")
REQUIRED = {
    "split": ("transaction", "parts"),
    "debt": ("transaction", "person", "kind"),
    "reimbursement": ("transaction", "category"),
    "month": ("transaction", "budget_month"),
    "counted-on": ("transaction", "date"),
    "exclude": ("transaction", "reason", "note"),
}
WRONG_TYPE = {
    "split": {"transaction": 5, "parts": "x"},
    "debt": {"transaction": 5, "person": 5, "kind": 5, "note": 5},
    "reimbursement": {"transaction": 5, "category": 5},
    "month": {"transaction": 5, "budget_month": 202603},
    "counted-on": {"transaction": 5, "part": "1", "date": 20260120},
    "exclude": {"transaction": 5, "reason": 5, "note": 5},
}
BAD_VALUE = [
    ("debt", "person", "bob"), ("debt", "person", "acc1"), ("debt", "kind", "gave"),
    ("reimbursement", "category", "nothing"),
    ("month", "budget_month", "2026-13"), ("month", "budget_month", "2026-3"),
    ("month", "budget_month", "2026-03-01"),
    ("counted-on", "date", "2026-02-30"), ("counted-on", "date", "20260120"),
    ("counted-on", "part", 0), ("counted-on", "part", -1), ("counted-on", "part", True),
    ("counted-on", "part", 1.5),
    ("exclude", "reason", "miles-to-charity"), ("exclude", "reason", "operator"),
    ("split", "parts", []), ("split", "parts", ["x"]),
]
BAD_MONEY = ("0", "0.00", "-1.00", "NaN", "Infinity", "1.234", "ten", 12.5, 12)


def good(kind):
    return CASES[kind][1]


@pytest.mark.parametrize("kind", KINDS)
def test_an_unknown_field_is_refused(conn, kind):
    assert_refused(conn, kind, {**good(kind), "colour": "red"}, ["colour"])


@pytest.mark.parametrize(("kind", "field"), [(k, f) for k in KINDS for f in REQUIRED[k]])
def test_a_missing_field_is_refused(conn, kind, field):
    assert_refused(conn, kind, {k: v for k, v in good(kind).items() if k != field}, [field])


@pytest.mark.parametrize(("kind", "field", "value"), [(k, f, v) for k in KINDS for f, v in WRONG_TYPE[k].items()])
def test_a_wrong_type_is_refused(conn, kind, field, value):
    assert_refused(conn, kind, {**good(kind), field: value}, [field])


@pytest.mark.parametrize("kind", KINDS)
def test_an_entry_that_is_not_an_object_is_refused(conn, kind):
    assert_refused(conn, kind, ["e1"], ["object"])


@pytest.mark.parametrize("kind", KINDS)
def test_an_unknown_transaction_is_refused(conn, kind):
    assert_refused(conn, kind, {**good(kind), "transaction": "nobody"}, ["transaction"])


@pytest.mark.parametrize(("kind", "field", "value"), BAD_VALUE)
def test_a_bad_value_is_refused(conn, kind, field, value):
    assert_refused(conn, kind, {**good(kind), field: value}, [field])


def one_part(**changes):
    return {"transaction": "e1", "parts": [{**part(), **changes}]}


@pytest.mark.parametrize("field", ["amount", "category"])
def test_a_missing_field_of_a_part_is_refused(conn, field):
    short = {k: v for k, v in part().items() if k != field}
    assert_refused(conn, "split", {"transaction": "e1", "parts": [short]}, ["parts", field])


@pytest.mark.parametrize(("field", "value"), [
    ("colour", "red"),
    ("amount", 5), ("category", 5), ("subcategory", 5), ("label", 5), ("date", 5),
    ("category", "nothing"),
    ("date", "2026-02-30"), ("date", "20260209"),
    *(("amount", money) for money in BAD_MONEY),
])
def test_a_bad_field_of_a_part_is_refused(conn, field, value):
    assert_refused(conn, "split", one_part(**{field: value}), ["parts", field])


def test_an_unknown_subcategory_of_a_part_is_refused(conn):
    assert_refused(
        conn, "split", one_part(subcategory="bar"), ["subcategory"], (entries.EntryRefused, NoSuchName))


@pytest.mark.parametrize(("kind", "raw"), [
    ("split", one_part(amount="987654.321", label="SECRETNOTE")),
    ("split", one_part(category="nothing", amount="987654.32", label="SECRETNOTE")),
    ("split", one_part(label=["SECRETNOTE"], amount="987654.32")),
    ("debt", {"transaction": "e1", "person": "bob", "kind": "lent", "note": "SECRETNOTE"}),
    ("debt", {"transaction": "nobody", "person": "alice", "kind": "lent", "note": "SECRETNOTE"}),
    ("debt", {"transaction": "e1", "person": "alice", "kind": "lent", "note": ["SECRETNOTE"]}),
    ("exclude", {"transaction": "e1", "reason": "other", "note": "SECRETNOTE"}),
    ("exclude", {"transaction": "e1", "reason": "internal-transfer", "note": "SECRETNOTE", "colour": "red"}),
], ids=["money", "category", "label", "person", "transaction", "note-type", "reason", "unknown-field"])
def test_a_refusal_never_shows_the_amount_or_the_note(conn, kind, raw):
    said = assert_refused(conn, kind, raw, [])
    assert "SECRETNOTE" not in said and "987654" not in said


# ---------------------------------------------------------------- white-card


def white_card(transaction_id="leg1", **changes):
    return {"transaction": transaction_id, "category": "food", "subcategory": "cafe", **changes}


def card_docs(conn):
    query = {"transaction_id": "leg1", "kind": {"$in": ["white_card", "category"]}}
    return sorted(conn.db.rulings.find(query), key=lambda d: d["_id"])


def test_a_second_writer_of_the_same_key_logs_what_the_first_wrote(cards):
    mine, calls, first = entries.to_set(cards, "white-card", white_card()), [], []

    def propose(inputs):
        calls.append(1)
        proposed = mine(inputs)
        if len(calls) == 1:
            other = entries.to_set(cards, "white-card", white_card(subcategory=None))
            change(cards, other, today=TODAY)
            first.extend(card_docs(cards))
        return proposed

    change(cards, propose, today=TODAY)
    second, earlier = entries.log(cards)
    assert len(calls) == 2
    assert len(first) == 2
    assert sorted((d.document for d in second.before), key=lambda d: d["_id"]) == first
    assert second.before == earlier.after
    undo(cards, 2)
    assert card_docs(cards) == first


def test_preview_starts_again_when_the_version_moves_while_it_builds(cards):
    mine, calls = entries.to_set(cards, "white-card", white_card()), []

    def propose(inputs):
        calls.append(1)
        proposed = mine(inputs)
        if len(calls) == 1:
            change(cards, entries.to_set(cards, "white-card", white_card()), today=TODAY)
        return proposed

    # on the newer data the entry is already there, so the change moves nothing
    assert preview(cards, propose, today=TODAY) == Preview(0, ())
    assert len(calls) == 2
    assert len(entries.log(cards)) == 1


def test_an_unknown_subcategory_of_a_white_card_is_refused(cards):
    assert_refused(
        cards, "white-card", white_card(subcategory="bar"), ["subcategory"],
        (entries.EntryRefused, NoSuchName))
