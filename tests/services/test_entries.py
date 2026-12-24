"""Entries with no screen: set, list, remove, undo, log and dry run, on the white-card kind.

Synthetic data only. Owner "o" pays owner "p". In each of the two groups two expense legs name p and two incomes on
p's account name o, and one leg is excluded by a ruling. Without a white_card ruling the other leg and both incomes are
a cross-owner transfer; with it and its category the leg is kept and the incomes are no longer paired. A white-card
entry carries the category, so it owns the white_card ruling and the category ruling(s) of its transaction.
"""

import dataclasses
from datetime import date, datetime

import pytest

from moneyflow.core.model import BuildRefused
from moneyflow.services import entries
from moneyflow.services.change import Preview, change, preview
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import account, attribute_ruling, exclude_ruling, owner, tx
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build, dump
from tests.store_rows import insert_row

KIND = "white-card"
COLLECTIONS = (*mongo.COLLECTIONS, "entry_changes")
OLD = datetime(2020, 1, 2, 3, 4, 5, 6000)
CARD = {"category": "food", "subcategory": "cafe"}


def _group(n: int, amount: str):
    leg = dict(amount=amount, description="to partner", day=10, month=2)
    income = dict(amount=amount, description="from orig", day=10, month=2, account_id="other", direction="income")
    transactions = (tx(f"leg{n}", **leg), tx(f"ruled{n}", **leg), tx(f"in{n}a", **income), tx(f"in{n}b", **income))
    rulings = (exclude_ruling(f"exclude:cross-owner-unpaired:ruled{n}", f"ruled{n}", "cross-owner-unpaired"),)
    return transactions, rulings


