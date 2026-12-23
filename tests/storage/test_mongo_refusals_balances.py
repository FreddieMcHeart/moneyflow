"""MF-39/T2 spec section 7: what the store refuses for balances, and that a refused or failed save writes nothing."""

from decimal import Decimal

import pytest
from pymongo.collection import Collection

from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.storage.test_balances import NEWER, bal, seed, stored, usd_rate

_WRITES = (
    "insert_one", "insert_many", "replace_one", "update_one", "update_many", "bulk_write", "find_one_and_replace",
    "find_one_and_update",
)


@pytest.fixture
def kept(store_conn):
    """A store holding one balance and one rate; a refused save must leave exactly this behind."""
    seed(store_conn)
    store.save_balances(store_conn, (bal("acc1", "1.00"),), (usd_rate(),))
    return store_conn


def _refused(conn, constraint, balances, rates):
    before = stored(conn)
    with pytest.raises(StoreRefused) as refusal:
        store.save_balances(conn, balances, rates)
    assert str(refusal.value) == constraint
    assert stored(conn) == before


@pytest.mark.parametrize("rate", ["0", "-1.0000"])
def test_a_rate_that_is_not_above_zero_is_refused(kept, rate):
    _refused(kept, "balance_rates_rate_check", (bal("acc2", "2.00"),), (usd_rate(rate, day=20),))


@pytest.mark.parametrize("field", ["amount", "currency", "read_at"])
def test_a_balance_with_a_missing_field_is_refused_by_name(kept, field):
    values = {"account_id": "acc2", "amount": "2.00", "currency": "UAH", "read_at": NEWER, field: None}
    _refused(kept, f"balances_{field}_not_null", (bal(**values),), ())


@pytest.mark.parametrize("field", ["rate", "date"])
def test_a_rate_with_a_missing_field_is_refused_by_name(kept, field):
    bad = usd_rate(day=20)
    object.__setattr__(bad, field, None)
    _refused(kept, f"balance_rates_{field}_not_null", (bal("acc2", "2.00"),), (bad,))


def test_a_failure_in_the_middle_of_a_save_leaves_nothing_written(kept, monkeypatch):
    before = stored(kept)
    calls = []

    def failing(real):
        def write(self, *args, **kwargs):
            if self.name in ("balances", "balance_rates"):
                calls.append(self.name)
                if len(calls) == 2:
                    raise RuntimeError("boom")
            return real(self, *args, **kwargs)

        return write

    for name in _WRITES:
        monkeypatch.setattr(Collection, name, failing(getattr(Collection, name)))
    with pytest.raises(RuntimeError, match="boom"):
        store.save_balances(
            kept, (bal("acc1", "9.00", read_at=NEWER), bal("acc2", "2.00", read_at=NEWER)), (usd_rate("46", day=20),))
    monkeypatch.undo()
    assert stored(kept) == before


@pytest.mark.parametrize("limit", ["0", "-1.00"])
def test_a_credit_limit_that_is_not_above_zero_is_refused(kept, limit):
    _refused(kept, "balances_credit_limit_check", (bal("acc2", "2.00", limit=limit),), ())


@pytest.mark.parametrize("limit", [None, "0.01"])
def test_a_null_or_positive_credit_limit_passes(kept, limit):
    assert store.save_balances(kept, (bal("acc2", "2.00", limit=limit),), ()) == ()
    assert stored(kept)[0]["acc2"][0] == Decimal("2.00")
