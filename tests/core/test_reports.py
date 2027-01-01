from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from moneyflow.core.cycles import Cycle
from moneyflow.core.model import Account, BuildRefused, LedgerEntry
from moneyflow.core.reports import (
    CycleDays, cash_at, cash_in_hand, category_totals, cycle_days, month_summaries, open_cycle,
)
from tests.core._builders import inputs


def entry(
    amount: str,
    day: int = 5,
    category: str | None = "Cafe",
    subcategory: str | None = None,
    currency: str = "UAH",
    status: str = "kept",
    tid: str = "t",
    budget_month: str | None = None,
    direction: str = "expense",
    reason: str | None = None,
    account_id: str = "acc1",
    month: int = 1,
) -> LedgerEntry:
    return LedgerEntry(
        transaction_id=tid,
        part=0,
        date=date(2026, month, day),
        account_id=account_id,
        category=category,
        subcategory=subcategory,
        amount=Decimal(amount),
        currency=currency,
        status=status,  # type: ignore[arg-type]
        reason=reason,
        decided_by=None,
        direction=direction,  # type: ignore[arg-type]
        via=None,
        budget_month=budget_month,
        amount_uah=None,
        rate=None,
        rate_kind=None,
    )


FROM, TO = date(2026, 1, 1), date(2026, 1, 31)


def test_totals_sum_kept_only():
    ledger = (
        entry("-10.00", tid="a"),
        entry("-5.50", tid="b"),
        entry("-99.00", status="excluded", tid="c"),
        entry("-77.00", status="unresolved", category=None, tid="d"),
    )
    assert category_totals(ledger, start=FROM, end=TO) == {("Cafe", None, "UAH"): Decimal("-15.50")}


def test_dates_inclusive_both_ends():
    ledger = (
        entry("-1.00", day=1, tid="a"),
        entry("-2.00", day=10, tid="b"),
        entry("-4.00", day=31, tid="c"),
    )
    assert category_totals(ledger, start=date(2026, 1, 1), end=date(2026, 1, 31)) == {("Cafe", None, "UAH"): Decimal("-7.00")}
    assert category_totals(ledger, start=date(2026, 1, 2), end=date(2026, 1, 30)) == {("Cafe", None, "UAH"): Decimal("-2.00")}
    assert category_totals(ledger, start=date(2026, 1, 1), end=date(2026, 1, 9)) == {("Cafe", None, "UAH"): Decimal("-1.00")}
    assert category_totals(ledger, start=date(2026, 1, 11), end=date(2026, 1, 31)) == {("Cafe", None, "UAH"): Decimal("-4.00")}


def test_currency_kept_apart():
    ledger = (entry("-10.00", tid="a"), entry("-3.00", currency="USD", tid="b"))
    assert category_totals(ledger, start=FROM, end=TO) == {
        ("Cafe", None, "UAH"): Decimal("-10.00"),
        ("Cafe", None, "USD"): Decimal("-3.00"),
    }


def test_subcategory_none_is_its_own_key():
    ledger = (entry("-1.00", tid="a"), entry("-2.00", subcategory="Coffee", tid="b"))
    assert category_totals(ledger, start=FROM, end=TO) == {
        ("Cafe", None, "UAH"): Decimal("-1.00"),
        ("Cafe", "Coffee", "UAH"): Decimal("-2.00"),
    }


def test_empty_ledger_gives_empty_totals():
    assert category_totals((), start=FROM, end=TO) == {}


def test_kept_entry_without_category_refuses():
    with pytest.raises(BuildRefused) as e:
        category_totals((entry("-1.00", category=None, tid="bad"),), start=FROM, end=TO)
    assert e.value.transaction_id == "bad"


JAN = Cycle("2026-01", date(2026, 1, 1), date(2026, 1, 31))
FEB_OPEN = Cycle("2026-02", date(2026, 2, 1), None)


def _inp(today: date = date(2026, 2, 10), accounts=None):
    return replace(inputs(accounts=accounts or ()), today=today)


