"""MF-39/T2 spec section 7, Storage: bank balances and their rates. Invented names and amounts."""

from datetime import UTC, date, datetime
from decimal import Decimal

from bson.decimal128 import Decimal128

from moneyflow.core.model import BalanceRate, BankBalance
from moneyflow.storage import mongo, mongo_checks, store
from tests.core._builders import TODAY, account, owner

D = Decimal
READ = datetime(2026, 12, 19, 18, 5, 7, tzinfo=UTC)
OLDER = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
NEWER = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def seed(conn):
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account("acc1"), account("acc2"), account("usd", currency="USD")),
        transactions=(), rules=(), rulings=(), categories=(), fx_rates=(), category_colours={})


def bal(account_id="acc1", amount="10.00", currency="UAH", read_at=READ, limit=None):
    return BankBalance(
        account_id, None if amount is None else D(amount), currency, read_at, None if limit is None else D(limit))


def usd_rate(rate="45.0000", day=19, currency="USD"):
    return BalanceRate(currency, D(rate), date(2026, 12, day))


def stored(conn):
    """account id -> (amount, currency, read_at as aware UTC); currency -> (rate, date)."""
    balances, rates = store.load_balances(conn)
    utc = lambda t: t if t.tzinfo else t.replace(tzinfo=UTC)
    assert all(k == v.account_id for k, v in balances.items())
    assert all(k == v.currency for k, v in rates.items())
    return (
        {k: (v.amount, v.currency, utc(v.read_at)) for k, v in balances.items()},
        {k: (v.rate, v.date) for k, v in rates.items()},
    )


def test_save_and_load_give_the_same_values_time_included(store_conn):
    seed(store_conn)
    skipped = store.save_balances(
        store_conn, (bal(amount="12500.00"), bal("usd", "985.00", "USD")), (usd_rate(),))
    assert skipped == ()
    assert stored(store_conn) == (
        {"acc1": (D("12500.00"), "UAH", READ), "usd": (D("985.00"), "USD", READ)},
        {"USD": (D("45.0000"), date(2026, 12, 19))},
    )


def test_a_newer_read_replaces_the_row_and_an_older_one_is_skipped(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal(amount="1.00"),), ())
    store.save_balances(store_conn, (bal(amount="2.00", read_at=NEWER),), ())
    store.save_balances(store_conn, (bal(amount="3.00", read_at=OLDER),), ())
    assert stored(store_conn)[0] == {"acc1": (D("2.00"), "UAH", NEWER)}


def test_the_same_read_and_rate_day_with_other_numbers_replace_the_stored_ones(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal(amount="1.00"),), (usd_rate("45.0000"),))
    store.save_balances(store_conn, (bal(amount="2.00"),), (usd_rate("45.5000"),))
    assert stored(store_conn) == ({"acc1": (D("2.00"), "UAH", READ)}, {"USD": (D("45.5000"), date(2026, 12, 19))})


def test_an_older_row_does_not_stop_the_other_rows(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal(amount="1.00"),), ())
    store.save_balances(store_conn, (bal(amount="3.00", read_at=OLDER), bal("acc2", "4.00", read_at=OLDER)), ())
    assert stored(store_conn)[0] == {"acc1": (D("1.00"), "UAH", READ), "acc2": (D("4.00"), "UAH", OLDER)}


def test_a_rate_with_an_older_date_is_skipped(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (), (usd_rate("45.0000", day=19),))
    store.save_balances(store_conn, (), (usd_rate("46.0000", day=20),))
    store.save_balances(store_conn, (), (usd_rate("44.0000", day=18),))
    assert stored(store_conn)[1] == {"USD": (D("46.0000"), date(2026, 12, 20))}


def test_an_unknown_account_is_skipped_returned_and_the_others_saved(store_conn):
    seed(store_conn)
    skipped = store.save_balances(store_conn, (bal("ghost"), bal("acc1", "7.00")), ())
    assert skipped == ("ghost",)
    assert stored(store_conn)[0] == {"acc1": (D("7.00"), "UAH", READ)}


