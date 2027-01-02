"""The `bank-load` command: its exit codes, its tokens and its log (MF-54/T2). The bank and the clock are fakes."""

import json
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest

from moneyflow import __main__ as cli
from moneyflow import bank_load_cli
from moneyflow.adapters import rates
from moneyflow.storage import store
from tests.bank_load_fakes import (
    ANNA_TOKEN, BOB, BOB_TOKEN, CARD, FOP, FOP_DESCRIPTION, SECOND, START, TOKENS, FakeBank, FakeClock, item, seed,
    status, status_of, stored,
)
from tests.services.test_bank_import import Pages


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def bank(clock):
    return FakeBank(clock)


@pytest.fixture
def conn(store_conn, monkeypatch, clock, bank):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    monkeypatch.setattr(bank_load_cli, "ask_bank", bank)
    monkeypatch.setattr(bank_load_cli, "CLOCK", clock.clock())
    monkeypatch.setattr(rates, "fetch_url", Pages())
    for name in ("K_SERVICE", "CLOUD_RUN_JOB"):
        monkeypatch.delenv(name, raising=False)
    for name, value in TOKENS.items():
        monkeypatch.setenv(name, value)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


@pytest.fixture
def load(conn, store_url):
    def run(*argv: str) -> int:
        try:
            return cli.main(["bank-load", *argv, "--db", store_url])
        except SystemExit as stop:
            return stop.code

    return run


def ago(**span) -> datetime:
    return START - timedelta(**span)


def document(conn):
    return store.load_bank_load(conn)


def transfer(id: str = "transfer-1") -> dict:
    return item(id, ago(days=5), -10000, "to partner")


# ---------------------------------------------------------------- 28: exit codes


def test_a_good_run_exits_0(conn, bank, load):
    bank.add(CARD, item("card-1", ago(days=2)))
    assert load() == 0
    assert stored(conn, "card-1") is not None
    assert document(conn).state == "done"
    assert {r.timeout for r in bank.requests} == {30}


def test_from_and_answer_within_reach_the_bank(conn, bank, load):
    assert load(f"--from={CARD}=2026-01-01", "--answer-within", "7") == 0
    assert bank.statements(CARD)[0].start == datetime(2026, 1, 1, tzinfo=UTC)
    assert {r.timeout for r in bank.requests} == {7}


def test_a_run_with_a_held_row_exits_0(conn, bank, load):
    bank.add(CARD, transfer())
    assert load() == 0
    assert [row.id for row, _ in document(conn).held] == ["transfer-1"]


def test_a_failed_run_exits_1(conn, bank, load):
    bank.hook = lambda request: status(401)
    assert load() == 1
    assert (document(conn).state, document(conn).error) == ("failed", "token_refused")


def test_a_run_that_lost_its_lock_exits_1(conn, bank, load, capsys):
    def takes_over(request) -> None:
        conn.db.build_state.update_one({"_id": "bank_load"}, {"$set": {"run": "r-other"}})

    bank.hook = takes_over
    assert load() == 1
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["code"] == "load_lost"
    assert (document(conn).run, document(conn).state) == ("r-other", "going")


def test_a_missing_token_exits_2_before_the_lock(conn, bank, load, monkeypatch, capsys):
    monkeypatch.delenv("TOKEN_BOB")
    assert load() == 2
    assert "TOKEN_BOB" in capsys.readouterr().err
    assert (bank.requests, document(conn)) == ([], None)


@pytest.mark.parametrize("options", [
    ["--from=acc-nobody=2026-01-01"], [f"--from={CARD}=soon"], [f"--from={CARD}"], ["--exclude=no-value"],
    ["--white-card=no-value"], ["--counted-on=no-value"],
], ids=["unknown-account", "bad-day", "no-day", "bad-exclude", "bad-white-card", "bad-counted-on"])
def test_a_wrong_option_exits_2(conn, bank, load, options, capsys):
    assert load(*options) == 2
    assert capsys.readouterr().err.strip()
    assert (bank.requests, document(conn)) == ([], None)


def test_while_another_load_is_going_it_exits_3(conn, bank, load):
    going = {"_id": "bank_load", "run": "r-other", "state": "going", "by": "button",
             "alive_until": (START + timedelta(minutes=3)).replace(tzinfo=None), "marks": [], "held": []}
    conn.db.build_state.insert_one(going)
    assert load() == 3
    assert bank.requests == []
    assert conn.db.build_state.find_one({"_id": "bank_load"}) == going


def test_held_only_needs_no_token_and_an_option_replaces_the_other_answer(conn, clock, bank, load, monkeypatch):
    """Review focus 2 from the command: spending first, the income after it, then `--held-only --exclude`."""
    bank.add(CARD, transfer(), transfer("transfer-2"))
    assert load("--white-card=transfer-1=food", "--white-card=transfer-2=food") == 0
    assert status_of(conn, "transfer-1") == "kept"
    clock.later(days=1)
    bank.add(BOB, item("arrived-1", ago(days=5), 10000, "from orig"))
    assert load() == 0
    assert [(row.id, reason) for row, reason in document(conn).held] == [("arrived-1", "second_side_late")]

    for name in TOKENS:
        monkeypatch.delenv(name)
    bank.requests.clear()
    assert load("--held-only", "--exclude=transfer-1=cross-owner-unpaired") == 0
    assert bank.requests == []
    assert document(conn).held == ()
    assert conn.db.rulings.find_one({"_id": "white_card:transfer-1"}) is None
    assert (status_of(conn, "transfer-1"), status_of(conn, "arrived-1")) == ("excluded", "excluded")
    assert status_of(conn, "transfer-2") == "kept"
    assert conn.db.rulings.find_one({"_id": "white_card:transfer-2"}) is not None


