"""`import_rows` and `save_rows`: rows that come with no files, and the ones held aside (MF-54/T2).

Synthetic data only, on the seed of `test_bank_import`: owner "o" pays owner "p", so an expense of acc1 naming
"partner" is a cross-owner transfer and an income of "other" naming "orig" is its second side.
"""

import dataclasses

import pytest

from moneyflow.adapters import bank_files
from moneyflow.core import build as core_build
from moneyflow.core.model import BuildRefused
from moneyflow.services import bank_import as service
from moneyflow.services import entries
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.storage import store
from tests.core._builders import tx
from tests.services.test_bank_import import (  # noqa: F401 -- conn and seeded are fixtures
    Pages,
    conn,
    document,
    entry_of,
    everything,
    files,
    row,
    run,
    seeded,
    transfer_row,
)
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build, dump
from tests.store_rows import insert_row


def leg(id="t1", amount="100.00"):
    return tx(id, amount=amount, day=15, description="to partner")


def income(id="p1", amount="100.00"):
    return tx(id, account_id="other", amount=amount, day=15, direction="income", description="from orig")


def plain(id="n1"):
    return tx(id, amount="16.00", day=10)


def no_guard(session, held=(), changed=()) -> None:
    pass


def load(conn, *rows, guard=no_guard, **options):
    return service.import_rows(
        conn, rows, service.Options(**options), today=TODAY, fetch=Pages(), guard=guard)


def save(conn, *rows, **options):
    return service.save_rows(
        conn, rows, service.Options(**options), today=TODAY, fetch=Pages(), guard=no_guard)


def rulings_of(conn, transaction_id):
    return {d["_id"] for d in conn.db.rulings.find({"transaction_id": transaction_id})}


def not_counted_transfer(conn, files):
    run(conn, files(acc1=[transfer_row()]), exclude={"t1": "cross-owner-unpaired"})


def spent_transfer(conn, files):
    run(conn, files(acc1=[transfer_row()]), white_cards={"t1": ("food", None)})


def timeless(value):
    """A dump without the moments of the writes."""
    if isinstance(value, dict):
        return {k: timeless(v) for k, v in value.items() if k not in ("created_at", "observed_at", "saved_at")}
    if isinstance(value, list):
        return [timeless(v) for v in value]
    return value


def put_back(conn, saved):
    for collection, documents in saved.items():
        conn.db[collection].delete_many({})
        if documents:
            conn.db[collection].insert_many(list(documents.values()))


# ---------------------------------------------------------------- import_rows


def test_rows_given_directly_make_the_same_store_as_their_files(conn, files):
    directory = files(acc1=[row("n1", description="cafe"), row("n2")], usd=[row("u1")])
    options = {"exclude": {"n2": "internal-transfer"}}
    start = everything(conn)
    from_files = run(conn, directory, **options)
    stored = timeless(everything(conn))
    put_back(conn, start)
    accounts = store.load_inputs(conn, today=TODAY).accounts
    rows = bank_files.read_raw(directory, tuple(a for a in accounts if a.kind == "bank"))
    direct = load(conn, *rows, **options)
    assert timeless(everything(conn)) == stored
    assert (direct.added, direct.changed, direct.entries) == (from_files.added, from_files.changed, from_files.entries)


def test_a_refusal_of_the_build_comes_through_as_the_build_made_it(conn):
    before = everything(conn)
    with pytest.raises(BuildRefused) as refused:
        load(conn, leg())
    assert (refused.value.code, refused.value.group, refused.value.transaction_id) == ("no_second_side", ("t1",), "t1")
    assert "100.00" in str(refused.value)
    assert everything(conn) == before


class Lost(Exception):
    pass


def test_a_guard_that_raises_saves_nothing(conn):
    def guard(session):
        conn.db.build_state.insert_one({"_id": "guard-probe"}, session=session)
        raise Lost

    before = everything(conn)
    with pytest.raises(Lost):
        load(conn, plain(), guard=guard, exclude={"n1": "internal-transfer"})
    assert everything(conn) == before


# ---------------------------------------------------------------- save_rows


def test_a_transfer_alone_is_held_and_the_other_rows_are_saved(conn):
    result = save(conn, plain(), leg(), plain("n2"))
    assert result.held == (service.Held(leg(), "no_second_side"),)
    assert result.imported.added == ("n1", "n2")
    assert document(conn, "transactions", "t1") is None
    assert entry_of(conn, "t1") == {}
    assert document(conn, "transactions", "n1") is not None
    assert_results_are_a_fresh_build(conn)


def test_the_new_row_of_a_group_is_held_when_the_first_one_is_old(conn, files):
    not_counted_transfer(conn, files)
    old = (document(conn, "transactions", "t1"), entry_of(conn, "t1"), rulings_of(conn, "t1"))
    result = save(conn, leg(), leg("t2"), plain())
    assert result.held == (service.Held(leg("t2"), "no_second_side"),)
    assert result.imported.added == ("n1",)
    assert document(conn, "transactions", "t2") is None
    assert (document(conn, "transactions", "t1"), entry_of(conn, "t1"), rulings_of(conn, "t1")) == old