def test_income_and_total_actual_per_currency():
    ledger = (
        entry("100.00", direction="income", budget_month="2026-01", tid="a"),
        entry("10.00", direction="income", currency="USD", budget_month="2026-01", tid="b"),
        entry("-30.00", budget_month="2026-01", tid="c"),
        entry("-2.00", currency="USD", budget_month="2026-01", tid="d"),
        entry("-5.00", budget_month="2026-02", tid="e"),
    )
    (jan, feb) = month_summaries(ledger, (JAN, FEB_OPEN), _inp())
    assert dict(jan.income) == {"UAH": Decimal("100.00"), "USD": Decimal("10.00")}
    assert dict(jan.total_actual) == {"UAH": Decimal("-30.00"), "USD": Decimal("-2.00")}
    assert dict(feb.income) == {} and dict(feb.total_actual) == {"UAH": Decimal("-5.00")}


def test_total_actual_includes_uncategorised():
    ledger = (entry("-7.00", status="unresolved", category=None, budget_month="2026-01"),)
    (jan,) = month_summaries(ledger, (JAN,), _inp())
    assert dict(jan.total_actual) == {"UAH": Decimal("-7.00")}


def test_total_actual_excludes_outside_cycle():
    ledger = (
        entry("-7.00", status="outside_cycle", category=None, tid="a"),
        entry("-9.00", status="excluded", budget_month="2026-01", tid="b"),
        entry("-1.00", budget_month="2026-01", tid="c"),
    )
    (jan,) = month_summaries(ledger, (JAN,), _inp())
    assert dict(jan.total_actual) == {"UAH": Decimal("-1.00")}


def test_a_waiting_row_is_in_no_summary():
    waiting = dict(status="waiting", direction="income", budget_month=None)
    ledger = (
        entry("-1.00", budget_month="2026-01", tid="a"),
        entry("500.00", tid="w", **waiting),
        entry("70.00", account_id="cash", tid="wc", **waiting),
    )
    (jan,) = month_summaries(ledger, (JAN,), _inp(accounts=(CARD, CASH)))
    assert dict(jan.income) == {}
    assert dict(jan.total_actual) == {"UAH": Decimal("-1.00")}
    assert jan.cash_in_hand == Decimal("100.00")
    assert category_totals(ledger, start=FROM, end=TO) == {("Cafe", None, "UAH"): Decimal("-1.00")}


def test_open_cycle_days_total_is_previous_length():
    (jan, feb) = month_summaries((), (JAN, FEB_OPEN), _inp())
    assert (jan.days_total, feb.days_total, feb.cycle_open, jan.cycle_open) == (31, 31, True, False)
    (only,) = month_summaries((), (FEB_OPEN,), _inp())
    assert (only.days_total, only.days_left) == (None, None)


def test_days_left_from_today():
    assert month_summaries((), (JAN, FEB_OPEN), _inp(today=date(2026, 2, 10)))[1].days_left == 21
    assert month_summaries((), (JAN, FEB_OPEN), _inp(today=date(2026, 2, 1)))[1].days_left == 30
    assert month_summaries((), (JAN, FEB_OPEN), _inp(today=date(2026, 4, 1)))[1].days_left == 0


def test_a_cycle_that_has_not_started_shows_no_days():
    feb = month_summaries((), (JAN, FEB_OPEN), _inp(today=date(2026, 1, 25)))[1]
    assert (feb.cycle_open, feb.days_total, feb.days_left) == (False, None, None)


def test_closed_cycle_has_no_days_left():
    assert month_summaries((), (JAN, FEB_OPEN), _inp())[0].days_left == 0


def test_zero_length_closed_cycle_refuses():
    with pytest.raises(BuildRefused, match="2026-01"):
        month_summaries((), (Cycle("2026-01", date(2026, 1, 5), date(2026, 1, 4)),), _inp())


CUTOVER = date(2026, 1, 10)
CASH = Account(id="cash", name="cash", currency="UAH", owner="o", role="main", include=True, cash_from=CUTOVER,
               fx_income_floor_step=Decimal("5"), cash_opening=Decimal("100.00"), kind="cash")
CARD = Account(id="acc1", name="acc1", currency="UAH", owner="o", role="main", include=True, cash_from=None,
               fx_income_floor_step=Decimal("5"), cash_opening=None, kind="bank")


