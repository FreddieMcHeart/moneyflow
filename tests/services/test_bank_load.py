"""One run of `bank-load` as a service (MF-54/T2): a made-up bank on `ask` and a clock that only moves by `sleep`."""

import dataclasses
import urllib.request
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import combinations

import pytest
from pymongo.errors import PyMongoError

from moneyflow.services import bank_held, bank_import, entries
from moneyflow.services import bank_load as service
from moneyflow.services.bank_import import Options
from moneyflow.services.change import change
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.bank_load_fakes import (
    ANNA_TOKEN, BOB, BOB_TOKEN, CARD, FOP, FOP_DESCRIPTION, SECOND, START, TOKENS, FakeBank, FakeClock,
    beside_the_load, item, run_load, seed, status, status_of, stored,
)
from tests.bank_load_fakes import ok
from tests.core._builders import account, owner, tx
from tests.services.test_bank_import import Pages
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build
from tests.settings_helpers import in_currency, put_settings
from tests.store_rows import insert_row

FIVE_MINUTES = timedelta(minutes=5)
MONTH = timedelta(days=31)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)


@pytest.fixture
def conn(store_conn):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def bank(clock):
    return FakeBank(clock)


def ago(**span) -> datetime:
    return START - timedelta(**span)


def document(conn):
    return store.load_bank_load(conn)


def watch(conn, bank) -> list:
    """The document as it was at each request."""
    seen = []
    bank.hook = lambda request: seen.append((request, document(conn)))
    return seen


def one_row_each(bank) -> None:
    bank.add(CARD, item("card-1", ago(days=2)))
    bank.add(SECOND, item("second-1", ago(days=3)))
    bank.add(BOB, item("bob-1", ago(days=4)))


def assert_one_token_waits(requests) -> None:
    for first, second in combinations(requests, 2):
        if first.token == second.token:
            assert abs(second.at - first.at) >= timedelta(seconds=65)


def lonely_transfer(id: str = "transfer-1", when: datetime | None = None) -> dict:
    """A transfer of Anna's to Bob with no income on Bob's card."""
    return item(id, when or ago(days=5), -10000, "to partner")


def its_income(id: str = "arrived-1", when: datetime | None = None) -> dict:
    return item(id, when or ago(days=5), 10000, "from orig")


# ---------------------------------------------------------------- 18: a normal run


def test_a_normal_run_saves_the_rows_and_the_balances(conn, clock, bank):
    one_row_each(bank)
    seen, said = watch(conn, bank), []
    run_load(conn, bank, said=said, fetch=Pages(official="41.45678"))

    assert all(stored(conn, i) for i in ("card-1", "second-1", "bob-1"))
    balances, rates = store.load_balances(conn)
    assert {i: b.amount for i, b in balances.items()} == dict.fromkeys((CARD, SECOND, BOB, FOP), Decimal("1234.00"))
    assert (rates["USD"].rate, rates["USD"].date) == (Decimal("41.4568"), TODAY)

    assert sorted(r.account for r in bank.statements()) == sorted((CARD, SECOND, BOB))
    assert sorted(r.token for r in bank.requests if r.kind == "balances") == sorted(TOKENS.values())
    assert len(bank.requests) == 5
    assert_one_token_waits(bank.requests)
    assert {(r.start, r.end) for r in bank.statements()} == {(START - MONTH, START)}

    end = clock.now()
    found = document(conn)
    assert (found.state, found.by, found.error, found.error_token) == ("done", "schedule", None, None)
    assert (found.step, found.steps, found.share, found.grew) == (6, 6, 1.0, False)
    assert (found.added, found.changed, found.balances_ok, found.differences) == (3, 0, True, 0)
    assert (found.started_at, found.ended_at, found.last_ok_at) == (START, end, end)
    assert found.marks == dict.fromkeys((CARD, SECOND, BOB), START)
    assert found.held == ()
    assert_results_are_a_fresh_build(conn)

    assert [(r.kind, d.doing) for r, d in seen] == [(r.kind, r.kind) for r in bank.requests]
    assert (seen[0][1].step, seen[0][1].steps, seen[0][1].share) == (0, 6, 0.0)
    assert sorted(line["kind"] for line in said if "kind" in line) == ["balances"] * 2 + ["save"] + ["statement"] * 3
    assert [line["step"] for line in said if "kind" in line] == [1, 2, 3, 4, 5, 6]
    assert [line["status"] for line in said if line.get("kind") in ("statement", "balances")] == [200] * 5


def test_from_takes_one_account_further_back(conn, bank):
    run_load(conn, bank, asked={CARD: date(2025, 12, 1)})
    pieces = bank.statements(CARD)
    assert (pieces[0].start, pieces[-1].end) == (datetime(2025, 12, 1, tzinfo=UTC), START)
    assert [p.end for p in pieces[:-1]] == [p.start for p in pieces[1:]]
    assert [(r.start, r.end) for r in bank.statements(SECOND)] == [(START - MONTH, START)]


