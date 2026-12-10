"""The storage API picks its backend from the URL scheme."""

import pytest

from moneyflow.core.names import NameChange
from moneyflow.storage import mongo, store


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


def test_counts_of_a_mongo_store_name_every_collection(mongo_conn):
    assert store.counts(mongo_conn) == dict.fromkeys(mongo.COLLECTIONS, 0)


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


@pytest.mark.parametrize("scheme", ["postgresql", "postgres"])
def test_postgres_url_is_refused_naming_the_scheme(scheme):
    with pytest.raises(ValueError) as refusal:
        store.connect(f"{scheme}://u@h/db?connect_timeout=1")
    assert scheme in str(refusal.value)
