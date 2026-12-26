"""The document `bank_load`: who holds the lock, and what is kept in it (MF-54/T2). Made-up data only."""

import dataclasses
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from moneyflow.services.store_copy import load_copy, save_copy
from moneyflow.storage import mongo, store
from tests.copy_helpers import NOW, PASSPHRASE, put_mark, whole_store, wipe
from tests.core._builders import tx

AT = datetime(2030, 1, 10, 5, 0, tzinfo=UTC)
ALIVE = timedelta(minutes=5)
HELD = ((tx("held-1", amount="250.05", description="made-up", day=3), "no_second_side"),)
MARKS = {"made-up-a": AT - timedelta(days=1), "made-up-b": AT - timedelta(days=2)}
RESULT = ("error", "error_token", "added", "changed", "balances_ok", "differences", "ended_at")


def naive(moment: datetime) -> datetime:
    return moment.replace(tzinfo=None)


def plant(conn, **over) -> None:
    """The document as it is stored: times without a zone, `marks` and `held` as lists."""
    row, reason = HELD[0]
    conn.db.build_state.insert_one({
        "_id": "bank_load", "run": "r-old", "state": "going", "by": "button",
        "started_at": naive(AT - timedelta(minutes=1)), "ended_at": None,
        "alive_until": naive(AT + timedelta(minutes=2)), "doing": None, "step": 0, "steps": 5, "share": 0.0,
        "grew": False, "error": None, "error_token": None, "added": None, "changed": None, "balances_ok": None,
        "differences": None, "last_ok_at": naive(AT - timedelta(days=1)),
        "marks": [{"account_id": i, "at": naive(at)} for i, at in MARKS.items()],
        "held": [{"row": store.to_document("transactions", dataclasses.asdict(row)).document, "reason": reason}],
        **over,
    })


def raw(conn) -> dict | None:
    return conn.db.build_state.find_one({"_id": "bank_load"})


def assert_taken(conn, found, by: str) -> None:
    assert found is not None
    assert (found.run, found.state, found.by) == ("r-new", "going", by)
    assert (found.started_at, found.alive_until) == (AT, AT + ALIVE)
    assert store.load_bank_load(conn) == found


def test_take_with_no_document_makes_it(store_conn):
    found = store.take_bank_load(store_conn, run="r-new", now=AT)
    assert_taken(store_conn, found, "schedule")
    assert (found.marks, found.held, found.last_ok_at) == ({}, (), None)
    assert raw(store_conn)["alive_until"] == naive(AT + ALIVE)


@pytest.mark.parametrize("state", ["done", "failed"])
def test_take_after_an_ended_run_clears_its_result_and_keeps_the_rest(store_conn, state):
    plant(store_conn, state=state, ended_at=naive(AT), error="bank_down", error_token="TOKEN_X", added=3, changed=1,
          balances_ok=False, differences=0)
    found = store.take_bank_load(store_conn, run="r-new", now=AT)
    assert_taken(store_conn, found, "schedule")
    assert [getattr(found, name) for name in RESULT] == [None] * len(RESULT)
    assert (found.marks, found.held, found.last_ok_at) == (MARKS, HELD, AT - timedelta(days=1))


def test_take_while_a_run_is_going_and_alive_gives_none_and_changes_nothing(store_conn):
    plant(store_conn)
    before = raw(store_conn)
    assert store.take_bank_load(store_conn, run="r-new", now=AT) is None
    assert raw(store_conn) == before


def test_take_a_run_whose_alive_until_is_now(store_conn):
    plant(store_conn, alive_until=naive(AT))
    assert_taken(store_conn, store.take_bank_load(store_conn, run="r-new", now=AT), "schedule")


@pytest.mark.parametrize(("alive_for", "by"), [(3, "button"), (-1, "schedule")], ids=["alive", "dead"])
def test_take_a_starting_run_keeps_its_by_while_it_is_alive(store_conn, alive_for, by):
    plant(store_conn, state="starting", alive_until=naive(AT + timedelta(minutes=alive_for)))
    assert_taken(store_conn, store.take_bank_load(store_conn, run="r-new", now=AT), by)


def test_take_on_a_marked_store_is_refused(store_conn):
    put_mark(store_conn)
    before = whole_store(store_conn)
    with pytest.raises(store.NotLive):
        store.take_bank_load(store_conn, run="r-new", now=AT)
    assert whole_store(store_conn) == before


