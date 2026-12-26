"""The connection and `migrate` (MF-49/T2): what Firestore refuses, and one client per URL."""

import pytest
from pymongo import MongoClient, monitoring

from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.conftest import after_an_index_drop, is_firestore
from tests.core._builders import account, owner


def _drop_one_budget_index(conn) -> None:
    if "owners_one_budget" in conn.db.owners.index_information():
        conn.db.owners.drop_index("owners_one_budget")


def test_migrate_makes_no_partial_index(store_conn, store_url):
    _drop_one_budget_index(store_conn)
    try:
        mongo.migrate(store_url)
        partial = [
            (collection, name)
            for collection in store_conn.db.list_collection_names()
            for name, index in store_conn.db[collection].index_information().items()
            if "partialFilterExpression" in index
        ]
        assert partial == []
    finally:
        mongo.migrate(store_url)


def test_a_second_budget_owner_is_still_refused(store_conn, store_url):
    _drop_one_budget_index(store_conn)
    try:
        with pytest.raises(StoreRefused, match="owners_one_budget"):
            store.replace_imported(
                store_conn, owners=(owner("o"), owner("p")), accounts=(account(),), transactions=(), rules=(),
                rulings=(), categories=(), fx_rates=(), category_colours={})
        assert store_conn.db.owners.count_documents({}) == 0
    finally:
        mongo.migrate(store_url)


def test_connect_gives_one_client_per_url(mongo_db_url):
    other_url = f"{mongo_db_url}{'&' if '?' in mongo_db_url else '?'}appName=other"
    with mongo.connect(mongo_db_url) as first:
        pass
    with mongo.connect(mongo_db_url) as second:
        pass
    with mongo.connect(other_url) as other:
        pass
    assert first.client is second.client
    assert first.client.admin.command("ping")["ok"] == 1
    assert other.client is not first.client


class _Created(monitoring.CommandListener):
    """The collections whose `create` command succeeded."""

    def __init__(self) -> None:
        self._asked: dict[int, str] = {}
        self.names: set[str] = set()

    def started(self, event) -> None:
        if event.command_name == "create":
            self._asked[event.request_id] = event.command["create"]

    def succeeded(self, event) -> None:
        if event.command_name == "create":
            self.names.add(self._asked[event.request_id])

    def failed(self, event) -> None:
        pass


def test_migrate_creates_every_collection(store_conn, store_url, monkeypatch):
    created = _Created()
    try:
        for name in store_conn.db.list_collection_names():
            store_conn.db.drop_collection(name)
        with (
            MongoClient(store_url, tz_aware=False, event_listeners=[created]) as client,
            monkeypatch.context() as patched,
        ):
            patched.setattr(mongo, "_client", lambda url: client)
            after_an_index_drop(lambda: mongo.migrate(store_url))
        # Firestore does not list an empty collection, so there the answers to `create` are the evidence
        there = created.names if is_firestore(store_url) else set(store_conn.db.list_collection_names())
        assert sorted(set(mongo.COLLECTIONS) - there) == []
    finally:
        after_an_index_drop(lambda: mongo.migrate(store_url))