def test_cash_in_hand_before_cutover_is_none():
    early = Cycle("2025-12", date(2025, 12, 1), date(2026, 1, 9))
    assert cash_in_hand(early, (), _inp(accounts=(CARD, CASH))) is None
    assert cash_in_hand(JAN, (), _inp(accounts=(CARD,))) is None


def test_cash_in_hand_on_the_cutover_day_is_the_opening_not_none():
    on_cutover = Cycle("2025-12", date(2025, 12, 1), CUTOVER)
    assert cash_in_hand(on_cutover, (), _inp(accounts=(CARD, CASH))) == Decimal("100.00")


def test_cash_in_hand_adds_withdrawals_subtracts_deposits_and_spending():
    ledger = (
        entry("-50.00", status="excluded", reason="cash-withdrawal", day=12, tid="w"),
        entry("-20.00", status="excluded", reason="cash-deposit", day=13, tid="d1"),
        entry("10.00", status="excluded", reason="cash-deposit", day=14, direction="income", tid="d2"),
        entry("-30.00", day=15, account_id="cash", tid="s", budget_month="2026-01"),
        entry("-999.00", day=15, tid="other"),
        entry("-500.00", status="excluded", reason="cash-withdrawal", day=9, tid="early"),
        entry("-40.00", status="excluded", reason="internal-transfer", day=16, tid="skip"),
    )
    assert cash_in_hand(JAN, ledger, _inp(accounts=(CARD, CASH))) == Decimal("90.00")


def test_cash_in_hand_open_cycle_stops_at_today():
    ledger = (
        entry("-30.00", day=14, month=1, account_id="cash", tid="in", budget_month="2026-01"),
        entry("-5.00", day=20, month=1, account_id="cash", tid="late", budget_month="2026-01"),
    )
    open_jan = Cycle("2026-01", date(2026, 1, 1), None)
    assert cash_in_hand(open_jan, ledger, _inp(today=date(2026, 1, 15), accounts=(CARD, CASH))) == Decimal("70.00")
    assert cash_in_hand(open_jan, ledger, _inp(today=date(2026, 1, 20), accounts=(CARD, CASH))) == Decimal("65.00")


def test_cash_in_hand_counts_kept_and_unresolved_cash_spending():
    for status in ("kept", "unresolved"):
        ledger = (entry("-30.00", day=15, account_id="cash", status=status, budget_month="2026-01", category=None),)
        assert cash_in_hand(JAN, ledger, _inp(accounts=(CARD, CASH))) == Decimal("70.00"), status


def test_cash_in_hand_ignores_excluded_and_outside_cycle_cash_spending():
    for status in ("excluded", "outside_cycle"):
        ledger = (entry("-30.00", day=15, account_id="cash", status=status, reason="x", budget_month=None),)
        assert cash_in_hand(JAN, ledger, _inp(accounts=(CARD, CASH))) == Decimal("100.00"), status


def test_month_summary_carries_cash_in_hand():
    (jan,) = month_summaries((entry("-30.00", day=15, account_id="cash", budget_month="2026-01"),), (JAN,), _inp(accounts=(CARD, CASH)))
    assert jan.cash_in_hand == Decimal("70.00")


def test_category_totals_by_budget_month():
    ledger = (
        entry("-1.00", budget_month="2026-01", tid="a", day=1),
        entry("-2.00", budget_month="2026-02", tid="b", day=1),
        entry("-4.00", budget_month="2026-01", tid="c", day=31),
        entry("-8.00", status="outside_cycle", tid="d"),
    )
    assert category_totals(ledger, budget_month="2026-01") == {("Cafe", None, "UAH"): Decimal("-5.00")}
    assert category_totals(ledger, budget_month="2026-03") == {}


def test_category_totals_refuses_month_with_dates_or_nothing():
    with pytest.raises(BuildRefused):
        category_totals((), budget_month="2026-01", start=FROM, end=TO)
    with pytest.raises(BuildRefused):
        category_totals(())
    with pytest.raises(BuildRefused):
        category_totals((), start=FROM)


@pytest.mark.parametrize("dates", [{"start": FROM}, {"end": TO}])
def test_category_totals_refuses_a_month_with_either_date(dates):
    with pytest.raises(BuildRefused, match="not both"):
        category_totals((), budget_month="2026-01", **dates)