@pytest.mark.parametrize("salary", [False, True])
def test_from_asks_an_account_on_demand_once(conn, bank, salary):
    if salary:  # that alone would ask it too
        bank.add(CARD, item("salary-card", ago(days=1), 500000, FOP_DESCRIPTION))
    run_load(conn, bank, asked={FOP: date(2026, 2, 1)})
    assert len(bank.statements(FOP)) == 1  # from the earlier of the two days: 31 days back
    assert bank.statements(FOP)[0].start == START - MONTH
    assert document(conn).marks[FOP] == START


def test_with_no_mark_the_newest_stored_row_is_the_mark(conn, bank):
    old = dataclasses.replace(
        tx("card-old", account_id=CARD), date=date(2025, 12, 20), time=datetime(2025, 12, 20, 15, 0))
    insert_row(conn, "transactions", dataclasses.asdict(old))
    run_load(conn, bank)
    assert bank.statements(CARD)[0].start == datetime(2025, 12, 13, tzinfo=UTC)


# ---------------------------------------------------------------- 19, 20: the plan grows


def test_a_salary_from_the_fop_account_asks_that_account_too(conn, bank):
    bank.add(CARD, item("salary-card", ago(days=1), 500000, FOP_DESCRIPTION))
    bank.add(FOP, item("salary-fop", ago(days=1), -500000, "made-up payout"))
    seen = watch(conn, bank)
    run_load(conn, bank)
    assert stored(conn, "salary-fop") is not None
    assert len(bank.statements(FOP)) == 1
    assert len(bank.requests) == 6
    assert bank.statements(FOP)[0].end == START
    assert_one_token_waits(bank.requests)
    found = document(conn)
    assert (found.grew, found.step, found.steps, found.share) == (True, 7, 7, 1.0)
    shares = [d.share for _, d in seen] + [found.share]
    assert shares == sorted(shares)
    assert (seen[0][1].steps, seen[0][1].grew) == (6, False)


def test_500_rows_ask_again_up_to_the_oldest_of_them(conn, bank):
    rows = [item(f"many-{n:03}", ago(hours=1, minutes=n), -100) for n in range(600)]
    bank.add(CARD, *rows)
    seen = watch(conn, bank)
    run_load(conn, bank)
    first, second = bank.statements(CARD)
    assert (first.start, first.end) == (START - MONTH, START)
    assert (second.start, int(second.end.timestamp())) == (START - MONTH, rows[499]["time"])
    assert conn.db.transactions.count_documents({"account_id": CARD}) == 600
    found = document(conn)
    assert (found.grew, found.steps, found.added, found.share) == (True, 7, 600, 1.0)
    shares = [d.share for _, d in seen] + [found.share]
    assert shares == sorted(shares)


# ---------------------------------------------------------------- 21: a store that never had the document


def test_the_first_run_of_a_store_and_a_second_one_right_after(conn, clock, bank):
    assert store.load_bank_load(conn) is None
    one_row_each(bank)
    run_load(conn, bank)
    assert (document(conn).added, document(conn).changed) == (3, 0)
    rows = list(conn.db.transactions.find().sort("_id"))
    first_run = len(bank.requests)

    run_load(conn, bank)
    found = document(conn)
    assert (found.state, found.added, found.changed) == ("done", 0, 0)
    assert list(conn.db.transactions.find().sort("_id")) == rows
    again = [r for r in bank.requests[first_run:] if r.kind == "statement"]
    assert len(again) == 3
    assert {r.end - r.start for r in again} == {MONTH}


# ---------------------------------------------------------------- 22: a run that fails


def good_run_then_a_day(conn, clock, bank) -> None:
    one_row_each(bank)
    run_load(conn, bank)
    clock.later(days=1)
    bank.add(CARD, item("card-2", ago(hours=1)))
    bank.requests.clear()


def assert_failed(conn, clock, bank, code: str, error_token: str | None, **how) -> None:
    """The run fails with `code` and only the document differs."""
    before, good = beside_the_load(conn), document(conn)
    with pytest.raises(service.LoadFailed) as failure:
        run_load(conn, bank, **how)
    assert failure.value.code == code
    assert beside_the_load(conn) == before
    found = document(conn)
    assert (found.state, found.error, found.error_token, found.ended_at) == ("failed", code, error_token, clock.now())
    assert (found.marks, found.held, found.last_ok_at) == (good.marks, good.held, good.last_ok_at)


