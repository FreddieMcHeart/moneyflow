import os
import subprocess
import sys

import pytest
from pymongo.uri_parser import parse_uri

from moneyflow.storage import mongo
from tests import conftest
from tests.conftest import is_firestore, require_test_mongo, run_database


def _dead_pid() -> int:
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def _exists(store, name: str) -> bool:
    return name in store.client.list_database_names()


def test_session_start_drops_per_pid_mongo_databases_of_dead_workers(mongo_db_url, monkeypatch):
    url = os.environ["MONEYFLOW_TEST_MONGO_URL"]
    if is_firestore(url):
        # one database for every run: the start drops none, and a child run would drop this run's collections
        monkeypatch.setattr(conftest, "drop_stale_mongo_databases", lambda *_: pytest.fail("a database was dropped"))
        assert run_database(url) == url
        return
    base = str(parse_uri(url)["database"]).removesuffix("_test")
    stale, unrelated = f"{base}_{_dead_pid()}_test", f"{base}_notapid_test"
    with mongo.connect(url) as admin:
        for name in (stale, unrelated):
            admin.client[name].marker.insert_one({"_id": 1})
    try:
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests/storage/test_mongo_ledger.py::test_no_float_in_any_stored_document"],
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            text=True,
        )
        assert run.returncode == 0, run.stdout[-500:]
        with mongo.connect(url) as admin:
            assert not _exists(admin, stale), "stale per-pid mongo database survived session start"
            assert _exists(admin, unrelated), "a database that is not <base>_<pid>_test was dropped"
    finally:
        with mongo.connect(url) as admin:
            for name in (stale, unrelated):
                admin.client.drop_database(name)


def _refused(name: str) -> bool:
    try:
        require_test_mongo(f"mongodb://127.0.0.1/{name}")
    except pytest.fail.Exception:
        return True
    return False


def test_the_guard_takes_a_firestore_test_name():
    names = ("moneyflow-test", "moneyflow_test", "moneyflow", "moneyflow_dev", "moneyflow-dev")
    assert {name: _refused(name) for name in names} == {
        "moneyflow-test": False, "moneyflow_test": False, "moneyflow": True, "moneyflow_dev": True,
        "moneyflow-dev": True,
    }