@pytest.mark.parametrize("rows", [(), (plain(),)], ids=["no-rows", "a-new-row-outside-the-group"])
def test_a_refusal_with_no_new_row_in_it_saves_nothing(conn, rows):
    insert_row(conn, "transactions", dataclasses.asdict(leg("old")))
    before = everything(conn)
    with pytest.raises(BuildRefused) as refused:
        save(conn, *rows)
    assert refused.value.transaction_id == "old"
    assert everything(conn) == before


def test_a_held_row_goes_in_with_its_second_side(conn):
    held = save(conn, leg()).held
    result = save(conn, *(h.row for h in held), income())
    assert result.held == ()
    assert result.imported.added == ("p1", "t1")
    for key in ("t1", "p1"):
        assert (entry_of(conn, key)["status"], entry_of(conn, key)["reason"]) == ("excluded", "cross-owner-transfer")
    assert_results_are_a_fresh_build(conn)


def spent_pair(conn, files):
    """Two equal transfers of one day, both answered as spending."""
    run(conn, files(acc1=[transfer_row(), transfer_row("t2")]),
        white_cards={"t1": ("food", None), "t2": ("food", None)})


def answered(conn, *ids):
    return [(entry_of(conn, i)["status"], rulings_of(conn, i)) for i in ids]


def changed(result):
    return sorted((one.row.id, one.category, one.subcategory) for one in result.changed)


def assert_transfer(conn, *ids):
    for key in ids:
        assert (entry_of(conn, key).get("status"), entry_of(conn, key).get("reason")) == (
            "excluded", "cross-owner-transfer"), key
    assert_results_are_a_fresh_build(conn)


def test_a_late_second_side_is_held_and_replace_takes_the_spending_back(conn, files):
    spent_pair(conn, files)
    spent = answered(conn, "t1", "t2")
    totals = dump(conn, "month_summaries")

    late = save(conn, income())
    assert late.held == (service.Held(income(), "second_side_late"),)
    assert (answered(conn, "t1", "t2"), late.changed) == (spent, ())
    assert document(conn, "transactions", "p1") is None

    version = store.load_version(conn)
    result = save(conn, *(h.row for h in late.held), replace=True, exclude={"t1": "cross-owner-unpaired"})
    assert (result.held, result.imported.added) == ((), ("p1",))
    assert store.load_version(conn) == version + 1
    assert rulings_of(conn, "t1") == {"exclude:cross-owner-unpaired:t1"}
    assert (entry_of(conn, "t1")["status"], entry_of(conn, "t1")["reason"]) == ("excluded", "cross-owner-unpaired")
    assert (entry_of(conn, "p1")["status"], entry_of(conn, "p1")["reason"]) == ("excluded", "cross-owner-transfer")
    assert answered(conn, "t2") == spent[1:]
    assert dump(conn, "month_summaries") != totals
    logged = [c for c in entries.log(conn) if c.seq in result.imported.entries]
    assert sorted((c.kind, c.key, len(c.after)) for c in logged) == [("exclude", "t1", 1), ("white-card", "t1", 0)]
    assert_results_are_a_fresh_build(conn)


def test_the_ledger_has_neither_row_in_a_total(conn, files):
    totals = dump(conn, "month_summaries")
    spent_transfer(conn, files)
    assert dump(conn, "month_summaries") != totals
    seen = store.load_version(conn)

    result = save(conn, income())

    assert (result.held, result.imported.added) == ((), ("p1",))
    assert store.load_version(conn) == seen + 1
    assert_transfer(conn, "t1", "p1")
    assert dump(conn, "month_summaries") == totals
    assert rulings_of(conn, "t1") == set()
    assert changed(result) == [("t1", "food", None)]
    logged = [c for c in entries.log(conn) if c.seq in result.imported.entries]
    assert [(c.kind, c.key, len(c.after)) for c in logged] == [("white-card", "t1", 0)]


def test_two_equal_transfers_with_two_income_rows_are_both_settled(conn, files):
    spent_pair(conn, files)
    result = save(conn, income(), income("p2"))
    assert result.held == ()
    assert_transfer(conn, "t1", "t2", "p1", "p2")
    assert changed(result) == [("t1", "food", None), ("t2", "food", None)]


def test_two_transfers_and_one_income_stay_held(conn, files):
    spent_pair(conn, files)
    spent = answered(conn, "t1", "t2")
    late = save(conn, plain(), income())
    assert late.held == (service.Held(income(), "second_side_late"),)
    assert (late.imported.added, late.changed, answered(conn, "t1", "t2")) == (("n1",), (), spent)

    result = save(conn, income(), income("p2"))  # the second income has come
    assert result.held == ()
    assert_transfer(conn, "t1", "t2", "p1", "p2")