@pytest.mark.parametrize(("answer", "code", "error_token", "tries"), [
    (status(401), "token_refused", "TOKEN_BOB", 1),
    (status(503), "bank_down", None, 3),
], ids=["token-refused", "bank-down"])
def test_a_bank_failure_on_one_token_saves_nothing(conn, clock, bank, answer, code, error_token, tries):
    good_run_then_a_day(conn, clock, bank)
    bank.hook = lambda request: answer if request.token == BOB_TOKEN else None
    assert_failed(conn, clock, bank, code, error_token)
    assert [r.token for r in bank.requests].count(BOB_TOKEN) == tries
    assert bank.requests[-1].token == BOB_TOKEN


def test_a_refused_save_fails_as_row_refused(conn, clock, bank):
    good_run_then_a_day(conn, clock, bank)
    options = Options(exclude={"nobody-made-up": "internal-transfer"})
    assert_failed(conn, clock, bank, "row_refused", None, options=options)


def test_a_refused_save_logs_the_ids_of_the_refusal_and_nothing_else_of_the_rows(conn, clock, bank):
    """Two equal transfers saved while Bob had no row before the 5th; an older row of his covers their day."""
    conn.db.transactions.delete_one({"_id": "bob-old-1"})
    rebuild(conn, today=TODAY)
    bank.add(CARD, lonely_transfer("transfer-1"), lonely_transfer("transfer-2"))
    run_load(conn, bank)
    bank.add(BOB, item("bob-older", ago(days=40)))
    said = []
    with pytest.raises(service.LoadFailed):
        run_load(conn, bank, asked={BOB: ago(days=45).date()}, said=said)
    (line,) = [line for line in said if line.get("code") == "row_refused"]
    assert line == {
        "severity": "ERROR", "code": "row_refused", "error": "BuildRefused", "ids": ["transfer-1", "transfer-2"]}


def failure_line(conn, bank) -> dict:
    """The one ERROR line of a run that fails."""
    said = []
    with pytest.raises(service.LoadFailed):
        run_load(conn, bank, said=said)
    (line,) = [line for line in said if line.get("severity") == "ERROR"]
    return line


@pytest.mark.parametrize("answer", [
    status(401),
    status(403, b'{"errorDescription": "made-up"}'),
], ids=["401", "403-with-an-object"])
def test_a_refused_token_logs_the_bank_s_status(conn, bank, answer):
    bank.hook = lambda request: answer
    assert failure_line(conn, bank) == {
        "severity": "ERROR", "code": "token_refused", "error": "TokenRefused", "status": answer.status}


def test_a_bank_that_is_down_logs_the_status_of_its_last_answer(conn, bank):
    bank.hook = lambda request: status(503)
    assert failure_line(conn, bank) == {"severity": "ERROR", "code": "bank_down", "error": "BankDown", "status": 503}


def test_no_answer_on_the_last_try_logs_no_status_of_an_earlier_one(conn, bank):
    def answers_once(request):
        if len(bank.requests) == 1:
            return status(503)
        raise TimeoutError

    bank.hook = answers_once
    assert failure_line(conn, bank) == {"severity": "ERROR", "code": "bank_down", "error": "BankDown", "status": None}


@pytest.mark.parametrize(("error", "code"), [
    (PyMongoError("secret made-up words"), "database"),
    (RuntimeError("secret made-up words"), "other"),
], ids=["database", "other"])
def test_any_other_failure_is_written_down_without_its_message(conn, clock, bank, error, code):
    good_run_then_a_day(conn, clock, bank)

    def broken(request):
        raise error

    bank.hook = broken
    said = []
    assert_failed(conn, clock, bank, code, None, said=said)
    assert "secret made-up words" not in str(said)
    if code == "other":
        assert any("RuntimeError" in line.values() for line in said)


# ---------------------------------------------------------------- 23: the balances fail


@pytest.mark.parametrize("how", ["bank-down", "refused", "one-account", "no-rate"])
def test_failed_balances_leave_the_rows_saved(conn, clock, bank, how):
    good_run_then_a_day(conn, clock, bank)
    old, old_rates = store.load_balances(conn)
    answers = {"bank-down": status(503), "refused": status(401)}

    def balances_fail(request):
        if request.kind != "balances":
            return None
        if how == "one-account" and request.token == BOB_TOKEN:
            bank.accounts[BOB_TOKEN] = []
        return answers.get(how)

    bank.hook = balances_fail
    run_load(conn, bank, fetch=Pages(official=None) if how == "no-rate" else Pages(official="44.00"))

    assert stored(conn, "card-2") is not None
    found = document(conn)
    assert (found.state, found.error, found.balances_ok, found.added) == ("done", None, False, 1)
    assert found.last_ok_at == clock.now()
    assert found.marks[CARD] > START
    new, new_rates = store.load_balances(conn)
    if how in ("bank-down", "refused"):
        assert {i: b.read_at for i, b in new.items()} == {i: b.read_at for i, b in old.items()}
    elif how == "one-account":
        assert new[BOB].read_at == old[BOB].read_at
        assert new[CARD].read_at > old[CARD].read_at
    else:  # what was read is saved, only the rate is the old one
        assert new[CARD].read_at > old[CARD].read_at
        assert new_rates == old_rates


