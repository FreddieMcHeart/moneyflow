"""One change: read, propose, build in memory, save the difference under the version, and again when it moved.

Synthetic data only. Seed: 20 transactions in two cycles (2026-01 closed, 2026-02 open), a salary on the income
account in each and 18 card expenses the rule puts into food.
"""

import dataclasses
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal

import pytest
from pymongo import MongoClient, monitoring

from moneyflow.core import build as core_build
from moneyflow.core.cycles import build_cycles
from moneyflow.core.model import BuildRefused, CashEdit, Ruling
from moneyflow.core.reports import month_summaries
from moneyflow.services import cash_edits, category_edit, transfers
from moneyflow.services.change import Busy, Preview, Proposed, change, preview
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from tests.core._builders import account, attribute_ruling, debt_account, owner, rule, tx

D = Decimal
TODAY = date(2026, 2, 20)
NOW = datetime(2026, 2, 20, 14, 30)
RESULTS = ("ledger_entries", "month_summaries")


def seed(conn, *, cycles=True):
    """With `cycles` False there is no salary, so there is no cycle and no month summary."""
    cash = dataclasses.replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=D("1000.00"))
    salaries = tuple(
        tx(f"pay{month}", account_id="inc", amount="5000.00", direction="income", day=1, month=month)
        for month in (1, 2))
    expenses = tuple(tx(f"t{n:02}", day=2 + n % 9, month=1 if n <= 4 or n > 13 else 2) for n in range(1, 19))
    attributed = tuple(attribute_ruling(f"pay{month}", f"2026-{month:02}") for month in (1, 2)) if cycles else ()
    store.replace_imported(
        conn, owners=(owner(),),
        accounts=(account("acc1"), account("inc", role="income"), cash, debt_account("alice", "Alice", "500.00")),
        transactions=(salaries if cycles else ()) + expenses,
        rules=(dataclasses.replace(rule("r1", 10, 0, "food", None, description_contains="shop"), created_by="import"),),
        rulings=tuple(dataclasses.replace(r, created_by="import") for r in attributed),
        categories=("Debts", "Income", "food", "misc"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)


@pytest.fixture
def seeded(store_conn):
    seed(store_conn)
    return store_conn


def dump(conn, *collections) -> dict:
    return {c: {d["_id"]: d for d in conn.db[c].find()} for c in collections or mongo.COLLECTIONS}


def all_but_version(conn) -> dict:
    return dump(conn, *(c for c in mongo.COLLECTIONS if c != "build_state"))


def assert_results_are_a_fresh_build(conn):
    inputs = store.load_inputs(conn, today=TODAY)
    ledger = core_build.build(inputs)
    derived = store.result_documents(
        ledger, summaries=month_summaries(ledger, build_cycles(list(ledger), inputs), inputs), inputs=inputs)
    assert store.same_results(store.load_results(conn), derived)


def ruled(conn, transaction_id, category, returns="saved", before_return=lambda: None, calls=None):
    """A propose that rules one transaction, as the category edit does."""

    def propose(inputs):
        if calls is not None:
            calls.append(1)
        payload = {"category": category, "subcategory": None, "note": None}
        ruling = Ruling(f"category:{transaction_id}", transaction_id, "category", payload, "operator")
        others = tuple(r for r in inputs.rulings if r.id != ruling.id)

        def write(session):
            store.set_category_ruling(conn, transaction_id, category, None, session=session)
            return returns

        before_return()
        return Proposed(dataclasses.replace(inputs, rulings=(*others, ruling)), write, lambda ledger: None)

    return propose


def move_the_version(conn):
    conn.db.build_state.update_one({"_id": "ledger"}, {"$inc": {"version": 1}}, upsert=True)


def rulings_of(conn) -> dict[str, str]:
    return {d["transaction_id"]: d["payload"]["category"] for d in conn.db.rulings.find({"kind": "category"})}


class _Writes(monitoring.CommandListener):
    """Every document a write command names, with the transaction it ran in; a replace by an equal one included."""

    _PARTS = {"insert": "documents", "update": "updates", "delete": "deletes"}

    def __init__(self):
        self.documents: list[tuple] = []  # (collection, command, _id or None for a filter on other fields)
        self.transactions: set = set()

    def started(self, event):
        name, command = event.command_name, event.command
        assert name != "findAndModify", "a write this listener cannot read"
        if name not in self._PARTS:
            return
        in_transaction = "txnNumber" in command and command.get("autocommit") is False
        self.transactions.add((command["lsid"]["id"], command["txnNumber"]) if in_transaction else None)
        for part in command[self._PARTS[name]]:
            named = part if name == "insert" else part["q"]
            self.documents.append((command[name], name, named.get("_id")))

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


@contextmanager
def watched(conn, url):
    """A second store on the same database whose write commands are recorded."""
    writes = _Writes()
    client: MongoClient = MongoClient(url, tz_aware=False, event_listeners=[writes])
    try:
        yield mongo.MongoStore(client, client[conn.db.name]), writes
    finally:
        client.close()


# ---------------------------------------------------------------- what is written


def test_an_edit_writes_only_its_documents(seeded, mongo_db_url):
    assert seeded.db.ledger_entries.count_documents({}) == 20
    before, version = dump(seeded), store.load_version(seeded)
    with watched(seeded, mongo_db_url) as (conn, writes):
        category_edit.set_category(conn, "t05", "misc", None, today=TODAY)
    after = dump(seeded)

    changed = {
        (c, i) for c in mongo.COLLECTIONS for i in before[c].keys() | after[c].keys()
        if before[c].get(i) != after[c].get(i)
    }
    records = list(after["changes"])
    assert len(records) == 1
    expected = {
        ("ledger_entries", "t05|0"), ("rulings", "category:t05"), ("ruling_changes", 1), ("build_state", "ledger"),
        ("changes", records[0]),
    }
    assert expected <= changed
    expected_totals = {("month_totals", "2026-02")}
    assert expected_totals <= changed
    assert changed - expected - expected_totals <= {("month_summaries", "2026-02|UAH")}

    by_collection: dict[str, list] = {}
    for collection, command, named in writes.documents:
        by_collection.setdefault(collection, []).append((command, named))
    assert by_collection.pop("ledger_entries") == [("update", "t05|0")]
    assert by_collection.pop("month_totals") == [("update", "2026-02")]
    assert by_collection.pop("month_summaries", []) in ([], [("update", "2026-02|UAH")])
    # the delete of the earlier app ruling matches nothing on a first edit
    assert [w for w in by_collection.pop("rulings") if w[0] != "delete"] == [("insert", "category:t05")]
    assert by_collection.pop("ruling_changes") == [("insert", 1)]
    assert by_collection.pop("changes") == [("insert", records[0])]
    assert [named for _, named in by_collection.pop("build_state")] == ["ledger"]
    assert by_collection == {}
    assert store.load_version(seeded) == version + 1
    assert len(writes.transactions) == 1 and None not in writes.transactions, "the edit is one transaction"


def test_a_refusal_writes_nothing(seeded, monkeypatch):
    before = dump(seeded)

    def refuse(inputs):
        raise BuildRefused("the build refuses", None)

    monkeypatch.setattr(core_build, "build", refuse)
    with pytest.raises(BuildRefused, match="the build refuses"):
        change(seeded, ruled(seeded, "t05", "misc"), today=TODAY)
    assert dump(seeded) == before


# ---------------------------------------------------------------- a moved version


def test_a_change_between_read_and_write_is_not_lost(seeded):
    calls: list = []

    def another_edit_lands_once():
        if len(calls) == 1:
            category_edit.set_category(seeded, "t06", "misc", None, today=TODAY)

    result = change(
        seeded, ruled(seeded, "t05", "misc", before_return=another_edit_lands_once, calls=calls), today=TODAY)
    assert (result, len(calls)) == ("saved", 2)
    assert rulings_of(seeded) == {"t05": "misc", "t06": "misc"}
    assert [(d["_id"], d["transaction_id"]) for d in seeded.db.ruling_changes.find().sort("_id", 1)] == [
        (1, "t06"), (2, "t05")]
    assert_results_are_a_fresh_build(seeded)


def test_five_moved_versions_are_busy(seeded):
    before, calls = all_but_version(seeded), []
    propose = ruled(seeded, "t05", "misc", before_return=lambda: move_the_version(seeded), calls=calls)
    with pytest.raises(Busy) as busy:
        change(seeded, propose, today=TODAY)
    assert str(busy.value) == "another change is being saved, try again"
    assert len(calls) == 5
    assert all_but_version(seeded) == before


def test_four_moved_versions_then_saved(seeded):
    calls: list = []

    def move_four_times():
        if len(calls) <= 4:
            move_the_version(seeded)

    result = change(seeded, ruled(seeded, "t05", "misc", before_return=move_four_times, calls=calls), today=TODAY)
    assert (result, len(calls)) == ("saved", 5)
    assert rulings_of(seeded) == {"t05": "misc"}
    assert_results_are_a_fresh_build(seeded)


@pytest.mark.parametrize("failure", [BuildRefused("unknown category", None), KeyError("acc9")], ids=["refusal", "crash"])
def test_a_failure_on_inputs_that_moved_is_tried_again(seeded, monkeypatch, failure):
    real, builds = core_build.build, []

    def build_on_mixed_inputs(inputs):
        builds.append(1)
        if len(builds) == 1:
            move_the_version(seeded)  # someone saved between two reads of this try
            raise failure
        return real(inputs)

    monkeypatch.setattr(core_build, "build", build_on_mixed_inputs)
    assert change(seeded, ruled(seeded, "t05", "misc"), today=TODAY) == "saved"
    assert len(builds) == 2
    assert rulings_of(seeded) == {"t05": "misc"}


# ---------------------------------------------------------------- an input with no ledger difference


@pytest.mark.parametrize("cycles", [True, False], ids=["summary-moves", "no-result-moves"])
def test_a_correction_is_saved_with_no_ledger_difference(store_conn, cycles):
    seed(store_conn, cycles=cycles)
    before, version = dump(store_conn, *RESULTS), store.load_version(store_conn)
    assert bool(before["month_summaries"]) is cycles
    edit = CashEdit("c1", TODAY, NOW, "correction", D("-300.00"), D("700.00"), None, None, NOW)

    def propose(inputs):
        def write(session):
            store.insert_cash_edit(store_conn, edit, session=session)
            return edit

        return Proposed(dataclasses.replace(inputs, cash_edits=(edit,)), write, lambda ledger: None)

    assert change(store_conn, propose, today=TODAY) == edit
    assert store.load_inputs(store_conn, today=TODAY).cash_edits == (edit,)
    assert store.load_version(store_conn) == version + 1
    after = dump(store_conn, *RESULTS)
    assert after["ledger_entries"] == before["ledger_entries"]
    if not cycles:
        assert after == before
    assert_results_are_a_fresh_build(store_conn)


# ---------------------------------------------------------------- preview


def proposing(change_inputs):
    """A propose with changed inputs whose write must never run."""

    def propose(inputs):
        def write(session):
            raise AssertionError("preview ran the write")

        return Proposed(change_inputs(inputs), write, lambda ledger: None)

    return propose


def one_of_each(inputs):
    payload = {"category": "misc", "subcategory": None, "note": None}
    ruled_t05 = Ruling("category:t05", "t05", "category", payload, "operator")
    kept = tuple(t for t in inputs.transactions if t.id != "t14")
    return dataclasses.replace(
        inputs, transactions=(*kept, tx("t99", day=5, month=2)), rulings=(*inputs.rulings, ruled_t05))


def test_preview_counts_a_changed_an_added_and_a_removed_entry(seeded):
    before = dump(seeded)
    assert preview(seeded, proposing(one_of_each), today=TODAY) == Preview(3, ("2026-01", "2026-02"))
    assert dump(seeded) == before


def test_preview_gives_the_old_and_the_new_month_of_a_moved_entry(seeded):
    def move_t14(inputs):
        moved = tx("t14", day=7, month=2)
        return dataclasses.replace(
            inputs, transactions=tuple(moved if t.id == "t14" else t for t in inputs.transactions))

    assert preview(seeded, proposing(move_t14), today=TODAY) == Preview(1, ("2026-01", "2026-02"))


def test_preview_counts_an_entry_with_no_budget_month_but_lists_no_month_for_it(seeded):
    def add_before_the_first_cycle(inputs):
        early = dataclasses.replace(tx("t99"), date=date(2025, 12, 20), time=datetime(2025, 12, 20, 12, 0))
        return dataclasses.replace(one_of_each(inputs), transactions=(*inputs.transactions, early))

    assert preview(seeded, proposing(add_before_the_first_cycle), today=TODAY) == Preview(2, ("2026-02",))


# ---------------------------------------------------------------- the services on top


def cash_record(conn, counted, expected):
    return cash_edits.record(
        conn, counted=D(counted), expected=D(expected), kind="correction", category=None, subcategory=None,
        today=TODAY, now=NOW)


def test_a_cash_edit_that_got_stale_on_retry_is_refused(seeded, monkeypatch):
    real, builds = core_build.build, []

    def build_after_another_edit(inputs):
        builds.append(1)
        if len(builds) == 1:
            cash_record(seeded, "900.00", "1000.00")  # lands between this edit's read and its save
        return real(inputs)

    monkeypatch.setattr(core_build, "build", build_after_another_edit)
    with pytest.raises(cash_edits.Stale) as stale:
        cash_record(seeded, "700.00", "1000.00")
    assert str(stale.value) == "cash in hand is now 900.00"
    assert [e.counted for e in store.load_inputs(seeded, today=TODAY).cash_edits] == [D("900.00")]


@pytest.mark.parametrize("minted", ["transfer", "cash-edit"])
def test_a_refusal_on_a_minted_row_has_no_internal_id(seeded, monkeypatch, minted):
    before = dump(seeded)

    def refuse(inputs):
        row = (inputs.transfers or inputs.cash_edits)[0]
        raise BuildRefused("the row is refused", f"{minted}:{row.id}")

    monkeypatch.setattr(core_build, "build", refuse)
    with pytest.raises(BuildRefused) as refusal:
        if minted == "transfer":
            transfers.record(
                seeded, date=TODAY, from_account="alice", to_account="cash", amount=D("10.00"), note=None,
                today=TODAY, now=NOW)
        else:
            cash_record(seeded, "700.00", "1000.00")
    assert (refusal.value.reason, refusal.value.transaction_id) == ("the row is refused", None)
    assert dump(seeded) == before