def test_one_day_closed_cycle_has_a_length_of_one():
    (one,) = month_summaries((), (Cycle("2026-01", date(2026, 1, 5), date(2026, 1, 5)),), _inp())
    assert (one.days_total, one.days_left) == (1, 0)


def test_cash_in_hand_counts_spending_on_the_cutover_day_and_the_cycle_end_day():
    ledger = (
        entry("-30.00", day=10, account_id="cash", budget_month="2026-01", tid="first"),
        entry("-5.00", day=31, account_id="cash", budget_month="2026-01", tid="last"),
        entry("-1.00", day=9, account_id="cash", budget_month="2026-01", tid="before"),
        entry("-2.00", day=1, month=2, account_id="cash", budget_month="2026-01", tid="after"),
    )
    assert cash_in_hand(JAN, ledger, _inp(accounts=(CARD, CASH))) == Decimal("65.00")


@pytest.mark.parametrize("changes", [{"status": "kept", "budget_month": None}, {"status": "excluded", "reason": "x", "budget_month": "2026-01"}])
def test_cash_spending_counts_only_when_open_and_in_a_cycle(changes):
    ledger = (entry("-30.00", day=15, account_id="cash", **changes),)
    assert cash_in_hand(JAN, ledger, _inp(accounts=(CARD, CASH))) == Decimal("100.00")


def test_open_cycle_days_total_is_the_length_of_the_cycle_just_before_it():
    cycles = (Cycle("2026-01", date(2026, 1, 1), date(2026, 1, 10)), Cycle("2026-02", date(2026, 1, 11), date(2026, 2, 9)), FEB_OPEN)
    assert [s.days_total for s in month_summaries((), cycles, _inp())] == [10, 30, 30]


@pytest.mark.parametrize("day, left", [(1, 30), (15, 16), (31, 0)])
def test_the_cycle_today_falls_into_is_open_until_the_next_one_starts(day, left):
    jan, feb = month_summaries((), (JAN, FEB_OPEN), _inp(today=date(2026, 1, day)))
    assert (jan.cycle_open, jan.days_total, jan.days_left) == (True, 31, left)
    assert feb.cycle_open is False


def test_before_any_cycle_has_started_the_first_one_is_open_on_its_first_day():
    jan, feb = month_summaries((), (JAN, FEB_OPEN), _inp(today=date(2025, 12, 20)))
    assert (jan.cycle_open, jan.days_total, jan.days_left) == (True, 31, 30)
    assert feb.cycle_open is False


def test_an_open_cycle_with_an_end_counts_its_own_length_not_the_one_before():
    cycles = (Cycle("2026-01", date(2026, 1, 1), date(2026, 1, 10)), Cycle("2026-02", date(2026, 1, 11), date(2026, 2, 9)), FEB_OPEN)
    now = month_summaries((), cycles, _inp(today=date(2026, 1, 20)))[1]
    assert (now.cycle_open, now.days_total, now.days_left) == (True, 30, 20)


def test_the_last_cycle_becomes_open_on_its_first_day():
    def shape(today):
        return [(s.cycle_open, s.days_left) for s in month_summaries((), (JAN, FEB_OPEN), _inp(today=today))]

    assert shape(date(2026, 1, 31)) == [(True, 0), (False, None)]
    assert shape(date(2026, 2, 1)) == [(False, 0), (True, 30)]


def test_cash_in_hand_of_a_cycle_ending_after_today_stops_at_today():
    ledger = (
        entry("-30.00", day=14, account_id="cash", budget_month="2026-01", tid="in"),
        entry("-5.00", day=20, account_id="cash", budget_month="2026-01", tid="late"),
    )
    assert cash_in_hand(JAN, ledger, _inp(today=date(2026, 1, 15), accounts=(CARD, CASH))) == Decimal("70.00")


# ---------------------------------------------------------------- cycle_days

THREE = (JAN, Cycle("2026-02", date(2026, 2, 1), date(2026, 2, 28)), Cycle("2026-03", date(2026, 3, 1), None))


def _check_days(today: date, *expected: tuple[bool, int | None, int | None]) -> None:
    """(open, days_total, days_left) per cycle, and the same days as the month summaries give."""
    want = tuple(CycleDays(c.budget_month, c.start, c.end, *days) for c, days in zip(THREE, expected, strict=True))
    assert cycle_days(THREE, today) == want
    summaries = month_summaries((), THREE, _inp(today))
    assert [(s.cycle_open, s.days_total, s.days_left) for s in summaries] == list(expected)