# ---------------------------------------------------------------- 24: rows held aside


def test_a_held_row_is_added_to_the_next_run(conn, clock, bank):
    bank.add(CARD, lonely_transfer(), item("card-1", ago(days=2)))
    run_load(conn, bank)
    found = document(conn)
    assert (found.state, found.added) == ("done", 1)
    assert [(row.id, reason) for row, reason in found.held] == [("transfer-1", "no_second_side")]
    assert found.held[0][0].amount == Decimal("100.00")
    assert stored(conn, "transfer-1") is None

    clock.later(days=1)
    bank.rows = {BOB: [its_income()]}  # the bank no longer gives the held row
    run_load(conn, bank)
    assert stored(conn, "transfer-1") is not None
    assert stored(conn, "arrived-1") is not None
    assert (document(conn).held, document(conn).added) == ((), 2)


def test_a_row_held_by_a_run_that_died_after_the_save_is_still_held(conn, clock, bank):
    """The next run may start after the day of that row, so nothing else would bring it back."""
    bank.add(CARD, lonely_transfer(when=ago(days=40)), item("card-1", ago(days=2)))

    def dies(request):
        if request.kind == "balances":
            raise KeyboardInterrupt

    bank.hook = dies
    with pytest.raises(KeyboardInterrupt):
        run_load(conn, bank, asked={CARD: date(2025, 12, 1)})
    assert stored(conn, "card-1") is not None
    bank.hook = None
    clock.later(days=1)
    run_load(conn, bank)
    assert [(row.id, reason) for row, reason in document(conn).held] == [("transfer-1", "no_second_side")]


