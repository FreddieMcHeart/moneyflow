"""Holes of the input and output of the `entries` command (review of MF-48/T4, point 7).

Synthetic data only. These pass on the code as it is; each was seen to fail with its guard broken by hand.
"""

from moneyflow import __main__ as cli
from tests.test_entries_command import (  # noqa: F401 - the fixtures
    ENTRIES, conn, done, everything, no_network, refused, run, the_day, url, write_file,
)

OWNER = '{"id": "q", "display": "Q", "counterparty_strings": [], "budget": %s}'


def check(conn, run, write_file, data: bytes, *words):
    before = everything(conn)
    refused(conn, run("set", "owner", write_file(data)), *words, before=before)


def test_nan_and_infinity(conn, run, write_file):
    for constant in ("NaN", "Infinity", "-Infinity"):
        check(conn, run, write_file, (OWNER % constant).encode(), "broken JSON", "NaN and Infinity")


def test_a_repeated_key(conn, run, write_file):
    data = (OWNER % 'false, "budget": true').encode()
    check(conn, run, write_file, data, "a key is repeated")


def test_a_number_with_thousands_of_digits(conn, run, write_file):
    check(conn, run, write_file, (OWNER % ("9" * 5000)).encode(), "a number is too long")


def test_a_file_that_is_not_utf8(conn, run, write_file):
    check(conn, run, write_file, (OWNER % "false").replace("Q", "Я").encode("cp1251"), "not UTF-8")


def test_db_before_the_action_wins_when_none_is_after_it(conn, url, monkeypatch, capsys):
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", "not-a-database-url")
    assert cli.main(["entries", "--db", url, "list", "owner"]) == 0
    assert '"id": "o"' in capsys.readouterr().out


def test_a_refusal_with_a_line_break_is_one_line(conn, run, write_file):
    before = everything(conn)
    code, out, err = run("remove", "owner", "a\nb")
    assert (code, out, err) == (1, "", "no owner entry: a b\n")
    assert everything(conn) == before


def test_a_key_with_a_line_break_is_printed_on_one_line(conn, run, write_file):
    entry = ENTRIES["owner"] | {"id": "q\nsecond"}
    code, out, err = run("set", "owner", write_file(entry))
    assert (code, err) == (0, ""), (code, out, err)
    assert out.splitlines()[0] == "change 1: owner q second" and len(out.splitlines()) == 2