def seed(conn):
    (first, first_rulings), (second, second_rulings) = _group(1, "100.00"), _group(2, "200.00")
    salaries = tuple(
        tx(f"pay{month}", account_id="inc", amount="5000.00", direction="income", day=1, month=month)
        for month in (1, 2))
    attributed = tuple(attribute_ruling(f"pay{month}", f"2026-{month:02}") for month in (1, 2))
    store.replace_imported(
        conn,
        owners=(owner(counterparty_strings=("orig",)), owner("p", budget=False, counterparty_strings=("partner",))),
        accounts=(account("acc1"), account("inc", role="income"), dataclasses.replace(account("other"), owner="p")),
        transactions=salaries + first + second,
        rules=(),
        rulings=tuple(
            dataclasses.replace(r, created_by="import") for r in attributed + first_rulings + second_rulings),
        categories=("Income", "food"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)
    store.add_subcategory(conn, "food", "cafe")


def mark_moved(conn):
    conn.db.build_state.update_one(
        {"_id": "inputs"}, {"$set": {"files_moved_at": datetime(2026, 2, 1)}}, upsert=True)


@pytest.fixture
def seeded(store_conn):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


@pytest.fixture
def conn(seeded):
    mark_moved(seeded)
    return seeded


def card(transaction_id="leg1"):
    return {"transaction": transaction_id, **CARD}


def set_(conn, transaction_id="leg1"):
    return change(conn, entries.to_set(conn, KIND, card(transaction_id)), today=TODAY)


def remove(conn, transaction_id="leg1"):
    return change(conn, entries.to_remove(conn, KIND, transaction_id), today=TODAY)


def undo(conn, number):
    return change(conn, entries.to_undo(conn, number), today=TODAY)


def stored(conn, transaction_id="leg1"):
    """The documents the white-card entry owns, by id."""
    query = {"transaction_id": transaction_id, "kind": {"$in": ["white_card", "category"]}}
    return {d["_id"]: d for d in conn.db.rulings.find(query)}


def as_side(docs):
    return [("rulings", docs[i]) for i in sorted(docs)]


def entry_of(conn, transaction_id="leg1"):
    doc = conn.db.ledger_entries.find_one({"transaction_id": transaction_id})
    return doc["status"], doc["category"], doc["reason"]


def everything(conn):
    return dump(conn, *COLLECTIONS)


def documents(change_side):
    return sorted(((d.collection, d.document) for d in change_side), key=lambda pair: pair[1]["_id"])


def plant(conn, ruling_id, kind, payload, created_by="import", transaction_id="leg1"):
    insert_row(conn, "rulings", {
        "id": ruling_id, "transaction_id": transaction_id, "kind": kind, "payload": payload,
        "created_by": created_by, "created_at": OLD,
    })


def category_payload(category, subcategory=None):
    return {"category": category, "subcategory": subcategory, "note": None}


# ---------------------------------------------------------------- set and list


def test_set_stores_both_rulings_and_rebuilds_the_ledger(conn):
    assert entry_of(conn)[::2] == ("excluded", "cross-owner-transfer")
    set_(conn)
    docs = stored(conn)
    assert {i: {k: v for k, v in d.items() if k != "created_at"} for i, d in docs.items()} == {
        "white_card:leg1": {
            "_id": "white_card:leg1", "id": "white_card:leg1", "transaction_id": "leg1", "kind": "white_card",
            "payload": {}, "created_by": "operator",
        },
        "category:leg1": {
            "_id": "category:leg1", "id": "category:leg1", "transaction_id": "leg1", "kind": "category",
            "payload": category_payload("food", "cafe"), "created_by": "operator",
        },
    }
    assert all(isinstance(d["created_at"], datetime) for d in docs.values())
    assert entry_of(conn) == ("kept", "food", None)
    assert_results_are_a_fresh_build(conn)


def test_listing_gives_back_what_set_takes(conn):
    set_(conn)
    listed = entries.listing(conn, KIND)
    assert listed == [{**card(), "created_by": "operator"}]
    again = {k: v for k, v in listed[0].items() if k != "created_by"}
    change(conn, entries.to_set(conn, KIND, again), today=TODAY)
    assert entries.listing(conn, KIND) == listed


def test_set_replaces_an_imported_category_ruling_and_undo_brings_it_back(conn):
    plant(conn, "white_card:leg1", "white_card", {})
    plant(conn, "override:leg1", "category", category_payload("food"))
    imported = stored(conn)
    set_(conn)
    assert sorted(stored(conn)) == ["category:leg1", "white_card:leg1"]
    assert documents(entries.log(conn)[0].before) == as_side(imported)
    undo(conn, 1)
    assert stored(conn) == imported
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- the log


def test_set_logs_the_change(conn):
    result = set_(conn)
    assert (result.seq, result.kind, result.key, result.before) == (1, KIND, "leg1", ())
    docs = stored(conn)
    assert documents(result.after) == as_side(docs) and len(docs) == 2
    assert entries.log(conn) == [result]
    logged = conn.db.entry_changes.find_one({"_id": 1})
    logged["after"] = sorted(logged["after"], key=lambda d: d["document"]["_id"])
    assert logged == {
        "_id": 1, "seq": 1, "kind": KIND, "key": "leg1", "before": [],
        "after": [{"collection": c, "document": d} for c, d in as_side(docs)], "source": "command",
        "created_at": result.created_at,
    }


def test_the_next_change_gets_the_next_number_and_the_log_is_newest_first(conn):
    set_(conn, "leg1")
    second = set_(conn, "leg2")
    assert second.seq == 2
    assert [(c.seq, c.key) for c in entries.log(conn)] == [(2, "leg2"), (1, "leg1")]


def test_remove_deletes_both_rulings_and_logs_them(conn):
    set_(conn)
    docs = stored(conn)
    result = remove(conn)
    assert (result.seq, result.key, result.after) == (2, "leg1", ())
    assert documents(result.before) == as_side(docs) and len(docs) == 2
    assert stored(conn) == {}
    assert entry_of(conn)[0] == "excluded"
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- undo


def test_undo_of_a_set_deletes_both_and_can_be_undone(conn):
    set_(conn)
    docs = stored(conn)
    assert len(docs) == 2, "set did not store both rulings"
    undone = undo(conn, 1)
    assert (undone.seq, undone.kind, undone.key, undone.after) == (2, KIND, "leg1", ())
    assert documents(undone.before) == as_side(docs)
    assert stored(conn) == {}
    redone = undo(conn, 2)
    assert redone.seq == 3
    assert stored(conn) == docs
    assert_results_are_a_fresh_build(conn)


def test_undo_of_a_remove_puts_back_the_equal_documents_and_can_be_undone(conn):
    set_(conn)
    conn.db.rulings.update_many({"_id": {"$in": ["white_card:leg1", "category:leg1"]}}, {"$set": {"created_at": OLD}})
    docs = stored(conn)
    assert [d["created_at"] for d in docs.values()] == [OLD, OLD], "set did not store both rulings"
    remove(conn)
    undone = undo(conn, 2)
    assert (undone.seq, undone.before) == (3, ())
    assert stored(conn) == docs
    assert undo(conn, 3).seq == 4
    assert stored(conn) == {}
    assert_results_are_a_fresh_build(conn)


def test_undo_is_refused_when_the_entry_changed_later(conn):
    set_(conn, "leg1")  # 1
    set_(conn, "leg2")  # 2
    remove(conn, "leg2")  # 3
    remove(conn, "leg1")  # 4
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match=r"\b4\b"):
        undo(conn, 1)
    assert everything(conn) == before


