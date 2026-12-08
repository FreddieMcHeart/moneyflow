"""The storage API picks its backend from the URL scheme or the connection type."""

import psycopg
import pytest

from moneyflow.core.names import NameChange
from moneyflow.storage import mongo, store


def test_postgres_url_connects_to_postgres(db_url):
    with store.connect(db_url) as connection:
        assert isinstance(connection, psycopg.Connection)


def test_mongo_url_connects_to_mongo(mongo_db_url):
    with store.connect(mongo_db_url) as connection:
        assert isinstance(connection, mongo.MongoStore)


@pytest.mark.parametrize("url", ["ftp://user:hunter2@host/db", "hunter2-not-a-url"])
def test_unknown_scheme_is_refused_without_the_url(url):
    with pytest.raises(ValueError, match="unsupported storage scheme") as refusal:
        store.connect(url)
    assert "hunter2" not in str(refusal.value)
    with pytest.raises(ValueError, match="unsupported storage scheme"):
        store.migrate(url)


def test_unknown_scheme_message_names_only_the_scheme():
    with pytest.raises(ValueError) as refusal:
        store.connect("ftp://user:hunter2@host/db")
    assert str(refusal.value) == "unsupported storage scheme 'ftp'"


def test_migrate_dispatches_by_scheme(mongo_conn, mongo_db_url, db_url):
    for name in mongo_conn.db.list_collection_names():
        mongo_conn.db.drop_collection(name)
    store.migrate(mongo_db_url)
    assert "plan_lines_key" in mongo_conn.db.plan_lines.index_information()
    store.migrate(db_url)


def test_counts_of_a_mongo_store_name_every_collection(mongo_conn):
    assert store.counts(mongo_conn) == dict.fromkeys(mongo.COLLECTIONS, 0)


def test_counts_refuses_postgres(conn):
    with pytest.raises(TypeError, match="counts needs a MongoDB store"):
        store.counts(conn)


# MF-18: category edits need MongoDB (Fork 4)

_EDITS = [
    ("add_category", ("Alpha",)),
    ("rename_category", ("Alpha", "Beta")),
    ("remove_category", ("Alpha",)),
    ("add_subcategory", ("Alpha", "Spare")),
    ("rename_subcategory", ("Alpha", "Spare", "Extra")),
    ("remove_subcategory", ("Alpha", "Spare")),
]


@pytest.mark.parametrize(("function", "args"), _EDITS, ids=[name for name, _ in _EDITS])
def test_postgres_refuses_every_category_edit(conn, function, args):
    with pytest.raises(NotImplementedError, match="category edits need MongoDB"):
        getattr(store, function)(conn, *args)


def test_postgres_writes_nothing_when_it_refuses_an_edit(conn):
    before = conn.execute("select count(*) as n from categories").fetchone()["n"]
    with pytest.raises(NotImplementedError):
        store.add_category(conn, "Alpha")
    assert conn.execute("select count(*) as n from categories").fetchone()["n"] == before


def test_postgres_loads_no_subcategories_and_no_name_changes(conn):
    assert store.load_subcategories(conn) == ()
    assert store.load_name_changes(conn) == ()


def test_category_edits_dispatch_to_mongo(mongo_conn):
    for name in ("subcategories", "name_changes"):
        mongo_conn.db[name].delete_many({})
    store.add_category(mongo_conn, "Alpha")
    store.add_subcategory(mongo_conn, "Alpha", "Spare")
    assert [(c, n) for c, n, _ in store.load_subcategories(mongo_conn)] == [("Alpha", "Spare")]
    store.rename_subcategory(mongo_conn, "Alpha", "Spare", "Extra")
    assert [(c, n) for c, n, _ in store.load_subcategories(mongo_conn)] == [("Alpha", "Extra")]
    store.remove_subcategory(mongo_conn, "Alpha", "Extra")
    assert store.load_subcategories(mongo_conn) == ()
    store.rename_category(mongo_conn, "Alpha", "Beta")
    store.remove_category(mongo_conn, "Beta")
    assert store.load_name_changes(mongo_conn) == (
        NameChange(1, "Alpha", "Spare", "Alpha", "Extra"), NameChange(2, "Alpha", None, "Beta", None), NameChange(3, "Beta", None, None, None),
    )
    for name in ("subcategories", "name_changes"):
        mongo_conn.db[name].delete_many({})