def test_held_rows_are_written_in_the_save_itself(conn, bank, monkeypatch):
    bank.add(CARD, lonely_transfer(), item("card-1", ago(days=2)))
    real = service.save_rows

    def dies_after(*args, **kwargs):
        real(*args, **kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(service, "save_rows", dies_after)
    with pytest.raises(KeyboardInterrupt):
        run_load(conn, bank)
    assert stored(conn, "card-1") is not None
    assert [row.id for row, _ in document(conn).held] == ["transfer-1"]


def test_a_run_with_nothing_to_save_still_writes_what_it_holds(conn, clock, bank):
    run_load(conn, bank)  # today's rate is stored
    clock.later(minutes=10)
    bank.add(CARD, lonely_transfer())
    run_load(conn, bank)
    assert (document(conn).state, document(conn).added) == ("done", 0)
    assert [row.id for row, _ in document(conn).held] == ["transfer-1"]


# Bob's newest row in the seed is of the 19th, a transfer of the 20th waits for the next one


def fresh_transfer() -> dict:
    return lonely_transfer(when=ago(hours=1))


def held_reasons(conn) -> list[tuple[str, str]]:
    return [(row.id, reason) for row, reason in document(conn).held]


def test_a_transfer_waits_for_the_next_row_of_the_other_person_and_then_has_no_second_side(conn, clock, bank):
    bank.add(CARD, fresh_transfer(), item("card-1", ago(days=2)))
    run_load(conn, bank)
    assert (document(conn).state, document(conn).added) == ("done", 1)
    assert held_reasons(conn) == [("transfer-1", "waits_for_rows")]
    assert stored(conn, "transfer-1") is None

    clock.later(days=1)
    bank.add(BOB, item("bob-later", clock.now() - timedelta(hours=1)))
    for added in (1, 0):
        run_load(conn, bank)
        assert (document(conn).state, document(conn).added, document(conn).differences) == ("done", added, 0)
        assert held_reasons(conn) == [("transfer-1", "no_second_side")]
        clock.later(days=1)
    assert stored(conn, "bob-later") is not None


def test_a_saved_transfer_that_the_bank_gives_again_is_not_held(conn, bank):
    saved = dataclasses.replace(
        tx("transfer-1", account_id=CARD, amount="100.00", description="to partner"),
        date=date(2026, 2, 20), time=datetime(2026, 2, 20, 9, 0))
    insert_row(conn, "transactions", dataclasses.asdict(saved))
    bank.add(CARD, fresh_transfer())
    run_load(conn, bank)
    assert (document(conn).state, document(conn).held) == ("done", ())


def test_a_waiting_transfer_goes_in_with_its_income_once(conn, clock, bank):
    bank.add(CARD, fresh_transfer())
    run_load(conn, bank)
    assert held_reasons(conn) == [("transfer-1", "waits_for_rows")]
    clock.later(days=1)
    bank.add(BOB, its_income(when=ago(hours=1)), item("bob-later", clock.now() - timedelta(hours=1)))
    for added in (3, 0):
        run_load(conn, bank)
        assert (document(conn).state, document(conn).added, document(conn).held) == ("done", added, ())
        clock.later(days=1)
    assert (status_of(conn, "transfer-1"), status_of(conn, "arrived-1")) == ("excluded", "excluded")


@pytest.mark.parametrize(("answer", "status"), [
    ({"exclude": {"transfer-1": "cross-owner-unpaired"}}, "excluded"),
    ({"white_cards": {"transfer-1": ("food", None)}}, "kept"),
], ids=["exclude", "white-card"])
def test_a_waiting_transfer_can_be_answered_and_stays_answered(conn, clock, bank, answer, status):
    bank.add(CARD, fresh_transfer())
    run_load(conn, bank)
    run_load(conn, bank, tokens={}, held_only=True, options=Options(**answer, replace=True))
    assert (status_of(conn, "transfer-1"), document(conn).held) == (status, ())
    clock.later(days=1)
    bank.add(BOB, item("bob-later", clock.now() - timedelta(hours=1)))
    run_load(conn, bank)
    assert (status_of(conn, "transfer-1"), document(conn).held, document(conn).state) == (status, (), "done")


def test_a_day_alone_is_no_answer_for_a_waiting_transfer(conn, bank):
    """It still says nothing about what the row is. The run fails, so the answer isn't lost in silence."""
    bank.add(CARD, fresh_transfer())
    with pytest.raises(service.LoadFailed):
        run_load(conn, bank, options=Options(counted_on={"transfer-1": "2026-02-20"}))
    assert stored(conn, "transfer-1") is None


def test_a_transfer_waits_when_the_later_row_of_the_other_person_is_held_itself(conn, bank):
    """Two transfers and one income of the 20th: the three are held, so Bob has no row of that day after all."""
    bank.add(CARD, fresh_transfer(), lonely_transfer("transfer-2", ago(hours=2)), item("z-other", ago(minutes=30), -7000, "to partner"))
    bank.add(BOB, its_income(when=ago(hours=1)))
    run_load(conn, bank)
    assert sorted(held_reasons(conn)) == [
        ("arrived-1", "sides_differ"), ("transfer-1", "sides_differ"), ("transfer-2", "sides_differ"),
        ("z-other", "waits_for_rows")]


def test_a_transfer_waits_when_only_a_waiting_one_reaches_its_day(conn, clock, bank):
    """Two transfers across: Anna's of the 22nd waits for Bob, and Bob's of the 21st had only hers after it."""
    clock.later(days=2)
    bank.add(CARD, item("card-1", ago(days=2)), lonely_transfer("anna-out", clock.now() - timedelta(hours=1)))
    bank.add(BOB, item("bob-out", clock.now() - timedelta(days=1), -5000, "to orig"))
    run_load(conn, bank)
    assert sorted(held_reasons(conn)) == [("anna-out", "waits_for_rows"), ("bob-out", "waits_for_rows")]

    clock.later(days=1)
    bank.add(CARD, item("card-2", clock.now() - timedelta(hours=1)))
    run_load(conn, bank)
    assert (document(conn).state, stored(conn, "card-2") is not None) == ("done", True)
    assert sorted(held_reasons(conn)) == [("anna-out", "waits_for_rows"), ("bob-out", "no_second_side")]


def test_a_transfer_between_the_rows_of_two_cards_waits_for_the_first_card(conn, clock, bank):
    """Bob's card ends on the 19th and his second one starts on the 23rd; Anna's transfer is of the 21st."""
    second = dataclasses.replace(account("acc-bob-second"), owner="p", pull="always", token_env="TOKEN_BOB")
    insert_row(conn, "accounts", dataclasses.asdict(second))
    bank.accounts[BOB_TOKEN].append(second.id)
    clock.later(days=4)
    bank.add(CARD, lonely_transfer("anna-out", START + timedelta(days=1)))
    bank.add(second.id, item("bob-second-1", START + timedelta(days=3)))
    run_load(conn, bank)
    assert (document(conn).state, held_reasons(conn)) == ("done", [("anna-out", "waits_for_rows")])

    clock.later(days=1)
    bank.add(BOB, item("bob-later", clock.now() - timedelta(hours=1)))
    for added in (1, 0):
        run_load(conn, bank)
        assert (document(conn).state, document(conn).added) == ("done", added)
        assert held_reasons(conn) == [("anna-out", "no_second_side")]
        clock.later(days=1)


def test_one_of_two_equal_held_transfers_is_answered_alone(conn, bank):
    bank.add(CARD, lonely_transfer(), lonely_transfer("transfer-2"))
    run_load(conn, bank)
    assert len(document(conn).held) == 2
    options = Options(exclude={"transfer-1": "cross-owner-unpaired"}, replace=True)
    run_load(conn, bank, tokens={}, held_only=True, options=options)
    assert status_of(conn, "transfer-1") == "excluded"
    assert [row.id for row, _ in document(conn).held] == ["transfer-2"]


def test_held_only_asks_the_bank_nothing(conn, clock, bank):
    bank.add(CARD, lonely_transfer())
    run_load(conn, bank)
    before, balances = document(conn), store.load_balances(conn)
    bank.requests.clear()
    clock.later(days=1)

    options = Options(exclude={"transfer-1": "cross-owner-unpaired"}, replace=True)
    run_load(conn, bank, tokens={}, held_only=True, options=options)

    assert bank.requests == []
    assert status_of(conn, "transfer-1") == "excluded"
    found = document(conn)
    assert (found.state, found.held, found.added, found.share) == ("done", (), 1, 1.0)
    assert (found.marks, found.last_ok_at) == (before.marks, before.last_ok_at)  # the bank said nothing new
    assert (found.ended_at, found.balances_ok) == (clock.now(), None)
    assert store.load_balances(conn) == balances


def test_a_held_row_that_is_stored_by_now_leaves_held_and_is_not_written_again(conn, clock, bank):
    """Review focus 5: `bank-import` on the Mac stored the row, with a newer text than the held copy."""
    bank.add(CARD, lonely_transfer())
    run_load(conn, bank)
    held = document(conn).held[0][0]
    bank_import.import_rows(
        conn, (dataclasses.replace(held, comment="made-up later text"),),
        Options(exclude={held.id: "cross-owner-unpaired"}), today=TODAY, fetch=Pages(), guard=lambda session: None)

    clock.later(days=1)
    bank.rows = {}
    run_load(conn, bank)
    found = document(conn)
    assert (found.state, found.held, found.added, found.changed) == ("done", (), 0, 0)
    assert stored(conn, "transfer-1")["comment"] == "made-up later text"


# ---------------------------------------------------------------- 25, 26, 27: the lock


def test_a_run_that_lost_its_lock_before_the_save_saves_nothing(conn, bank):
    one_row_each(bank)
    before, pages, taken = beside_the_load(conn), Pages(), []

    def another_run_takes_over(url: str) -> bytes:
        if not taken:  # the rates are asked between the last statement and the save
            conn.db.build_state.update_one({"_id": "bank_load"}, {"$set": {"run": "the-other-run"}})
            taken.append(conn.db.build_state.find_one({"_id": "bank_load"}))
        return pages(url)

    with pytest.raises(store.LoadLost):
        run_load(conn, bank, fetch=another_run_takes_over)
    assert len(bank.statements()) == 3
    assert beside_the_load(conn) == before
    assert conn.db.build_state.find_one({"_id": "bank_load"}) == taken[0]


def test_a_run_that_lost_its_lock_while_it_asked_for_a_rate_saves_no_balances(conn, clock, bank):
    pages = Pages()

    def fetch(url: str) -> bytes:
        if document(conn).step == 5:  # all is asked, the rate of the balances is what is left
            conn.db.build_state.update_one({"_id": "bank_load"}, {"$set": {"run": "r-other"}})
        return pages(url)

    with pytest.raises(store.LoadLost):
        run_load(conn, bank, fetch=fetch)
    assert store.load_balances(conn)[0] == {}


def test_alive_until_is_five_minutes_ahead_at_every_wait_and_request(conn, clock, bank):
    one_row_each(bank)
    tries: dict[tuple[str, str], int] = {}
    checked = []

    def check(what: str) -> None:
        assert document(conn).alive_until == clock.now() + FIVE_MINUTES, what
        checked.append(what)

    def every_second_try(request):
        check("request")
        clock.later(seconds=30)  # a try takes as long as an answer may
        key = (request.path, request.token)
        tries[key] = tries.get(key, 0) + 1
        if tries[key] <= 2:
            raise OSError("no answer")
        return status(429, retry_after="120") if tries[key] == 3 else None

    bank.hook = every_second_try
    clock.before_sleep = lambda seconds: check("wait")
    run_load(conn, bank)

    assert len(bank.requests) == 20
    assert checked.count("request") == 20
    assert clock.slept.count(120) == 5
    assert clock.now() - START > 2 * FIVE_MINUTES
    assert document(conn).state == "done"


class Died(BaseException):
    """The process is gone: nothing may catch this and write."""


def test_the_run_after_a_dead_one_asks_the_same_days_and_no_row_twice(conn, clock, bank):
    one_row_each(bank)
    run_load(conn, bank)
    good = document(conn)

    clock.later(days=40)
    now = clock.now()
    bank.add(CARD, item("card-2", now - timedelta(days=30)), lonely_transfer("transfer-2", now - timedelta(days=2)))
    bank.add(BOB, item("bob-2", now - timedelta(days=1)))

    def die(request):
        if request.kind == "balances":
            raise Died

    bank.hook = die
    bank.requests.clear()
    with pytest.raises(Died):
        run_load(conn, bank)
    dead_starts = {(r.account, r.start) for r in bank.statements()}
    assert stored(conn, "card-2") is not None  # the rows were saved before it died
    found = document(conn)
    assert (found.state, found.marks, found.last_ok_at) == ("going", good.marks, good.last_ok_at)
    assert [row.id for row, _ in found.held] == ["transfer-2"]  # kept with the save that left it out
    rows = conn.db.transactions.count_documents({})

    clock.later(minutes=10)
    bank.hook = None
    bank.requests.clear()
    started = clock.now()
    run_load(conn, bank)

    assert {(r.account, r.start) for r in bank.statements()} >= {
        (account_id, START - timedelta(days=7)) for account_id in (CARD, SECOND, BOB)}
    assert dead_starts >= {(account_id, START - timedelta(days=7)) for account_id in (CARD, SECOND, BOB)}
    assert conn.db.transactions.count_documents({}) == rows
    found = document(conn)
    assert (found.state, found.added, found.changed) == ("done", 0, 0)
    assert found.marks == dict.fromkeys((CARD, SECOND, BOB), started)
    assert [row.id for row, _ in found.held] == ["transfer-2"]


def test_missing_names_every_setting_a_run_needs(conn):
    accounts = store.load_inputs(conn, today=TODAY).accounts
    assert service.missing(accounts, TOKENS) == ()
    assert sorted(service.missing(accounts, {})) == ["TOKEN_ANNA", "TOKEN_BOB"]
    assert service.missing(accounts, {"TOKEN_ANNA": ANNA_TOKEN}) == ("TOKEN_BOB",)


# ---------------------------------------------------------------- the requests left (MF-54/T3)


def test_left_is_the_count_of_the_token_with_the_most_requests_at_each_request(conn, bank):
    one_row_each(bank)
    seen = watch(conn, bank)
    run_load(conn, bank)

    asked = [request.token for request, _ in seen]
    expected = [max(asked[i:].count(token) for token in set(asked[i:])) for i in range(len(asked))]
    assert len(asked) == 5 and expected[0] == 3
    assert [found.left for _, found in seen] == expected
    assert document(conn).left == 0


# ---------------------------------------------------------------- the two buttons (MF-54/T8)


def held_transfer(conn, bank) -> None:
    bank.add(CARD, lonely_transfer(), item("card-1", ago(days=2)))
    run_load(conn, bank)


def saved_row(conn) -> tuple:
    """The row, its answers and its place in the ledger."""
    return (
        stored(conn, "transfer-1"),
        sorted((r["kind"], r["payload"]) for r in conn.db.rulings.find({"transaction_id": "transfer-1"})),
        list(conn.db.ledger_entries.find({"transaction_id": "transfer-1"})))


def spend(conn, clock) -> None:
    bank_held.count_as_spending(conn, "transfer-1", "food", None, today=TODAY, now=clock.now, fetch=Pages())


def drop(conn, clock) -> None:
    bank_held.leave_out(conn, "transfer-1", "made-up reason", today=TODAY, now=clock.now, fetch=Pages())


@pytest.mark.parametrize(("answer", "status"), [(spend, "kept"), (drop, "excluded")], ids=["spending", "not-counted"])
def test_the_next_load_does_not_change_an_answer_of_a_button(conn, clock, bank, answer, status):
    held_transfer(conn, bank)
    answer(conn, clock)
    assert (status_of(conn, "transfer-1"), document(conn).held) == (status, ())
    before = saved_row(conn)
    clock.later(days=1)
    run_load(conn, bank)  # the bank still gives the row
    assert (document(conn).state, document(conn).held, document(conn).changed) == ("done", (), 0)
    assert saved_row(conn) == before


def test_the_second_side_after_not_counted_goes_in_as_its_pair(conn, clock, bank):
    held_transfer(conn, bank)
    drop(conn, clock)
    assert (status_of(conn, "transfer-1"), document(conn).held) == ("excluded", ())
    bank.add(BOB, its_income())
    clock.later(days=1)
    run_load(conn, bank)
    assert (status_of(conn, "transfer-1"), status_of(conn, "arrived-1")) == ("excluded", "excluded")
    found = document(conn)
    assert (found.state, found.held, found.differences) == ("done", (), 0)


# ---------------------------------------------------------------- a late second side wins (MF-54/T9)


def changed_answers(conn) -> list[tuple]:
    return [(row.id, category, subcategory) for row, category, subcategory in document(conn).answers_changed]


def answers_of(conn, transaction_id: str = "transfer-1") -> list[str]:
    return sorted(r["kind"] for r in conn.db.rulings.find({"transaction_id": transaction_id}))


def second_side_comes(conn, clock, bank, *rows: dict) -> None:
    bank.add(BOB, *(rows or (its_income(),)))
    clock.later(days=1)
    run_load(conn, bank)


def test_the_second_side_after_spending_becomes_a_transfer(conn, clock, bank):
    held_transfer(conn, bank)
    spend(conn, clock)
    second_side_comes(conn, clock, bank)
    assert (status_of(conn, "transfer-1"), status_of(conn, "arrived-1")) == ("excluded", "excluded")
    assert answers_of(conn) == []
    found = document(conn)
    assert (found.state, found.held, found.differences, found.added) == ("done", (), 0, 1)
    assert changed_answers(conn) == [("transfer-1", "food", None)]
    assert_results_are_a_fresh_build(conn)


def test_the_stored_document_has_no_answers_changed_until_an_answer_changed(conn, clock, bank):
    held_transfer(conn, bank)
    spend(conn, clock)
    clock.later(days=1)
    run_load(conn, bank)
    assert "answers_changed" not in conn.db.build_state.find_one({"_id": "bank_load"})

    second_side_comes(conn, clock, bank)
    kept = conn.db.build_state.find_one({"_id": "bank_load"})
    assert kept.get("answers_changed") == [
        {"row": stored(conn, "transfer-1"), "category": "food", "subcategory": None}]


def test_a_later_run_adds_to_answers_changed(conn, clock, bank):
    held_transfer(conn, bank)
    spend(conn, clock)
    second_side_comes(conn, clock, bank)
    later = clock.now() - timedelta(hours=1)
    bank.add(CARD, lonely_transfer("transfer-2", later))
    bank.add(BOB, item("bob-cover", later, -100))
    clock.later(days=1)
    run_load(conn, bank)
    bank_held.count_as_spending(conn, "transfer-2", "misc", None, today=TODAY, now=clock.now, fetch=Pages())
    second_side_comes(conn, clock, bank, its_income("arrived-2", later))
    assert sorted(changed_answers(conn)) == [("transfer-1", "food", None), ("transfer-2", "misc", None)]


@pytest.mark.parametrize(("kind", "entry"), [
    ("split", {"parts": [{"amount": "40.00", "category": "misc"}]}),
    ("counted-on", {"date": "2026-02-16"}),
], ids=["split", "counted-on"])
def test_a_split_transfer_keeps_its_answer_and_the_load_goes_on(conn, clock, bank, kind, entry):
    held_transfer(conn, bank)
    spend(conn, clock)
    change(conn, entries.to_set(conn, kind, {"transaction": "transfer-1", **entry}), today=TODAY)
    answers = answers_of(conn)
    bank.add(CARD, item("card-2", clock.now()))
    second_side_comes(conn, clock, bank)
    assert (document(conn).state, stored(conn, "card-2") is not None) == ("done", True)
    assert held_reasons(conn) == [("arrived-1", "second_side_late")]
    assert (answers_of(conn), changed_answers(conn)) == (answers, [])

    change(conn, entries.to_remove(conn, kind, "transfer-1"), today=TODAY)
    clock.later(days=1)
    run_load(conn, bank)
    assert held_reasons(conn) == []
    assert (status_of(conn, "transfer-1"), status_of(conn, "arrived-1")) == ("excluded", "excluded")
    assert changed_answers(conn) == [("transfer-1", "food", None)]


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_with_a_base_of_eur_a_bank_load_asks_no_rate_address_and_saves(store_conn, clock, bank):
    store.replace_imported(
        store_conn, owners=(owner(),),
        accounts=(dataclasses.replace(account(CARD, currency="EUR"), pull="always", token_env="TOKEN_ANNA"),),
        transactions=(), rules=(), rulings=(), categories=("food",), fx_rates=(), category_colours={})
    put_settings(store_conn, in_currency("EUR"))
    bank.add(CARD, item("card-1", ago(days=2)))
    listed = {"accounts": [{"id": CARD, "currencyCode": 978, "balance": 123400, "creditLimit": 0}]}
    bank.hook = lambda request: ok(listed) if request.kind == "balances" else None
    pages = Pages()
    run_load(store_conn, bank, fetch=pages)
    assert pages.urls == []
    assert stored(store_conn, "card-1") is not None
    assert store.load_balances(store_conn)[0][CARD].amount == Decimal("1234.00")