# ---------------------------------------------------------------- refusals


@pytest.mark.parametrize("act", [
    lambda c: undo(c, 99),
    lambda c: remove(c, "leg2"),
    lambda c: change(c, entries.to_set(c, "nothing", {"transaction": "leg1"}), today=TODAY),
    lambda c: change(c, entries.to_remove(c, "nothing", "leg1"), today=TODAY),
    lambda c: entries.listing(c, "nothing"),
], ids=["undo-unknown-number", "remove-absent-key", "set-unknown-kind", "remove-unknown-kind", "list-unknown-kind"])
def test_what_is_not_there_is_refused(conn, act):
    before = everything(conn)
    with pytest.raises(entries.EntryRefused):
        act(conn)
    assert everything(conn) == before


@pytest.mark.parametrize(("raw", "field"), [
    ({"transaction": "nobody"}, "transaction"),
    ({}, "transaction"),
    ({"transaction": "leg1", "colour": "red"}, "colour"),
    ({"transaction": 5}, "transaction"),
    ({"transaction": "leg1", "category": "nothing"}, "category"),
], ids=["unknown-transaction", "missing-field", "unknown-field", "wrong-type", "unknown-category"])
def test_a_bad_entry_is_refused_with_the_field_name(conn, raw, field):
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, BuildRefused), match=field):
        change(conn, entries.to_set(conn, KIND, raw), today=TODAY)
    assert everything(conn) == before


def test_set_without_a_category_or_split_is_refused_by_the_build(conn):
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, BuildRefused), match="without a category or split"):
        change(conn, entries.to_set(conn, KIND, {"transaction": "leg1"}), today=TODAY)
    assert everything(conn) == before


def test_a_subcategory_without_a_category_is_refused(conn):
    """The leg has a split, so without the subcategory the set would be accepted."""
    plant(conn, "white_card:leg1", "white_card", {})
    plant(conn, "split:leg1:1", "split", {
        "amount": "40.00", "category": "food", "subcategory": None, "label": None, "date": None})
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match="category"):
        change(conn, entries.to_set(conn, KIND, {"transaction": "leg1", "subcategory": "cafe"}), today=TODAY)
    assert everything(conn) == before


