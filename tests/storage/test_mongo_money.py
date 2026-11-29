"""Money and rates survive the store exactly: two decimals for money, the rate as given, refusal past numeric(14,2)."""

from datetime import date
from decimal import Decimal

import pytest

from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.storage.test_mongo_ledger import entry, save, seed

AMOUNTS = ("0.1", "0.2", "0.30", "1234567890.12", "0.005")
EXPECTED = ("0.10", "0.20", "0.30", "1234567890.12", "0.01")


def test_amounts_round_trip_with_two_decimals(store_conn):
    ids = [f"t{i}" for i in range(len(AMOUNTS) + 1)]
    seed(store_conn, ids)
    income = tuple(entry(t, amount=a, direction="income") for t, a in zip(ids, AMOUNTS, strict=False))
    spend = entry(ids[-1], amount="-120.50")
    save(store_conn, (*income, spend))
    loaded = store.load_ledger(store_conn)
    assert [e.amount for e in loaded] == [Decimal(a) for a in (*EXPECTED, "-120.50")]
    assert [e.amount.as_tuple().exponent for e in loaded] == [-2] * len(loaded)


def test_amount_that_rounds_to_zero_passes_the_sign_check(store_conn):
    seed(store_conn, ["t1"])
    save(store_conn, (entry("t1", amount="-0.004", direction="income"),))
    (loaded,) = store.load_ledger(store_conn)
    assert loaded.amount == Decimal("0.00")
    assert loaded.amount.as_tuple().exponent == -2


def test_rate_keeps_every_digit_and_its_exponent(store_conn):
    seed(store_conn, ["t1"])
    row = entry("t1", amount="-391.23", currency="USD", amount_uah=Decimal("-391.23"), rate=Decimal("39.123456789"), rate_kind="sell")
    save(store_conn, (row,))
    (loaded,) = store.load_ledger(store_conn)
    assert loaded.rate == Decimal("39.123456789")
    assert loaded.rate.as_tuple().exponent == -9
    assert loaded.amount_uah.as_tuple().exponent == -2


def test_date_round_trips(store_conn):
    seed(store_conn, ["t1"])
    save(store_conn, (entry("t1"),))
    assert store.load_ledger(store_conn)[0].date == date(2026, 1, 1)


@pytest.mark.parametrize("amount", ["999999999999.995", "-1000000000000.00", "123456789012345.00"])
def test_amount_past_numeric_14_2_is_refused(mongo_conn, amount):
    seed(mongo_conn, ["t1"])
    row = entry("t1", amount=amount, direction="income" if amount[0] != "-" else "expense")
    with pytest.raises(StoreRefused) as refusal:
        save(mongo_conn, (row,))
    assert refusal.value.constraint == "numeric_overflow"
    assert store.load_ledger(mongo_conn) == ()


def test_the_largest_amount_that_fits_is_stored(mongo_conn):
    seed(mongo_conn, ["t1"])
    row = entry("t1", amount="999999999999.99", direction="income")
    save(mongo_conn, (row,))
    assert store.load_ledger(mongo_conn) == (row,)
