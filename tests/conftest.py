"""DB fixtures: a real MongoDB at MONEYFLOW_TEST_MONGO_URL. Unset means FAIL, never skip."""

import os
import re
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import pytest
from pymongo.errors import OperationFailure
from pymongo.uri_parser import parse_uri

from moneyflow.storage import mongo

def is_firestore(url: str) -> bool:
    return (urlsplit(url).hostname or "").endswith(".firestore.goog")


def is_test_database(url: str) -> bool:
    """Whether the database name ends in "_test" or "-test": a Firestore name can't have "_"."""
    return (parse_uri(url)["database"] or "").endswith(("_test", "-test"))


def require_test_mongo(url: str) -> None:
    """The fixture drops collections of this database: refuse a name that does not end in "_test" or "-test"."""
    if not is_test_database(url):
        name = parse_uri(url)["database"] or ""
        pytest.fail(f"refusing to run tests on mongo database {name!r}: its name does not end in '_test' or '-test'")


def wait_for_indexes(collection, names) -> dict:
    """`index_information()` of the collection; on Firestore, read again until it lists `names` (10 minutes at most)."""
    deadline = time.monotonic() + 600
    while True:
        indexes = collection.index_information()
        if set(names) <= set(indexes) or time.monotonic() > deadline:
            return indexes
        if not is_firestore(os.environ["MONEYFLOW_TEST_MONGO_URL"]):
            return indexes
        time.sleep(10)


def after_an_index_drop[T](migrate: Callable[[], T]) -> T:
    """`migrate()`; on Firestore, again while a dropped index is still being deleted (10 minutes at most)."""
    deadline = time.monotonic() + 600
    while True:
        try:
            return migrate()
        except OperationFailure as error:
            being_deleted = error.code == 86 and "being deleted" in str(error)
            if not being_deleted or not is_firestore(os.environ["MONEYFLOW_TEST_MONGO_URL"]) or time.monotonic() > deadline:
                raise
        time.sleep(10)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # exists, owned by someone else
    return True


def drop_stale_mongo_databases(client, base: str) -> None:
    """Drop `<base>_<pid>_test` MongoDB databases left behind by a worker that was killed before its teardown."""
    pattern = re.compile(rf"{re.escape(base)}_(\d+)_test")
    for name in client.list_database_names():
        match = pattern.fullmatch(name)
        if match and not _pid_alive(int(match.group(1))):
            client.drop_database(name)


def _needing(items, names: set[str]) -> int:
    return sum(1 for item in items if names & set(item.fixturenames))


def pytest_collection_modifyitems(config, items):
    """Refuse the whole run once when DB tests are collected and their database is not configured."""
    mongo_needing = _needing(items, {"store_conn", "store_url", "mongo_conn", "mongo_db_url"})
    if mongo_needing and not os.environ.get("MONEYFLOW_TEST_MONGO_URL"):
        pytest.exit(
            f"MONEYFLOW_TEST_MONGO_URL is not set: {mongo_needing} collected tests need a real MongoDB "
            "(mongodb://.../moneyflow_test on mf-mongo 27019, see AGENTS.md 'Local MongoDB'). DB tests never skip.",
            returncode=1,
        )


def _drop_collections(url: str) -> None:
    from moneyflow.storage import mongo

    with mongo.connect(url) as store:
        for name in store.db.list_collection_names():
            store.db.drop_collection(name)


def run_database(url: str) -> str:
    """The URL of this run's database. MongoDB: `<base>_<pid>_test`, after dropping those of dead processes.

    Firestore: the one database of the URL, and no database is dropped.
    """
    if is_firestore(url):
        return url
    base = str(parse_uri(url)["database"])
    name = f"{base.removesuffix('_test')}_{os.getpid()}_test"
    with mongo.connect(url) as admin:
        drop_stale_mongo_databases(admin.client, base.removesuffix("_test"))
    return urlsplit(url)._replace(path=f"/{name}").geturl()  # the query (directConnection) stays


@pytest.fixture(scope="session")
def mongo_db_url():
    """One database per pytest process (see `run_database`); its collections are dropped before and after."""
    from moneyflow.storage import mongo

    url = os.environ.get("MONEYFLOW_TEST_MONGO_URL")
    if not url:
        pytest.fail("MONEYFLOW_TEST_MONGO_URL is not set: Mongo tests need a real MongoDB, they never skip")
    require_test_mongo(url)
    own = run_database(url)
    _drop_collections(own)
    mongo.migrate(own)
    yield own
    _drop_collections(own)


@pytest.fixture
def mongo_conn(mongo_db_url):
    from moneyflow.storage import mongo

    with mongo.connect(mongo_db_url) as store:
        for name in (*mongo.COLLECTIONS, "people"):  # "people": left by the move tool's tests (MF-36), no longer a collection
            store.db[name].delete_many({})
        yield store


@pytest.fixture
def store_conn(mongo_conn):
    """The MongoDB store."""
    return mongo_conn


@pytest.fixture
def store_url(store_conn, mongo_db_url):
    """The URL of the database `store_conn` is connected to."""
    return mongo_db_url
