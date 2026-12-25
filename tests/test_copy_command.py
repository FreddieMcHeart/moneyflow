"""`save-copy`, `load-copy` and `not-live`, through the real main(). Made-up data only."""

import stat
from datetime import date

import pytest
from pymongo.collection import Collection
from pymongo.errors import BulkWriteError, NetworkTimeout

from moneyflow import __main__ as cli
from moneyflow.services.demo import load_demo
from tests.copy_helpers import (
    ADDRESS, PASSPHRASE, lines_of, mark_of, put_mark, seal, whole_store, wipe,
)

SECRET_NAME = "Secret Bakery of Kim"


@pytest.fixture
def conn(store_conn):
    load_demo(store_conn, date(2026, 2, 10))
    return store_conn


@pytest.fixture
def command(store_url, capsys, monkeypatch):
    monkeypatch.setenv("MONEYFLOW_COPY_PASSPHRASE", PASSPHRASE)

    def run(*argv):
        capsys.readouterr()
        try:
            code = cli.main([*argv, "--db", store_url])
        except SystemExit as stop:
            code = stop.code
        out, err = capsys.readouterr()
        return code, out, err

    return run


@pytest.fixture
def path(tmp_path):
    return tmp_path / "store.copy"


def _one_line(err: str) -> None:
    assert len(err.strip().splitlines()) == 1 and "Traceback" not in err, err


def test_save_and_load_a_store(conn, command, path):
    held = whole_store(conn)
    assert command("save-copy", str(path))[0] == 0
    assert path.is_file() and stat.S_IMODE(path.stat().st_mode) == 0o600
    wipe(conn)
    assert command("load-copy", str(path))[0] == 0
    assert whole_store(conn, marks=False) == held
    assert mark_of(conn) is not None and mark_of(conn)["live_at"] is None


def test_load_with_live_leaves_no_mark(conn, command, path):
    held = whole_store(conn)
    seal(path, lines_of(conn))
    wipe(conn)
    assert command("load-copy", str(path), "--live")[0] == 0
    assert whole_store(conn) == held


@pytest.mark.parametrize("value", [None, ""], ids=["not set", "empty"])
@pytest.mark.parametrize("argv", [("save-copy",), ("load-copy",), ("load-copy", "--check")],
                         ids=["save", "load", "check"])
def test_without_the_passphrase_the_exit_is_2(conn, command, path, monkeypatch, argv, value):
    if value is None:
        monkeypatch.delenv("MONEYFLOW_COPY_PASSPHRASE")
    else:
        monkeypatch.setenv("MONEYFLOW_COPY_PASSPHRASE", value)
    before = whole_store(conn)
    code, _, err = command(argv[0], str(path), *argv[1:])
    assert code == 2
    _one_line(err)
    assert "MONEYFLOW_COPY_PASSPHRASE" in err
    assert whole_store(conn) == before and not path.exists()


def test_save_to_a_file_that_exists_exits_1(conn, command, path):
    path.write_bytes(b"keep me")
    code, _, err = command("save-copy", str(path))
    assert code == 1
    _one_line(err)
    assert path.read_bytes() == b"keep me"


def test_load_into_a_store_with_documents_exits_1(conn, command, path):
    seal(path, lines_of(conn))
    before = whole_store(conn)
    code, _, err = command("load-copy", str(path))
    assert code == 1
    _one_line(err)
    assert whole_store(conn) == before


def test_save_names_an_unknown_collection(conn, command, path):
    conn.db.strange_things.insert_one({"_id": 1})
    try:
        code, _, err = command("save-copy", str(path))
        assert code == 1
        _one_line(err)
        assert "strange_things" in err and not path.exists()
    finally:
        conn.db.drop_collection("strange_things")


@pytest.mark.parametrize("error", [
    BulkWriteError({"writeErrors": [{"code": 11000, "errmsg": SECRET_NAME, "op": {"name": SECRET_NAME}}]}),
    NetworkTimeout(SECRET_NAME),
], ids=["a refused document", "a lost connection"])
def test_an_error_of_the_database_is_one_line_without_the_document(conn, command, path, monkeypatch, error):
    seal(path, lines_of(conn))
    wipe(conn)

    def refuse(self, *args, **kwargs):
        raise error

    monkeypatch.setattr(Collection, "insert_many", refuse)
    code, out, err = command("load-copy", str(path))
    assert code == 1
    _one_line(err)
    assert type(error).__name__ in err and SECRET_NAME not in out + err
    assert mark_of(conn, "loading") is not None


def test_check_exits_0_when_equal_and_1_with_counts_when_not(conn, command, path):
    conn.db.categories.insert_one({"_id": SECRET_NAME, "name": SECRET_NAME})
    seal(path, lines_of(conn))
    before = whole_store(conn)
    assert command("load-copy", str(path), "--check")[0] == 0
    assert whole_store(conn) == before
    conn.db.categories.delete_one({"_id": SECRET_NAME})
    before = whole_store(conn)
    code, out, err = command("load-copy", str(path), "--check")
    assert code == 1
    assert "categories" in out + err and "1" in out + err
    assert SECRET_NAME not in out + err
    assert whole_store(conn) == before


def test_the_passphrase_is_in_no_output(conn, command, path, monkeypatch):
    said = []

    def run(expected, *argv):
        code, out, err = command(*argv)
        assert code == expected, (argv, err)
        said.append(out + err)

    run(0, "save-copy", str(path))
    run(1, "save-copy", str(path))
    run(1, "load-copy", str(path))
    run(0, "load-copy", str(path), "--check")
    wrong = "another-made-up-passphrase"
    monkeypatch.setenv("MONEYFLOW_COPY_PASSPHRASE", wrong)
    run(1, "load-copy", str(path), "--check")
    assert PASSPHRASE not in "".join(said) and wrong not in "".join(said)
    assert PASSPHRASE.encode() not in path.read_bytes()


# ---------------------------------------------------------------- not-live


def test_not_live_without_an_address(conn, command):
    assert command("not-live")[0] == 0
    found = mark_of(conn)
    assert found is not None and found["live_at"] is None and found["since"] is not None


def test_not_live_with_an_address(conn, command):
    assert command("not-live", "--address", ADDRESS)[0] == 0
    found = mark_of(conn)
    assert found is not None and found["live_at"] == ADDRESS


@pytest.mark.parametrize("address", ["http://moneyflow.example.com", "javascript:alert(1)", "moneyflow.example.com", "https://["],
                         ids=["http", "javascript", "no scheme", "no host"])
def test_not_live_takes_only_an_https_address(conn, command, address):
    code, _, err = command("not-live", "--address", address)
    assert code == 1
    _one_line(err)
    assert mark_of(conn) is None


def test_not_live_undo_removes_the_mark(conn, command):
    before = whole_store(conn)
    put_mark(conn, live_at=ADDRESS)
    assert command("not-live", "--undo")[0] == 0
    assert whole_store(conn) == before


def test_undo_does_not_say_open_when_a_load_did_not_finish(conn, command):
    put_mark(conn)
    put_mark(conn, "loading")
    code, out, err = command("not-live", "--undo")
    assert code == 1 and "open to changes" not in out
    _one_line(err)
    assert "didn't finish" in err and mark_of(conn, "loading") is not None


def test_migrate_works_on_a_marked_store(conn, command):
    put_mark(conn)
    before = whole_store(conn)
    assert command("migrate")[:2] == (0, "migrated\n")
    assert whole_store(conn) == before
