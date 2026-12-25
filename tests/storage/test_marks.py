"""The marks `not_live` and `loading`: the functions of storage.marks and the four places that write."""

from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.model import BalanceRate
from moneyflow.services.demo import load_demo
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import marks, store
from tests.copy_helpers import ADDRESS, MARKS, REFUSAL, mark_of, put_mark, whole_store

TODAY = date(2026, 2, 10)


@pytest.fixture
def conn(store_conn):
    load_demo(store_conn, TODAY)
    return store_conn


def _refuse(conn) -> None:
    with conn.client.start_session() as session, session.start_transaction():
        marks.refuse_not_live(conn.db, session)


@pytest.mark.parametrize("mark", MARKS)
def test_either_mark_is_refused(conn, mark):
    put_mark(conn, mark)
    with pytest.raises(marks.NotLive) as refusal:
        _refuse(conn)
    assert str(refusal.value) == REFUSAL


def test_a_store_without_a_mark_is_not_refused(conn):
    _refuse(conn)


@pytest.mark.parametrize("address", [None, ADDRESS], ids=["no address", "address"])
def test_mark_not_live_stores_the_address_and_the_time(conn, address):
    marks.mark_not_live(conn, address)
    found = marks.load_not_live(conn)
    assert found is not None and set(found) == {"live_at", "since"}
    assert found["live_at"] == address and found["since"] is not None
    assert mark_of(conn)["live_at"] == address


def test_load_not_live_is_none_without_the_mark(conn):
    assert marks.load_not_live(conn) is None


def test_clear_not_live_removes_the_mark_and_nothing_else(conn):
    before = whole_store(conn)
    put_mark(conn, live_at=ADDRESS)
    marks.clear_not_live(conn)
    assert whole_store(conn) == before


def _changed_build(conn) -> None:
    entry = conn.db.ledger_entries.find_one()
    conn.db.ledger_entries.delete_one({"_id": entry["_id"]})  # something for the rebuild to write


WRITES = {
    "a saved build": lambda conn: rebuild(conn, today=TODAY),
    "a write of an input": lambda conn: store.add_category(conn, "Travel"),
    "bank balances": lambda conn: store.save_balances(conn, (), (BalanceRate("USD", Decimal("41.00"), TODAY),)),
    "a write that leaves the version": lambda conn: store.set_category_colour(conn, "Food", "#123456"),
}


@pytest.mark.parametrize("mark", MARKS)
@pytest.mark.parametrize("write", WRITES)
def test_every_place_that_writes_refuses_a_marked_store(conn, write, mark):
    _changed_build(conn)
    put_mark(conn, mark)
    before = whole_store(conn)
    with pytest.raises(marks.NotLive):
        WRITES[write](conn)
    assert whole_store(conn) == before
