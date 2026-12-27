"""What a pull asks the bank and when. Synthetic data only."""

import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from moneyflow.core import bank_plan
from moneyflow.core.bank_plan import Balances, Statement
from tests.core._builders import account, tx

RUN = datetime(2026, 3, 31, 5, 0, tzinfo=UTC)
SECOND = timedelta(seconds=1)


def pulled(id: str = "acc1", token_env: str | None = "A_TOKEN", pull: str = "always", **fields):
    return replace(account(id, **fields), token_env=token_env, pull=pull)


def on_demand(id: str = "fop", token_env: str | None = "A_TOKEN", **fields):
    return pulled(id, token_env, "on-demand", **fields)


@pytest.fixture(params=["UTC", "Europe/Kyiv"])
def zone(request, monkeypatch):
    """The computer's own zone; a row's time has none and still means UTC."""
    monkeypatch.setenv("TZ", request.param)
    time.tzset()
    yield request.param
    monkeypatch.undo()
    time.tzset()


def row(id: str, at: datetime, description: str = "shop", account_id: str = "acc1"):
    """A row at the UTC moment `at`, stored without a zone."""
    naive = at.astimezone(UTC).replace(tzinfo=None)
    return replace(tx(id, account_id=account_id, description=description), date=naive.date(), time=naive)


# 1. daily


def test_daily_takes_the_always_accounts_in_the_given_order():
    second, first = pulled("b"), pulled("a", "B_TOKEN")
    assert bank_plan.daily((second, first)) == (second, first)


@pytest.mark.parametrize("left_out", [
    pulled("x", include=False),
    pulled("x", kind="cash"),
    pulled("x", kind="debt"),
    pulled("x", token_env=None),
    pulled("x", pull="on-demand"),
    pulled("x", pull="never"),
], ids=["not-included", "cash", "debt", "no-token", "on-demand", "never"])
def test_daily_leaves_out(left_out):
    kept = pulled("kept")
    assert bank_plan.daily((left_out, kept)) == (kept,)


# 2. start_of


@pytest.mark.parametrize("mark, start", [
    (None, datetime(2026, 2, 28, 5, 0, tzinfo=UTC)),
    (RUN - timedelta(days=1), datetime(2026, 2, 28, 5, 0, tzinfo=UTC)),
    (RUN - timedelta(days=24), datetime(2026, 2, 28, 5, 0, tzinfo=UTC)),
    (RUN - timedelta(days=24) - SECOND, datetime(2026, 2, 28, 4, 59, 59, tzinfo=UTC)),
], ids=["no-mark", "yesterday", "24-days", "24-days-and-a-second"])
def test_the_start_is_31_days_back_or_7_before_an_older_mark(mark, start):
    assert bank_plan.start_of(RUN, mark) == start


@pytest.mark.parametrize("asked, start", [
    (date(2026, 1, 1), datetime(2026, 1, 1, 0, 0, tzinfo=UTC)),
    (date(2026, 3, 30), datetime(2026, 2, 28, 5, 0, tzinfo=UTC)),
], ids=["further-back", "nearer"])
def test_the_asked_day_only_goes_further_back(asked, start):
    assert bank_plan.start_of(RUN, None, asked) == start


# 3. mark_of


def test_the_mark_wins_over_the_newest_row():
    mark = datetime(2026, 3, 1, 5, 0, tzinfo=UTC)
    assert bank_plan.mark_of("acc1", {"acc1": mark}, {"acc1": date(2026, 3, 20)}) == mark


def test_with_no_mark_the_newest_row_s_day_is_the_mark():
    other = datetime(2026, 3, 1, 5, 0, tzinfo=UTC)
    found = bank_plan.mark_of("acc1", {"acc2": other}, {"acc1": date(2026, 3, 20)})
    assert found == datetime(2026, 3, 20, 0, 0, tzinfo=UTC)


def test_with_no_mark_and_no_row_there_is_none():
    other = datetime(2026, 3, 1, 5, 0, tzinfo=UTC)
    assert bank_plan.mark_of("acc1", {"acc2": other}, {"acc2": date(2026, 3, 20)}) is None


# 4. statements