def test_two_takes_at_once_give_the_lock_to_exactly_one(store_conn, store_url):
    def take(run: str, barrier: threading.Barrier):
        with store.connect(store_url) as conn:
            barrier.wait(timeout=10)
            return store.take_bank_load(conn, run=run, now=AT)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for attempt in range(20):
            store_conn.db.build_state.delete_many({})
            if attempt % 2:  # the document is there, and free
                plant(store_conn, state="done")
            barrier = threading.Barrier(2)
            runs = [f"r-{attempt}-a", f"r-{attempt}-b"]
            found = [one.result() for one in [pool.submit(take, run, barrier) for run in runs]]
            winners = [run for run, one in zip(runs, found, strict=True) if one is not None]
            assert len(winners) == 1, f"attempt {attempt}: {len(winners)} winners"
            assert raw(store_conn)["run"] == winners[0]


def test_a_take_that_read_a_free_lock_before_another_one_took_it_gives_none(store_conn, store_url, monkeypatch):
    plant(store_conn, state="done")
    real, reads = mongo._taken, []

    def taken(old, run, now):
        reads.append(run)
        if len(reads) == 1:  # the rival takes the lock between the read and the write
            with store.connect(store_url) as rival:
                assert store.take_bank_load(rival, run="r-rival", now=AT) is not None
        return real(old, run, now)

    monkeypatch.setattr(mongo, "_taken", taken)
    assert store.take_bank_load(store_conn, run="r-late", now=AT) is None
    assert raw(store_conn)["run"] == "r-rival"


def test_a_step_writes_the_fields_of_its_run(store_conn):
    store.take_bank_load(store_conn, run="r-1", now=AT)
    store.step_bank_load(store_conn, "r-1", {"doing": "statement", "steps": 6, "alive_until": AT + 2 * ALIVE})
    found = store.load_bank_load(store_conn)
    assert (found.doing, found.steps, found.alive_until, found.state) == ("statement", 6, AT + 2 * ALIVE, "going")


def test_a_step_of_another_run_is_lost_and_writes_nothing(store_conn):
    store.take_bank_load(store_conn, run="r-1", now=AT)
    before = raw(store_conn)
    with pytest.raises(store.LoadLost):
        store.step_bank_load(store_conn, "r-2", {"step": 1})
    assert raw(store_conn) == before


def test_a_step_after_the_end_of_the_run_is_lost_and_writes_nothing(store_conn):
    store.take_bank_load(store_conn, run="r-1", now=AT)
    store.step_bank_load(store_conn, "r-1", {"state": "done", "ended_at": AT})
    before = raw(store_conn)
    with pytest.raises(store.LoadLost):
        store.step_bank_load(store_conn, "r-1", {"step": 1})
    assert raw(store_conn) == before


def test_a_step_with_no_document_is_lost(store_conn):
    with pytest.raises(store.LoadLost):
        store.step_bank_load(store_conn, "r-1", {"step": 1})
    assert raw(store_conn) is None


def held_and_marked(conn) -> None:
    store.take_bank_load(conn, run="r-1", now=AT)
    store.step_bank_load(conn, "r-1", {"marks": MARKS, "held": HELD, "last_ok_at": AT, "state": "done"})


def test_marks_and_held_rows_come_back_equal(store_conn):
    held_and_marked(store_conn)
    found = store.load_bank_load(store_conn)
    assert (found.marks, found.held, found.last_ok_at) == (MARKS, HELD, AT)
    assert found.held[0][0].amount == Decimal("250.05")
    kept = raw(store_conn)
    assert kept["marks"] == [{"account_id": i, "at": naive(at)} for i, at in MARKS.items()]
    document = store.to_document("transactions", dataclasses.asdict(HELD[0][0])).document
    assert kept["held"] == [{"row": document, "reason": "no_second_side"}]


def test_save_copy_and_load_copy_keep_the_document(store_conn, tmp_path):
    held_and_marked(store_conn)
    before, found = raw(store_conn), store.load_bank_load(store_conn)
    save_copy(store_conn, tmp_path / "copy", PASSPHRASE, now=NOW)
    wipe(store_conn)
    load_copy(store_conn, tmp_path / "copy", PASSPHRASE, live=True, now=NOW)
    assert raw(store_conn) == before
    assert store.load_bank_load(store_conn) == found


def test_a_step_of_a_load_leaves_the_version_of_the_ledger(store_conn):
    store_conn.db.build_state.insert_one({"_id": "ledger", "version": 7})
    store.take_bank_load(store_conn, run="r-1", now=AT)
    store.step_bank_load(store_conn, "r-1", {"step": 1})
    assert store.load_version(store_conn) == 7