def test_a_balance_in_another_currency_than_the_account_is_skipped_and_returned(store_conn):
    seed(store_conn)
    skipped = store.save_balances(store_conn, (bal("usd", "5.00", "UAH"), bal("acc1", "7.00")), ())
    assert skipped == ("usd",)
    assert stored(store_conn)[0] == {"acc1": (D("7.00"), "UAH", READ)}


def test_a_negative_amount_is_saved(store_conn):
    seed(store_conn)
    assert store.save_balances(store_conn, (bal(amount="-5.50"),), ()) == ()
    assert stored(store_conn)[0] == {"acc1": (D("-5.50"), "UAH", READ)}


def test_a_save_without_a_row_deletes_nothing(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal("acc1", "1.00"), bal("acc2", "2.00")), (usd_rate(),))
    store.save_balances(store_conn, (bal("acc1", "3.00", read_at=NEWER),), ())
    store.save_balances(store_conn, (), ())
    balances, rates = stored(store_conn)
    assert balances == {"acc1": (D("3.00"), "UAH", NEWER), "acc2": (D("2.00"), "UAH", READ)}
    assert rates == {"USD": (D("45.0000"), date(2026, 12, 19))}


def test_both_collections_are_listed_in_collections_and_not_as_inputs():
    assert {"balances", "balance_rates"} <= set(mongo.COLLECTIONS)
    assert not {"balances", "balance_rates"} & set(mongo_checks.INPUT_COLLECTIONS)


def test_load_inputs_is_equal_with_and_without_balances(store_conn):
    seed(store_conn)
    before = store.load_inputs(store_conn, today=TODAY)
    store.save_balances(store_conn, (bal(),), (usd_rate(),))
    assert store.load_inputs(store_conn, today=TODAY) == before
    assert set(store.load_balances(store_conn)[0]) == {"acc1"}  # something was really saved


# ---------------------------------------------------------------- MF-45/T1: the credit limit


def limit_of(conn, account_id="acc1"):
    return store.load_balances(conn)[0][account_id].credit_limit


def document(conn, account_id="acc1"):
    return conn.db.balances.find_one({"_id": account_id})


def test_a_limit_is_stored_as_decimal128_and_loads_exactly(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal(limit="999999999999.99"),), ())
    raw = document(store_conn).get("credit_limit")
    assert isinstance(raw, Decimal128)
    assert raw.to_decimal() == D("999999999999.99")
    assert limit_of(store_conn) == D("999999999999.99")


def test_no_limit_is_stored_as_null_with_the_field_present(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal(),), ())
    assert "credit_limit" in document(store_conn)
    assert document(store_conn)["credit_limit"] is None
    assert limit_of(store_conn) is None


def test_a_document_without_a_credit_limit_loads_as_none(store_conn):
    seed(store_conn)
    store_conn.db.balances.insert_one(
        {"_id": "acc1", "amount": Decimal128("10.00"), "currency": "UAH", "read_at": READ})
    assert limit_of(store_conn) is None


def test_a_newer_read_with_no_limit_clears_the_stored_limit(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal(limit="20000.00"),), ())
    assert limit_of(store_conn) == D("20000.00")
    store.save_balances(store_conn, (bal(read_at=NEWER),), ())
    assert limit_of(store_conn) is None


def test_an_older_read_is_skipped_whole_limit_included(store_conn):
    seed(store_conn)
    store.save_balances(store_conn, (bal(amount="1.00", limit="20000.00"),), ())
    store.save_balances(store_conn, (bal(amount="3.00", read_at=OLDER, limit="500.00"),), ())
    assert stored(store_conn)[0] == {"acc1": (D("1.00"), "UAH", READ)}
    assert limit_of(store_conn) == D("20000.00")
