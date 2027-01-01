"""The `access list` and `access set` commands (MF-57/T1). Made-up addresses only."""

import pytest

from moneyflow import __main__ as cli
from tests.copy_helpers import put_mark, whole_store

A, B, C = "a@example.com", "b@example.com", "c@example.com"


@pytest.fixture
def command(store_url, capsys, monkeypatch):
    for name in ("K_SERVICE", "CLOUD_RUN_JOB"):
        monkeypatch.delenv(name, raising=False)

    def run(*argv):
        capsys.readouterr()
        try:
            code = cli.main(["access", *argv, "--db", store_url])
        except SystemExit as stop:
            code = stop.code
        out, err = capsys.readouterr()
        return code, out, err

    return run


def records(conn) -> list[tuple]:
    found = conn.db.changes.find().sort("_id", 1)
    return [(r["who"], r["action"], r["target"], r["old"], r["new"]) for r in found]


def test_list_with_nothing_stored_says_so(command):
    assert command("list") == (0, "no roles are stored\n", "")


def test_list_prints_the_people_sorted_by_address(command):
    for email, role in ((C, "owner"), (A, "editor"), (B, "closed")):
        command("set", email, role)
    assert command("list") == (0, f"{A}: editor\n{B}: closed\n{C}: owner\n", "")


def test_set_prints_none_as_the_old_role_and_records_the_command_line(command, store_conn):
    assert command("set", A, "owner") == (0, f"{A}: none -> owner\n", "")
    assert records(store_conn) == [("command line", "access.role", A, None, "owner")]


def test_set_prints_the_old_and_the_new_role(command):
    command("set", A, "owner")
    command("set", B, "owner")
    assert command("set", A, "editor") == (0, f"{A}: owner -> editor\n", "")


@pytest.mark.parametrize("role", ["editor", "closed"])
def test_a_first_change_that_stores_no_owner_is_refused(command, store_conn, role):
    assert command("set", A, role) == (1, "", "name an owner first\n")
    assert whole_store(store_conn) == {}


@pytest.mark.parametrize("role", ["editor", "closed"])
def test_lowering_the_last_owner_is_refused(command, store_conn, role):
    command("set", A, "owner")
    command("set", B, "editor")
    before = whole_store(store_conn)
    assert command("set", A, role) == (1, "", "at least one owner must stay\n")
    assert before != {}
    assert whole_store(store_conn) == before


@pytest.mark.parametrize("others", [(), ((B, "editor"), (C, "closed"))], ids=["one-person", "several"])
def test_the_same_role_again_says_nothing_to_change(command, store_conn, others):
    for email, role in ((A, "owner"), *others):
        command("set", email, role)
    before = whole_store(store_conn)
    assert command("set", A, "owner") == (0, f"{A}: owner, nothing to change\n", "")
    assert before != {}
    assert whole_store(store_conn) == before


def test_an_address_in_upper_case_is_stored_and_printed_in_lower_case(command):
    assert command("set", "  A@Example.COM ", "owner") == (0, f"{A}: none -> owner\n", "")
    assert command("set", A.upper(), "owner") == (0, f"{A}: owner, nothing to change\n", "")
    assert command("list") == (0, f"{A}: owner\n", "")


@pytest.mark.parametrize("email", ["a.example.com", "a @example.com", "@example.com"])
def test_a_text_that_is_no_address_is_refused(command, store_conn, email):
    assert command("set", email, "owner") == (1, "", "not an email address\n")
    assert whole_store(store_conn) == {}


def test_a_role_outside_the_three_is_a_usage_error_that_stores_nothing(command):
    command("set", A, "owner")
    code, out, err = command("set", B, "waiting")
    assert (code, out) == (2, "")
    assert "invalid choice" in err
    assert command("list") == (0, f"{A}: owner\n", "")


def test_set_on_a_copy_is_refused(command, store_conn):
    put_mark(store_conn)
    before = whole_store(store_conn)
    assert command("set", A, "owner") == (1, "", "This is a copy, changes are off\n")
    assert whole_store(store_conn) == before