def test_cycle_days_today_before_the_first_cycle_opens_the_first():
    _check_days(date(2025, 12, 20), (True, 31, 30), (False, None, None), (False, None, None))


def test_cycle_days_today_inside_a_cycle():
    _check_days(date(2026, 2, 10), (False, 31, 0), (True, 28, 18), (False, None, None))


def test_cycle_days_today_on_the_last_day_of_a_cycle_keeps_it_open():
    _check_days(date(2026, 2, 28), (False, 31, 0), (True, 28, 0), (False, None, None))


def test_cycle_days_today_the_day_after_a_cycle_ends_opens_the_next():
    _check_days(date(2026, 3, 1), (False, 31, 0), (False, 28, 0), (True, 28, 27))


_CYCLE = Cycle("2026-02", date(2026, 2, 5), date(2026, 3, 4))
_AFTER = date(2026, 4, 1)
_HAS_CASH = replace(CASH, cash_opening=Decimal("100.00"))


@pytest.mark.parametrize("day,counted", [
    (CUTOVER - timedelta(days=1), False), (CUTOVER, True), (_CYCLE.end, True), (_CYCLE.end + timedelta(days=1), False),
], ids=["before the start", "on the start", "on the cycle end", "after the cycle end"])
def test_cash_at_takes_the_moves_from_the_start_to_the_cycle_end(day, counted):
    expected = Decimal("107.00" if counted else "100.00")
    assert cash_at(_HAS_CASH, _CYCLE, _AFTER, [(day, Decimal("7.00"))]) == expected


@pytest.mark.parametrize("account,cycle", [
    (None, _CYCLE), (replace(_HAS_CASH, cash_from=None), _CYCLE),
    (replace(_HAS_CASH, cash_from=_CYCLE.end + timedelta(days=1)), _CYCLE),
], ids=["no account", "no start", "starts after the cycle"])
def test_cash_at_has_no_answer_without_a_started_cash_account(account, cycle):
    assert cash_at(account, cycle, _AFTER, []) is None


def test_cash_at_refuses_an_account_with_no_opening_balance():
    with pytest.raises(BuildRefused, match="has no opening balance"):
        cash_at(replace(CASH, cash_opening=None), _CYCLE, _AFTER, [])


_TWO = (Cycle("2026-01", date(2026, 1, 5), date(2026, 2, 4)), _CYCLE)


@pytest.mark.parametrize("today,month", [
    (date(2026, 1, 1), "2026-01"), (date(2026, 2, 4), "2026-01"), (date(2026, 2, 5), "2026-02")])
def test_the_open_cycle_is_the_one_today_falls_into(today, month):
    assert getattr(open_cycle(_TWO, today), "budget_month", None) == month


def test_there_is_no_open_cycle_without_cycles():
    with pytest.raises(BuildRefused, match="no open cycle"):
        open_cycle((), _AFTER)


def _cash_with_no_cycle(account, today, moves):
    try:
        return cash_at(account, None, today, moves)
    except AttributeError:
        pytest.fail("cash_at has no answer for no cycle")


_TODAY_NO_CYCLE = CUTOVER + timedelta(days=20)


@pytest.mark.parametrize("day,counted", [
    (CUTOVER - timedelta(days=1), False), (CUTOVER, True), (_TODAY_NO_CYCLE, True),
    (_TODAY_NO_CYCLE + timedelta(days=1), False),
], ids=["before the start", "on the start", "today", "tomorrow"])
def test_cash_at_with_no_cycle_takes_the_moves_from_the_start_to_today(day, counted):
    expected = Decimal("107.00" if counted else "100.00")
    assert _cash_with_no_cycle(_HAS_CASH, _TODAY_NO_CYCLE, [(day, Decimal("7.00"))]) == expected


def test_cash_at_with_no_cycle_has_no_answer_before_the_cash_start():
    account = replace(_HAS_CASH, cash_from=_TODAY_NO_CYCLE + timedelta(days=1))
    assert _cash_with_no_cycle(account, _TODAY_NO_CYCLE, []) is None
