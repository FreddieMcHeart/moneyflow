"""DB fixtures: a real Postgres at MONEYFLOW_TEST_DATABASE_URL. Unset means FAIL, never skip."""

import os
import re
from urllib.parse import urlsplit

import pytest
from psycopg.conninfo import conninfo_to_dict
from pymongo.uri_parser import parse_uri

from moneyflow.storage import db, mongo

_TABLES = "plan_lines, fx_rates, month_summaries, ledger_entries, rulings, rules, categories, people, transactions, accounts, owners"


def require_test_db(url: str) -> None:
    """The fixture creates and drops databases from this one: refuse any database whose name does not end in "_test"."""
    name = str(conninfo_to_dict(url).get("dbname", ""))
    if not name.endswith("_test"):
        pytest.fail(f"refusing to run tests from database {name!r}: its name does not end in '_test'")


def require_test_mongo(url: str) -> None:
    """The fixture drops collections of this database: refuse any database whose name does not end in "_test"."""
    name = parse_uri(url)["database"] or ""
    if not name.endswith("_test"):
        pytest.fail(f"refusing to run tests on mongo database {name!r}: its name does not end in '_test'")


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # exists, owned by someone else
    return True


def drop_stale_databases(admin, base: str) -> None:
    """Drop `<base>_<pid>_test` databases left behind by a worker that was killed before its teardown."""
    pattern = re.compile(rf"{re.escape(base)}_(\d+)_test")
    for row in admin.execute("select datname from pg_database").fetchall():
        name = row["datname"]
        match = pattern.fullmatch(name)
        if match and not _pid_alive(int(match.group(1))):
            admin.execute(f'drop database if exists "{name}" with (force)')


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
    postgres = _needing(items, {"conn", "db_url", "store_conn", "store_url"})
    if postgres and not os.environ.get("MONEYFLOW_TEST_DATABASE_URL"):
        pytest.exit(
            f"MONEYFLOW_TEST_DATABASE_URL is not set: {postgres} collected tests need a real Postgres "
            "(postgresql://.../moneyflow_test on mf-pg 5433, see AGENTS.md 'Local Postgres'). DB tests never skip.",
            returncode=1,
        )
    mongo_needing = _needing(items, {"store_conn", "store_url", "mongo_conn", "mongo_db_url"})
    if mongo_needing and not os.environ.get("MONEYFLOW_TEST_MONGO_URL"):
        pytest.exit(
            f"MONEYFLOW_TEST_MONGO_URL is not set: {mongo_needing} collected tests need a real MongoDB "
            "(mongodb://.../moneyflow_test on mf-mongo 27019, see AGENTS.md 'Local MongoDB'). DB tests never skip.",
            returncode=1,
        )


@pytest.fixture(scope="session")
def db_url():
    """One database per pytest process, created from the configured one and dropped after.

    The mutation gate runs several full suites at once; on one shared database they truncate each other's rows and
    a broken run is counted as a killed mutant.
    """
    url = os.environ.get("MONEYFLOW_TEST_DATABASE_URL")
    if not url:
        pytest.fail("MONEYFLOW_TEST_DATABASE_URL is not set: DB tests need a real Postgres, they never skip")
    require_test_db(url)
    base = str(conninfo_to_dict(url)["dbname"])
    name = f"{base.removesuffix('_test')}_{os.getpid()}_test"
    with db.connect(url) as admin:
        drop_stale_databases(admin, base.removesuffix("_test"))
        admin.execute(f'drop database if exists "{name}" with (force)')
        admin.execute(f'create database "{name}"')
    own = urlsplit(url)._replace(path=f"/{name}").geturl()  # a URL, not a DSN: SQLAlchemy reads it too
    db.migrate(own)
    yield own
    with db.connect(url) as admin:
        admin.execute(f'drop database "{name}" with (force)')


@pytest.fixture
def conn(db_url):
    with db.connect(db_url) as connection:
        connection.execute(f"truncate {_TABLES}")
        yield connection


def _drop_collections(url: str) -> None:
    from moneyflow.storage import mongo

    with mongo.connect(url) as store:
        for name in store.db.list_collection_names():
            store.db.drop_collection(name)


@pytest.fixture(scope="session")
def mongo_db_url():
    """One MongoDB database per pytest process, named like db_url's copy; its collections are dropped before and after."""
    from moneyflow.storage import mongo

    url = os.environ.get("MONEYFLOW_TEST_MONGO_URL")
    if not url:
        pytest.fail("MONEYFLOW_TEST_MONGO_URL is not set: Mongo tests need a real MongoDB, they never skip")
    require_test_mongo(url)
    base = str(parse_uri(url)["database"])
    name = f"{base.removesuffix('_test')}_{os.getpid()}_test"
    own = urlsplit(url)._replace(path=f"/{name}").geturl()  # the query (directConnection) stays
    with mongo.connect(url) as admin:
        drop_stale_mongo_databases(admin.client, base.removesuffix("_test"))
    _drop_collections(own)
    mongo.migrate(own)
    yield own
    _drop_collections(own)


@pytest.fixture
def mongo_conn(mongo_db_url):
    from moneyflow.storage import mongo

    with mongo.connect(mongo_db_url) as store:
        for name in mongo.COLLECTIONS:
            store.db[name].delete_many({})
        yield store


@pytest.fixture(params=["pg", "mongo"])
def store_conn(request):
    """The same test on both backends."""
    return request.getfixturevalue("conn" if request.param == "pg" else "mongo_conn")


@pytest.fixture
def store_url(store_conn, request):
    """The URL of the database `store_conn` is connected to: the same test, once per backend."""
    return request.getfixturevalue("mongo_db_url" if isinstance(store_conn, mongo.MongoStore) else "db_url")