@pytest.mark.parametrize("incomes, reason", [(1, None), (2, "sides_differ")], ids=["one-income", "two-incomes"])
def test_one_of_two_answered_keeps_its_answer(conn, files, incomes, reason):
    spent_transfer(conn, files)
    spent = answered(conn, "t1")
    rows = (leg("t2"), *(income(f"p{n}") for n in range(1, incomes + 1)))
    result = save(conn, *rows)
    assert {h.reason for h in result.held} == ({reason} if reason else set())
    assert len(result.held) == (len(rows) if reason else 0)
    assert (answered(conn, "t1"), result.changed) == (spent, ())


def test_an_option_of_this_run_is_not_taken_back(conn, files):
    spent_transfer(conn, files)
    spent = answered(conn, "t1")
    result = save(conn, income(), replace=True, white_cards={"t1": ("food", None)})
    assert result.held == (service.Held(income(), "second_side_late"),)
    assert (answered(conn, "t1"), result.changed) == (spent, ())

    result = save(conn, income())  # the same rows with no option
    assert result.held == ()
    assert_transfer(conn, "t1", "p1")


def test_a_failed_save_keeps_the_answer(conn, files):
    spent_transfer(conn, files)
    before = everything(conn)

    def lost(session, held=(), changed=()):
        raise Lost

    with pytest.raises(Lost):
        service.save_rows(conn, (income(),), service.Options(), today=TODAY, fetch=Pages(), guard=lost)
    assert everything(conn) == before


def test_a_save_that_fails_after_its_writes_keeps_the_answer(conn, files, monkeypatch):
    spent_transfer(conn, files)
    before = everything(conn)

    def lost(*args, **kwargs):  # the rows are written and the rulings deleted by now
        raise Lost

    monkeypatch.setattr(store, "append_entry_change", lost)
    with pytest.raises(Lost):
        save(conn, income())
    assert rulings_of(conn, "t1") == {"white_card:t1", "category:t1"}
    assert everything(conn) == before


def test_replace_makes_a_transfer_that_is_not_counted_spending_in_one_change(conn, files):
    not_counted_transfer(conn, files)
    version = store.load_version(conn)
    result = load(conn, replace=True, white_cards={"t1": ("food", None)})
    assert store.load_version(conn) == version + 1
    assert rulings_of(conn, "t1") == {"white_card:t1", "category:t1"}
    assert (entry_of(conn, "t1")["status"], entry_of(conn, "t1")["category"]) == ("kept", "food")
    logged = [c for c in entries.log(conn) if c.seq in result.entries]
    assert sorted((c.kind, c.key, len(c.after)) for c in logged) == [("exclude", "t1", 0), ("white-card", "t1", 2)]
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("first, then", [
    (not_counted_transfer, {"white_cards": {"t1": ("food", None)}}),
    (spent_transfer, {"exclude": {"t1": "cross-owner-unpaired"}}),
], ids=["white-card-on-not-counted", "exclude-on-spending"])
def test_without_replace_the_other_answer_is_refused(conn, files, first, then):
    first(conn, files)
    before = everything(conn)
    with pytest.raises((BuildRefused, EntryRefused), match="both a white-card leg and excluded"):
        run(conn, files(acc1=[transfer_row()]), **then)
    assert everything(conn) == before


def transfers(count):
    """Each with an amount of its own, so each is refused by itself."""
    return tuple(leg(f"t{n:02}", f"{100 + n}.00") for n in range(count))


def test_20_refusals_in_a_row_are_saved_around(conn):
    result = save(conn, plain(), *transfers(20))
    assert result.imported.added == ("n1",)
    assert sorted(h.row.id for h in result.held) == [t.id for t in transfers(20)]
    assert {h.reason for h in result.held} == {"no_second_side"}
    assert_results_are_a_fresh_build(conn)


def test_21_refusals_in_a_row_are_refused(conn):
    before = everything(conn)
    with pytest.raises(BuildRefused):
        save(conn, plain(), *transfers(21))
    assert everything(conn) == before


def test_a_new_row_refused_for_another_reason_is_held_as_other(conn, monkeypatch):
    built = core_build.build

    def build(inputs):
        if any(t.id == "n1" for t in inputs.transactions):
            raise BuildRefused("something else", "n1")
        return built(inputs)

    monkeypatch.setattr(core_build, "build", build)
    result = save(conn, plain(), plain("n2"))
    assert (result.held, result.imported.added) == ((service.Held(plain(), "other"),), ("n2",))


def test_a_row_the_operator_answered_for_is_never_held(conn):
    """The answer didn't work, so the run says why instead of losing the answer."""
    before = everything(conn)
    with pytest.raises(BuildRefused, match="not a detected cross-owner expense leg"):
        save(conn, plain(), white_cards={"n1": ("food", None)})
    assert everything(conn) == before


def test_the_rate_pages_are_asked_once_however_many_rows_are_held(conn):
    pages = Pages()
    result = service.save_rows(
        conn, (plain(), *transfers(3)), service.Options(), today=TODAY, fetch=pages, guard=no_guard)
    assert len(result.held) == 3
    assert pages.urls and len(pages.urls) == len(set(pages.urls))