def test_exactly_31_days_is_one_request():
    start = RUN - timedelta(days=31)
    assert bank_plan.statements(pulled(), start, RUN) == (Statement("acc1", "A_TOKEN", start, RUN),)


def test_31_days_and_a_second_is_two_requests():
    start = RUN - timedelta(days=31) - SECOND
    middle = start + timedelta(days=31)
    assert bank_plan.statements(pulled(), start, RUN) == (
        Statement("acc1", "A_TOKEN", start, middle), Statement("acc1", "A_TOKEN", middle, RUN))


def test_a_long_range_is_split_oldest_first_and_ends_at_the_run_s_start():
    start = RUN - timedelta(days=70)
    first, second = start + timedelta(days=31), start + timedelta(days=62)
    assert bank_plan.statements(pulled(), start, RUN) == (
        Statement("acc1", "A_TOKEN", start, first), Statement("acc1", "A_TOKEN", first, second),
        Statement("acc1", "A_TOKEN", second, RUN))


# 5. rest_of

ASKED = Statement("acc1", "A_TOKEN", RUN - timedelta(days=31), RUN)


def full(oldest: datetime, count: int = 500):
    """`count` rows, newest first except that the oldest one is in the middle."""
    rows = [row(f"t{n}", oldest + timedelta(minutes=count - n)) for n in range(count - 1)]
    rows.insert(count // 2, row("oldest", oldest))
    return rows


def test_499_rows_leave_nothing_out():
    assert bank_plan.rest_of(ASKED, full(RUN - timedelta(days=10), 499)) is None


@pytest.mark.parametrize("count", [500, 501])
def test_a_full_answer_is_asked_up_to_its_oldest_row(zone, count):
    oldest = RUN - timedelta(days=10)
    found = bank_plan.rest_of(ASKED, full(oldest, count))
    assert found == Statement("acc1", "A_TOKEN", ASKED.start, oldest)


@pytest.mark.parametrize("oldest", [ASKED.start, ASKED.start - SECOND], ids=["at-the-start", "before-the-start"])
def test_an_oldest_row_not_after_the_start_ends_the_asking(zone, oldest):
    assert bank_plan.rest_of(ASKED, full(oldest)) is None


def test_an_oldest_row_a_second_after_the_start_is_asked_again(zone):
    oldest = ASKED.start + SECOND
    assert bank_plan.rest_of(ASKED, full(oldest)) == Statement("acc1", "A_TOKEN", ASKED.start, oldest)


@pytest.mark.parametrize("oldest", [RUN, RUN + SECOND], ids=["at-the-end", "after-the-end"])
def test_an_oldest_row_not_before_the_end_is_refused(zone, oldest):
    with pytest.raises(ValueError):
        bank_plan.rest_of(ASKED, [row(f"t{n}", oldest) for n in range(500)])


def test_500_rows_in_one_second_do_not_loop_for_ever():
    second = RUN - timedelta(days=1)
    rows = [row(f"t{n}", second) for n in range(500)]
    again = bank_plan.rest_of(ASKED, rows)
    assert again == Statement("acc1", "A_TOKEN", ASKED.start, second)
    with pytest.raises(ValueError):
        bank_plan.rest_of(again, rows)


# 6. distinct


def test_a_row_met_twice_comes_once_as_the_last_copy():
    old, other = row("t1", RUN, "held"), row("t2", RUN)
    new = row("t1", RUN, "settled")
    assert bank_plan.distinct((old, other, new)) == (new, other)


# 7. also_needed

MARK = datetime(2026, 3, 20, 5, 0, tzinfo=UTC)
FOP_ROW = "Переказ з гривневого рахунку ФОП"


@pytest.mark.parametrize("at, description, needed", [
    (MARK - timedelta(days=2), FOP_ROW, True),
    (MARK - timedelta(days=3) + SECOND, FOP_ROW, True),
    (MARK - timedelta(days=3), FOP_ROW, False),
    (MARK - timedelta(days=4), FOP_ROW, False),
    (MARK + timedelta(days=1), "ФОП Іваненко", False),
], ids=["2-days-before", "a-second-inside", "exactly-3-days", "4-days-before", "a-shop-called-fop"])
def test_a_card_row_calls_for_the_fop_account(zone, at, description, needed):
    fop = on_demand()
    found = bank_plan.also_needed((pulled(), fop), (row("t1", at, description),), {"fop": MARK})
    assert found == ((fop,) if needed else ())


def test_with_no_mark_any_such_row_is_enough():
    fop = on_demand()
    rows = (row("t1", datetime(2020, 1, 1, tzinfo=UTC), FOP_ROW),)
    assert bank_plan.also_needed((pulled(), fop), rows, {"fop": None}) == (fop,)


def test_with_no_row_at_all_no_account_is_needed():
    assert bank_plan.also_needed((pulled(), on_demand()), (), {"fop": None}) == ()


def test_the_text_on_an_on_demand_account_s_own_row_does_not_count():
    accounts = (pulled(), on_demand("fop"), on_demand("fop2"))
    rows = (row("t1", MARK, FOP_ROW, "fop"), row("t2", MARK, FOP_ROW, "fop2"))
    assert bank_plan.also_needed(accounts, rows, {"fop": None, "fop2": None}) == ()


def test_each_account_is_judged_by_its_own_mark():
    early, late = on_demand("early"), on_demand("late", "B_TOKEN")
    marks = {"early": MARK - timedelta(days=10), "late": MARK + timedelta(days=10)}
    rows = (row("t1", MARK, FOP_ROW),)
    assert bank_plan.also_needed((pulled(), late, early), rows, marks) == (early,)


def test_the_needed_accounts_keep_the_given_order():
    second, first = on_demand("b"), on_demand("a")
    rows = (row("t1", MARK, FOP_ROW),)
    assert bank_plan.also_needed((pulled(), second, first), rows, {"a": None, "b": None}) == (second, first)


@pytest.mark.parametrize("left_out", [
    on_demand("x", include=False),
    on_demand("x", kind="cash"),
    on_demand("x", kind="debt"),
    on_demand("x", token_env=None),
    pulled("x"),
    pulled("x", pull="never"),
], ids=["not-included", "cash", "debt", "no-token", "always", "never"])
def test_only_an_on_demand_bank_account_is_added(left_out):
    fop = on_demand()
    rows = (row("t1", MARK, FOP_ROW),)
    assert bank_plan.also_needed((pulled(), left_out, fop), rows, {"x": None, "fop": None}) == (fop,)


# 8. balances and next_request


def test_one_balance_request_per_token():
    accounts = (pulled("a"), pulled("b"), pulled("c", "B_TOKEN"))
    assert bank_plan.balances(accounts) == (Balances("A_TOKEN"), Balances("B_TOKEN"))


def test_the_on_demand_account_s_token_is_asked_too():
    accounts = (pulled("a"), on_demand("fop", "FOP_TOKEN"))
    assert bank_plan.balances(accounts) == (Balances("A_TOKEN"), Balances("FOP_TOKEN"))


def test_an_account_whose_rows_are_never_asked_still_has_its_balance_read():
    accounts = (pulled("a"), pulled("x", "X_TOKEN", pull="never"))
    assert bank_plan.balances(accounts) == (Balances("A_TOKEN"), Balances("X_TOKEN"))


@pytest.mark.parametrize("left_out", [
    pulled("x", "X_TOKEN", include=False),
    pulled("x", "X_TOKEN", kind="cash"),
    pulled("x", "X_TOKEN", kind="debt"),
    pulled("x", token_env=None),
], ids=["not-included", "cash", "debt", "no-token"])
def test_no_balance_request_for(left_out):
    assert bank_plan.balances((left_out, pulled())) == (Balances("A_TOKEN"),)


def statement(account_id: str, token_env: str) -> Statement:
    return Statement(account_id, token_env, RUN - timedelta(days=31), RUN)


A1, A2, B1 = statement("a1", "A_TOKEN"), statement("a2", "A_TOKEN"), statement("b1", "B_TOKEN")
NOW = RUN + timedelta(minutes=10)


def after(seconds: int) -> datetime:
    return NOW + timedelta(seconds=seconds)


@pytest.mark.parametrize("waiting, free_at, chosen, wait", [
    ((A1, B1), {"A_TOKEN": after(30)}, B1, 0),
    ((A1, B1), {"A_TOKEN": after(40), "B_TOKEN": after(20)}, B1, 20),
    ((A1,), {"A_TOKEN": after(-30)}, A1, 0),
    ((A1,), {}, A1, 0),
    ((Balances("A_TOKEN"), B1), {}, B1, 0),
    ((Balances("A_TOKEN"), B1), {"A_TOKEN": after(20), "B_TOKEN": after(20)}, B1, 20),
    ((Balances("A_TOKEN"), B1), {"A_TOKEN": after(-300), "B_TOKEN": after(-1)}, B1, 0),
    ((Balances("A_TOKEN"), B1), {"A_TOKEN": after(10), "B_TOKEN": after(20)}, Balances("A_TOKEN"), 10),
    ((A2, A1), {}, A2, 0),
    ((Balances("B_TOKEN"), Balances("A_TOKEN")), {}, Balances("B_TOKEN"), 0),
], ids=["free-token-first", "shorter-wait", "time-past", "unknown-token", "statement-before-balances",
        "statement-before-balances-both-busy", "both-past-are-equal", "earlier-balances-first",
        "given-order-statements", "given-order-balances"])
def test_the_next_request(waiting, free_at, chosen, wait):
    assert bank_plan.next_request(waiting, free_at, NOW) == (chosen, timedelta(seconds=wait))


def test_a_normal_run_is_5_requests_65_seconds_apart_on_a_token():
    accounts = (pulled("a1"), pulled("a2"), pulled("b1", "B_TOKEN"))
    waiting = [A1, A2, B1, *bank_plan.balances(accounts)]
    now, free_at, sent = RUN, {}, []
    while waiting and len(sent) < 10:
        request, wait = bank_plan.next_request(tuple(waiting), dict(free_at), now)
        now += wait
        sent.append((int((now - RUN).total_seconds()), request))
        free_at[request.token_env] = now + timedelta(seconds=65)
        waiting.remove(request)
    assert sent == [(0, A1), (0, B1), (65, A2), (65, Balances("B_TOKEN")), (130, Balances("A_TOKEN"))]


# ---------------------------------------------------------------- the bar


def shares(share: float, *left: int) -> list[float]:
    found = []
    for steps in left:
        share = bank_plan.next_share(share, steps)
        found.append(share)
    return found


def test_four_planned_steps_are_four_quarters():
    assert shares(0.0, 4, 3, 2, 1) == [0.25, 0.5, 0.75, 1.0]


def test_a_plan_that_grows_never_takes_the_bar_back_and_ends_at_1():
    got = shares(0.0, 2) + shares(0.5, 4, 3, 2, 1)
    assert got[0] == 0.5
    assert got == sorted(set(got))
    assert got[-1] == 1.0


@pytest.mark.parametrize("share", [0.0, 0.1, 0.3, 0.7, 0.9999999999])
def test_the_last_step_ends_at_exactly_1(share):
    assert bank_plan.next_share(share, 1) == 1.0


@pytest.mark.parametrize("left", [0, -1])
def test_no_step_left_is_refused(left):
    with pytest.raises(ValueError):
        bank_plan.next_share(0.5, left)


# the requests left and the minutes left


def asks(token_env: str, count: int) -> list[Statement]:
    return [Statement(f"acc-{token_env}-{i}", token_env, RUN - SECOND, RUN) for i in range(count)]


@pytest.mark.parametrize(("waiting", "most"), [
    ([], 0),
    (asks("A_TOKEN", 3), 3),
    ([*asks("A_TOKEN", 2), *asks("B_TOKEN", 3)], 3),
    ([*asks("A_TOKEN", 2), Balances("A_TOKEN"), *asks("B_TOKEN", 1), Balances("B_TOKEN")], 3),
], ids=["nothing", "one-token", "the-second-has-more", "statements-and-balances"])
def test_most_left_counts_the_token_with_the_most_requests(waiting, most):
    assert bank_plan.most_left(waiting) == most


@pytest.mark.parametrize(("left", "minutes"), [(0, 1), (1, 2), (4, 5), (5, 6)])
def test_minutes_left_is_the_gaps_and_half_a_minute_rounded_up(left, minutes):
    assert bank_plan.minutes_left(left) == minutes
