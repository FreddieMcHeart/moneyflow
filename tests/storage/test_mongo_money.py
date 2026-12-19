"""Money and rates survive the store exactly: two decimals for money, the rate as given, refusal past numeric(14,2)."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.storage import mongo, store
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
    assert not loaded.amount.is_signed(), "Postgres numeric has no negative zero"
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


INPUT_MONEY = (
    ("accounts", "fx_income_floor_step"), ("accounts", "cash_opening"), ("transactions", "amount"),
    ("accounts", "opening_balance"), ("plan_lines", "amount"),
)
MONEY_VALUES = ("0.1", "0.30", "1234567890.12", "999999999999.99", "0.005")
MONEY_EXPECTED = ("0.10", "0.30", "1234567890.12", "999999999999.99", "0.01")
RATE_VALUES = ("41.5", "39.123456789", "0.12345678901234567890", "1E+3")


@pytest.mark.parametrize(("collection", "column"), INPUT_MONEY)
def test_input_money_column_round_trips_with_two_decimals(collection, column):
    for given, expected in zip(MONEY_VALUES, MONEY_EXPECTED, strict=True):
        doc = mongo._to_document(collection, {mongo._primary_key(collection): "k", column: Decimal(given)})
        back = mongo._from_document(collection, doc)[column]
        assert back == Decimal(expected)
        assert back.as_tuple().exponent == -2


def test_input_money_column_none_stays_none():
    doc = mongo._to_document("accounts", {"id": "a", "cash_opening": None})
    assert mongo._from_document("accounts", doc)["cash_opening"] is None


@pytest.mark.parametrize("given", RATE_VALUES)
def test_fx_rate_keeps_every_digit_and_its_exponent(given):
    doc = mongo._to_document("fx_rates", {"id": "f", "rate": Decimal(given)})
    back = mongo._from_document("fx_rates", doc)["rate"]
    assert back == Decimal(given)
    assert back.as_tuple().exponent == Decimal(given).as_tuple().exponent


def test_money_is_stored_as_decimal128_never_a_float():
    doc = mongo._to_document("transactions", {"id": "t", "amount": Decimal("10.50")})
    assert isinstance(doc["amount"], Decimal128)


def test_transaction_time_is_stored_as_naive_utc():
    aware = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    doc = mongo._to_document("transactions", {"id": "t", "time": aware})
    assert doc["time"] == datetime(2026, 1, 1, 10, 0) and doc["time"].tzinfo is None
    naive = datetime(2026, 1, 1, 12, 0)
    assert mongo._to_document("transactions", {"id": "t", "time": naive})["time"] == naive
    assert mongo._from_document("transactions", doc)["time"] == datetime(2026, 1, 1, 10, 0)


def test_dates_text_lists_and_json_round_trip_and_the_id_is_the_key():
    owner = {"id": "o", "display": "O", "counterparty_strings": ["a", "b"], "budget": True}
    doc = mongo._to_document("owners", owner)
    assert doc["_id"] == "o" and mongo._from_document("owners", doc) == owner
    rule = {"id": "r", "match": {"x": ["y"]}, "result": {"category": "c", "subcategory": None}}
    assert mongo._from_document("rules", mongo._to_document("rules", rule))["match"] == {"x": ["y"]}
    day = mongo._to_document("fx_rates", {"id": "f", "date": date(2026, 1, 2)})
    assert day["date"] == datetime(2026, 1, 2) and mongo._from_document("fx_rates", day)["date"] == date(2026, 1, 2)
    assert mongo._to_document("categories", {"name": "Food", "created_by": "import"})["_id"] == "Food"