# ---------------------------------------------------------------- 29: the tokens


def test_a_token_with_a_line_end_is_sent_without_it(conn, bank, load, monkeypatch):
    monkeypatch.setenv("TOKEN_ANNA", f"{ANNA_TOKEN}\r\n")
    monkeypatch.setenv("TOKEN_BOB", f"  {BOB_TOKEN} \n")
    assert load() == 0
    assert {r.token for r in bank.requests} == {ANNA_TOKEN, BOB_TOKEN}


def test_a_token_of_spaces_is_missing(conn, bank, load, monkeypatch, capsys):
    monkeypatch.setenv("TOKEN_BOB", "  \n ")
    assert load() == 2
    assert "TOKEN_BOB" in capsys.readouterr().err
    assert (bank.requests, document(conn)) == ([], None)


# ---------------------------------------------------------------- 30: the log


SECRETS = (
    CARD, SECOND, BOB, FOP, "Made-up acc", ANNA_TOKEN, BOB_TOKEN, "Кав'ярня Лосось", "Квітка Омелян", "salary-row",
    "coffee-row", "transfer-row", "9173", "4186", "777.31", "77731", "partner", "monobank", "bank.gov.ua", "/personal/",
    "http",
)


def secret_rows(bank) -> None:
    bank.add(CARD, item("coffee-row", ago(days=2), -917355, "Кав'ярня Лосось"),
             item("salary-row", ago(days=1), 418600, f"{FOP_DESCRIPTION} Квітка Омелян"),
             item("transfer-row", ago(days=5), -77731, "to partner"))


def said(capsys, *, but: tuple[str, ...] = ()) -> list[dict]:
    """The log lines, after checking that nothing printed holds data, `but` aside."""
    out, err = capsys.readouterr()
    for secret in set(SECRETS) - set(but):
        assert secret not in out + err, secret
    return [json.loads(line) for line in out.splitlines()]


def test_the_log_of_a_run_has_no_data(conn, bank, load, capsys):
    secret_rows(bank)
    assert load() == 0
    lines = said(capsys)
    assert all("severity" in line for line in lines)
    steps = [line for line in lines if "kind" in line]
    assert sorted(line["kind"] for line in steps) == ["balances"] * 2 + ["save"] + ["statement"] * 4
    assert [line["step"] for line in steps] == list(range(1, 8))
    assert all("ms" in line for line in steps)
    assert [line["status"] for line in steps if line["kind"] != "save"] == [200] * 6
    assert lines[-1]["added"] == 2  # the transfer is held


@pytest.mark.parametrize("how", ["bank-down", "crash"])
def test_the_log_of_a_failed_run_has_no_data(conn, bank, load, capsys, how):
    secret_rows(bank)

    def fail(request):
        if how == "crash":
            raise RuntimeError(f"{request.path} {request.token} Кав'ярня Лосось")
        return status(500, f"{request.path} {request.token}".encode())

    bank.hook = lambda request: fail(request) if request.token == BOB_TOKEN else None
    assert load() == 1
    assert all("severity" in line for line in said(capsys))
    assert document(conn).error == ("other" if how == "crash" else "bank_down")


def test_the_log_of_a_refused_save_has_no_data(conn, bank, load, capsys):
    """The refusal of the build names a row and an amount; the log has the code and the id of the row, once."""
    secret_rows(bank)
    assert load("--white-card=coffee-row=food") == 1
    lines = said(capsys, but=("coffee-row",))
    (refused,) = [line for line in lines if "coffee-row" in str(line)]
    assert refused == {"severity": "ERROR", "code": "row_refused", "error": "BuildRefused", "ids": ["coffee-row"]}
    assert (document(conn).state, document(conn).error) == ("failed", "row_refused")
    assert stored(conn, "salary-row") is None


# ---------------------------------------------------------------- a changed answer in the log (MF-54/T9)

COMMENTS = ("made-up comment 9021", "made-up comment 4417")


def spent_then_the_second_side(clock, bank, load) -> None:
    """A load that saves the transfer as spending; its income row waits for the next one."""
    bank.add(CARD, {**transfer(), "comment": COMMENTS[0]})
    assert load("--white-card=transfer-1=food") == 0
    clock.later(days=1)
    income = item("arrived-1", ago(days=5), 10000, "from orig")
    bank.add(BOB, {**income, "comment": COMMENTS[1]})


def test_the_log_counts_the_changed_answers_and_the_document_keeps_the_list(conn, clock, bank, load, capsys):
    spent_then_the_second_side(clock, bank, load)
    capsys.readouterr()
    assert load() == 0
    (last,) = [line for line in said(capsys) if "added" in line]
    assert last.get("answers_changed") == 1
    assert [row.id for row, _, _ in document(conn).answers_changed] == ["transfer-1"]


def test_the_comment_is_in_no_log(conn, clock, bank, load, capsys):
    spent_then_the_second_side(clock, bank, load)
    assert load() == 0
    out, err = capsys.readouterr()
    for secret in (*COMMENTS, "transfer-1", "arrived-1", "to partner", "from orig", "100.00", "10000"):
        assert secret not in out + err, secret
    assert [row.comment for row, _, _ in document(conn).answers_changed] == [COMMENTS[0]]
