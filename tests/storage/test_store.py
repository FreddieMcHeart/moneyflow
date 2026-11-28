"""The storage API picks its backend from the URL scheme or the connection type."""

import psycopg
import pytest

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