def test_a_store_refusal_leaves_entry_log_and_version(conn, monkeypatch):
    before = everything(conn)

    def refuse(docs):
        raise StoreRefused("refused_by_test")

    monkeypatch.setattr(mongo, "check_inputs", refuse)
    with pytest.raises(StoreRefused, match="refused_by_test"):
        set_(conn)
    assert everything(conn) == before


# ---------------------------------------------------------------- dry run


def ledger_effect(before: dict, after: dict) -> Preview:
    old, new = before["ledger_entries"], after["ledger_entries"]
    moved = [i for i in old.keys() | new.keys() if old.get(i) != new.get(i)]
    months = {side[i]["budget_month"] for side in (old, new) for i in moved if i in side}
    return Preview(len(moved), tuple(sorted(months - {None})))  # an excluded entry has no month


@pytest.mark.parametrize(("prepare", "propose"), [
    ((), lambda c: entries.to_set(c, KIND, card())),
    ((set_,), lambda c: entries.to_remove(c, KIND, "leg1")),
    ((set_,), lambda c: entries.to_undo(c, 1)),
], ids=["set", "remove", "undo"])
def test_preview_counts_what_the_change_then_does_and_writes_nothing(conn, prepare, propose):
    for step in prepare:
        step(conn)
    before = everything(conn)
    previewed = preview(conn, propose(conn), today=TODAY)
    assert everything(conn) == before
    change(conn, propose(conn), today=TODAY)
    effect = ledger_effect(before, everything(conn))
    assert previewed == effect
    assert effect == Preview(3, ("2026-02",))


# ---------------------------------------------------------------- before the files are moved


def _plant_entry(conn):
    plant(conn, "white_card:leg1", "white_card", {}, "operator")
    plant(conn, "category:leg1", "category", category_payload("food", "cafe"), "operator")
    docs = stored(conn)
    conn.db.entry_changes.insert_one({
        "_id": 1, "seq": 1, "kind": KIND, "key": "leg1", "before": [],
        "after": [{"collection": c, "document": d} for c, d in as_side(docs)], "source": "command",
        "created_at": OLD,
    })


@pytest.mark.parametrize("run", [change, preview], ids=["change", "preview"])
@pytest.mark.parametrize("propose", [
    lambda c: entries.to_set(c, KIND, card("leg2")),
    lambda c: entries.to_remove(c, KIND, "leg1"),
    lambda c: entries.to_undo(c, 1),
], ids=["set", "remove", "undo"])
def test_a_write_and_its_preview_are_refused_before_the_files_are_moved(seeded, propose, run):
    _plant_entry(seeded)
    before = everything(seeded)
    with pytest.raises(entries.EntryRefused):
        run(seeded, propose(seeded), today=TODAY)
    assert everything(seeded) == before


def test_listing_and_log_work_before_the_files_are_moved(seeded):
    _plant_entry(seeded)
    assert entries.listing(seeded, KIND) == [{**card(), "created_by": "operator"}]
    assert [(c.seq, c.kind, c.key) for c in entries.log(seeded)] == [(1, KIND, "leg1")]


# ---------------------------------------------------------------- two writers


def test_another_writer_between_propose_and_save_keeps_both(conn):
    mine, calls = entries.to_set(conn, KIND, card()), []

    def propose(inputs):
        calls.append(1)
        proposed = mine(inputs)
        if len(calls) == 1:
            set_(conn, "leg2")
        return proposed

    change(conn, propose, today=TODAY)
    assert len(calls) == 2
    assert len(stored(conn, "leg1")) == 2 and len(stored(conn, "leg2")) == 2
    assert [(c.seq, c.key) for c in entries.log(conn)] == [(2, "leg1"), (1, "leg2")]
    assert_results_are_a_fresh_build(conn)


def test_changes_from_two_connections_get_different_numbers(conn, mongo_db_url):
    with mongo.connect(mongo_db_url) as other:
        numbers = [set_(conn, "leg1").seq, set_(other, "leg2").seq]
    assert numbers == [1, 2]
