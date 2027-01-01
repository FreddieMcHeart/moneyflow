"""MF-39/T2 spec section 7: the account rows and the total in UAH. Invented names and amounts."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from moneyflow.core.balances import overview
from moneyflow.core.model import BalanceRate, BankBalance
from tests.core._builders import account, debt_account

D = Decimal
READ = datetime(2026, 12, 19, 18, 5, tzinfo=UTC)
EARLIER = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


def bank_account(id, name=None, currency="UAH", include=True):
    return replace(account(id, currency=currency, include=include), name=name or id)


def other(id, kind, name=None, include=True):
    cash_from = date(2026, 1, 1) if kind == "cash" else None
    return replace(account(id, kind=kind, include=include, cash_from=cash_from), name=name or id)


def balances(*rows):
    """(account_id, amount, currency[, read_at]) -> the `bank` mapping."""
    return {r[0]: BankBalance(r[0], D(r[1]), r[2], r[3] if len(r) > 3 else READ, None) for r in rows}


def rate(currency, value):
    return BalanceRate(currency, D(value), date(2026, 12, 19))


def view(accounts, *, bank=None, computed=None, rates=(), base="UAH"):
    return overview(
        accounts, owner_names={"o": "Sam"}, bank=bank or {},
        computed={k: D(v) for k, v in (computed or {}).items()}, rates={r.currency: r for r in rates}, base_currency=base)


def row(rows, id):
    found = [r for r in rows if r.id == id]
    assert len(found) == 1, f"row {id} is listed {len(found)} times"
    return found[0]


def test_rows_are_ordered_bank_cash_investment_debt_then_name():
    accounts = (
        debt_account("d-b", "Bea", "0"), other("i", "investment", "Bonds"), debt_account("d-a", "Ada", "0"),
        other("c", "cash", "Cash"), bank_account("b-z", "Zed card"), bank_account("b-a", "Any card"),
    )
    _, rows = view(accounts)
    assert [r.id for r in rows] == ["b-a", "b-z", "c", "i", "d-a", "d-b"]


def test_a_bank_account_with_include_false_is_not_listed():
    accounts = (bank_account("seen"), bank_account("hidden", include=False))
    total, rows = view(accounts, bank=balances(("seen", "10.00", "UAH"), ("hidden", "99.00", "UAH")))
    assert [r.id for r in rows] == ["seen"]
    assert total.amount == D("10.00")


def test_a_debt_with_include_false_is_listed_and_counted():
    total, rows = view((debt_account("d", "Alex", "0"),), computed={"d": "2200.00"})
    assert [(r.id, r.balance) for r in rows] == [("d", D("2200.00"))]
    assert total.amount == D("2200.00")


def test_a_row_carries_the_account_fields_and_the_owner_display_name():
    _, rows = view((bank_account("acc-card", "Main card"),), bank=balances(("acc-card", "12500.00", "UAH")))
    r = row(rows, "acc-card")
    assert (r.name, r.kind, r.owner, r.currency, r.balance, r.read_at) == (
        "Main card", "bank", "Sam", "UAH", D("12500.00"), READ)


def test_the_uah_value_of_a_uah_row_is_the_balance():
    total, rows = view((bank_account("a"),), bank=balances(("a", "12500.00", "UAH")))
    assert row(rows, "a").balance_uah == D("12500.00")
    assert (total.amount, total.currency) == (D("12500.00"), "UAH")


def test_the_uah_value_of_a_usd_row_is_balance_times_rate_with_no_floor_step():
    total, rows = view(
        (bank_account("usd", currency="USD"),), bank=balances(("usd", "985.00", "USD")), rates=(rate("USD", "45.0000"),))
    assert (row(rows, "usd").balance, row(rows, "usd").balance_uah) == (D("985.00"), D("44325.00"))
    assert total.amount == D("44325.00")


def test_the_uah_value_rounds_half_up_at_the_third_decimal():
    # 0.50 * 44.25 = 22.125: half up gives 22.13, half even would give 22.12
    _, rows = view(
        (bank_account("usd", currency="USD"),), bank=balances(("usd", "0.50", "USD")), rates=(rate("USD", "44.25"),))
    assert row(rows, "usd").balance_uah == D("22.13")


def test_the_total_adds_the_rounded_values_not_the_raw_ones():
    # each row is 1.01 * 1.005 = 1.01505 -> 1.02; the raw sum 2.0301 would give 2.03
    accounts = (bank_account("u1", currency="USD"), bank_account("u2", currency="USD"))
    total, _ = view(accounts, bank=balances(("u1", "1.01", "USD"), ("u2", "1.01", "USD")), rates=(rate("USD", "1.005"),))
    assert total.amount == D("2.04")
    assert total.by_kind == (("bank", D("2.04")),)


def test_a_negative_balance_lowers_the_total():
    total, rows = view(
        (bank_account("a"), bank_account("b")), bank=balances(("a", "100.00", "UAH"), ("b", "-30.00", "UAH")))
    assert row(rows, "b").balance_uah == D("-30.00")
    assert total.amount == D("70.00")


def test_an_account_with_no_balance_has_nulls_and_is_left_out():
    total, rows = view((bank_account("a"), bank_account("manual")), bank=balances(("a", "10.00", "UAH")))
    r = row(rows, "manual")
    assert (r.balance, r.balance_uah, r.read_at, r.stale) == (None, None, None, False)
    assert total.left_out == ("manual",)
    assert total.amount == D("10.00")


def test_a_balance_in_another_currency_than_the_account_is_not_shown():
    # the account's currency was changed after the balance was stored
    total, rows = view(
        (bank_account("usd", currency="USD"), bank_account("a")),
        bank=balances(("usd", "9000.00", "UAH"), ("a", "10.00", "UAH", EARLIER)), rates=(rate("USD", "45.0000"),))
    r = row(rows, "usd")
    assert (r.balance, r.balance_uah, r.read_at) == (None, None, None)
    assert (total.amount, total.left_out) == (D("10.00"), ("usd",))
    assert row(rows, "a").stale is False


def test_a_row_with_no_rate_shows_the_balance_and_is_left_out():
    total, rows = view(
        (bank_account("a"), bank_account("usd", currency="USD")),
        bank=balances(("a", "10.00", "UAH"), ("usd", "5.00", "USD")))
    r = row(rows, "usd")
    assert (r.balance, r.balance_uah) == (D("5.00"), None)
    assert total.left_out == ("usd",)
    assert total.amount == D("10.00")
    assert total.rates == ()


def test_by_kind_sums_to_the_total_in_row_order_and_leaves_out_the_same_rows():
    accounts = (
        debt_account("d", "Alex", "0"), other("c", "cash"), bank_account("b1"), bank_account("b2"),
        other("i", "investment"),
    )
    total, _ = view(
        accounts, bank=balances(("b1", "100.00", "UAH")), computed={"c": "20.00", "d": "3.00"})
    assert total.by_kind == (("bank", D("100.00")), ("cash", D("20.00")), ("debt", D("3.00")))
    assert total.amount == D("123.00")
    assert total.left_out == ("b2", "i")


def _stale_view(*reads):
    ids = [f"a{n}" for n in range(len(reads))]
    _, rows = view(
        tuple(bank_account(i) for i in ids),
        bank=balances(*((i, "1.00", "UAH", at) for i, at in zip(ids, reads))))
    return [row(rows, i).stale for i in ids]


def test_a_row_older_than_the_newest_bank_read_is_stale():
    assert _stale_view(READ, EARLIER) == [False, True]


def test_accounts_read_minutes_apart_in_one_load_are_not_stale():
    assert _stale_view(READ, READ - timedelta(minutes=1), READ - timedelta(minutes=30)) == [False, False, False]


def test_a_row_is_stale_only_when_read_more_than_an_hour_before_the_newest():
    hour = timedelta(hours=1)
    assert _stale_view(READ, READ - hour, READ - hour - timedelta(seconds=1)) == [False, False, True]


def test_an_account_missed_by_a_later_load_the_same_day_is_stale():
    assert _stale_view(READ, READ - timedelta(hours=3)) == [False, True]


def test_a_row_read_at_the_newest_time_is_not_stale():
    assert _stale_view(READ, READ, EARLIER) == [False, False, True]


def test_no_row_is_stale_when_all_reads_are_equally_old():
    assert _stale_view(EARLIER, EARLIER) == [False, False]


def test_a_newer_read_of_an_unlisted_account_makes_no_row_stale():
    accounts = (bank_account("a"), bank_account("hidden", include=False))
    _, rows = view(accounts, bank=balances(("a", "1.00", "UAH", EARLIER), ("hidden", "1.00", "UAH", READ)))
    assert row(rows, "a").stale is False


@pytest.mark.parametrize(("id", "accounts"), [("c", other("c", "cash")), ("d", debt_account("d", "Alex", "0"))])
def test_cash_and_debt_rows_are_never_stale(id, accounts):
    _, rows = view(
        (bank_account("a"), accounts), bank=balances(("a", "1.00", "UAH")), computed={id: "5.00"})
    r = row(rows, id)
    assert (r.balance, r.balance_uah, r.read_at, r.stale) == (D("5.00"), D("5.00"), None, False)


def test_rates_lists_only_the_currencies_a_counted_row_uses():
    accounts = (bank_account("usd", currency="USD"), bank_account("usd2", currency="USD"),
                bank_account("gbp", currency="GBP"))
    total, _ = view(
        accounts, bank=balances(("usd", "1.00", "USD"), ("usd2", "1.00", "USD")),
        rates=(rate("USD", "45.0000"), rate("EUR", "50.0000"), rate("GBP", "60.0000")))
    assert total.rates == (rate("USD", "45.0000"),)


def test_an_investment_account_with_no_balance_is_listed_and_left_out():
    total, rows = view((other("i", "investment", include=False),))
    r = row(rows, "i")
    assert (r.kind, r.balance, r.balance_uah, r.stale) == ("investment", None, None, False)
    assert total.left_out == ("i",)
    assert total.amount == D("0")


# ---------------------------------------------------------------- MF-45/T1: the balance with the credit limit


def limited(id, own, limit, currency="UAH"):
    """The `bank` mapping of one card with a credit limit."""
    return {id: BankBalance(id, D(own), currency, READ, None if limit is None else D(limit))}


def test_available_is_own_money_plus_the_limit_below_zero():
    _, rows = view((bank_account("a"),), bank=limited("a", "-3200.00", "20000.00"))
    assert row(rows, "a").available == D("16800.00")


def test_available_of_one_cent_own_and_one_cent_limit_is_two_cents():
    _, rows = view((bank_account("a"),), bank=limited("a", "0.01", "0.01"))
    assert row(rows, "a").available == D("0.02")


def test_available_is_none_with_no_limit():
    _, rows = view((bank_account("a"),), bank=limited("a", "10.00", None))
    assert row(rows, "a").available is None


def test_available_is_none_with_no_balance_read():
    _, rows = view((bank_account("a"),))
    assert row(rows, "a").available is None


def test_available_of_a_foreign_currency_row_stays_in_the_account_currency():
    _, rows = view(
        (bank_account("usd", currency="USD"),), bank=limited("usd", "-10.00", "500.00", "USD"),
        rates=(rate("USD", "45.0000"),))
    assert row(rows, "usd").available == D("490.00")


def _with_and_without_a_limit():
    accounts = (bank_account("a"), bank_account("usd", currency="USD"), bank_account("never"))
    return [
        view(accounts, bank=limited("a", "-3200.00", limit) | limited("usd", "5.00", limit, "USD"))
        for limit in (None, "20000.00")
    ]


def test_the_total_is_the_same_with_and_without_a_limit():
    (without, _), (with_limit, _) = _with_and_without_a_limit()
    assert (with_limit.amount, with_limit.by_kind, with_limit.left_out) == (
        without.amount, without.by_kind, without.left_out)


def test_a_limit_does_not_change_the_balance_or_its_uah_value():
    (_, without), (_, with_limit) = _with_and_without_a_limit()
    assert [(r.id, r.balance, r.balance_uah) for r in with_limit] == [
        (r.id, r.balance, r.balance_uah) for r in without]


@pytest.mark.parametrize(("id", "other_account"), [
    ("c", other("c", "cash")), ("i", other("i", "investment")), ("d", debt_account("d", "Alex", "0"))])
def test_available_is_none_for_cash_investment_and_debt_rows(id, other_account):
    _, rows = view((other_account,), computed={id: "5.00"})
    assert row(rows, id).available is None


# ---------------------------------------------------------------- the base currency (MF-50/T3)

def test_the_total_is_in_the_base_currency_and_needs_no_rate():
    accounts = (bank_account("one", currency="EUR"), bank_account("two", currency="EUR"))
    total, rows = view(accounts, bank=balances(("one", "10.25", "EUR"), ("two", "4.00", "EUR")), base="EUR")
    assert (total.amount, total.currency, total.rates, total.left_out) == (D("14.25"), "EUR", (), ())
    assert row(rows, "one").balance_uah == D("10.25")


def test_an_account_in_another_currency_than_the_base_has_no_value_and_is_left_out():
    accounts = (bank_account("eur", currency="EUR"), bank_account("uah"))
    total, rows = view(
        accounts, bank=balances(("eur", "10.00", "EUR"), ("uah", "99.00", "UAH")),
        rates=(rate("EUR", "45.0000"),), base="EUR")
    assert (row(rows, "uah").balance_uah, total.left_out, total.amount) == (None, ("uah",), D("10.00"))
