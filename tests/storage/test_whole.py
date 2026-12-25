"""storage.whole: read, fill and empty the whole store."""

from datetime import date

import pytest

from moneyflow.services.demo import load_demo
from moneyflow.storage import mongo, whole
from tests.copy_helpers import MARKS, canonical, put_mark, whole_store


@pytest.fixture
def conn(store_conn):
    load_demo(store_conn, date(2026, 2, 10))
    return store_conn


def _texts(documents) -> dict[str, list[str]]:
    return {name: sorted(map(canonical, found)) for name, found in documents.items() if found}


def test_read_all_gives_every_document_without_the_marks(conn):
    expected = whole_store(conn)
    for mark in MARKS:
        put_mark(conn, mark)
    assert _texts(whole.read_all(conn)) == expected


def test_read_all_stops_on_a_collection_it_does_not_know(conn):
    conn.db.strange_things.insert_one({"_id": 1})
    try:
        with pytest.raises(whole.UnknownCollection, match="strange_things"):
            whole.read_all(conn)
    finally:
        conn.db.drop_collection("strange_things")


def test_an_empty_people_collection_does_not_stop_the_read(conn):
    expected = whole_store(conn)
    conn.db.create_collection("people")
    try:
        assert _texts(whole.read_all(conn)) == expected
        conn.db.people.insert_one({"_id": "Kim"})
        with pytest.raises(whole.UnknownCollection, match="people"):
            whole.read_all(conn)
    finally:
        conn.db.drop_collection("people")


def test_fill_writes_more_than_one_batch(store_conn):
    documents = [{"_id": f"demo-{i}", "name": "Kim"} for i in range(1201)]
    whole.fill(store_conn, {"transactions": documents})
    assert store_conn.db.transactions.count_documents({}) == 1201


def test_empty_deletes_every_document_and_keeps_the_indexes(conn):
    whole.empty(conn)
    assert whole_store(conn) == {}
    assert "plan_lines_key" in conn.db.plan_lines.index_information()


def test_has_indexes_after_migrate_and_not_after_one_is_dropped(store_conn, store_url):
    assert whole.has_indexes(store_conn) is True
    store_conn.db.plan_lines.drop_index("plan_lines_key")
    try:
        assert whole.has_indexes(store_conn) is False
    finally:
        mongo.migrate(store_url)
