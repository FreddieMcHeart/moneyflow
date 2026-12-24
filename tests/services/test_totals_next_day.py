"""The day changes with no edit and no rebuild: what is stored stays right, and what depends on today is read with it.

A salary paid on 30 December and counted on 1 January opens the January cycle. Synthetic data only.
"""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.services import queries, screens, transfers
from moneyflow.services.check import Difference, check
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import account, attribute_ruling, counted_on_ruling, owner, ruling, tx

_OLD_YEAR = date(2026, 12, 31)
_NEW_YEAR = date(2027, 1, 1)


def _tx(id: str, day: date, amount: str, account_id: str = "acc1", direction: str = "expense"):
    # salaries come in the morning: an expense at the same instant would pair with one as an internal transfer
    time = datetime(day.year, day.month, day.day, 9 if direction == "income" else 12, 0)
    return replace(tx(id, account_id=account_id, amount=amount, direction=direction), date=day, time=time)


@pytest.fixture
def seeded(store_conn):
    spendings = {
        "dec_cash": "food", "dec_bank": "food", "jan_cash": "food", "moved": "gifts",
    }
    store.replace_imported(
        store_conn,
        owners=(owner(),),
        accounts=(
            account(), account("inc", role="income"),
            replace(account("cash", kind="cash", cash_from=date(2026, 12, 1)), cash_opening=Decimal("1000.00")),
        ),
        transactions=(
            _tx("dec_pay", date(2026, 12, 1), "500.00", account_id="inc", direction="income"),
            _tx("jan_pay", date(2026, 12, 30), "600.00", account_id="inc", direction="income"),
            _tx("dec_cash", date(2026, 12, 10), "50.00", account_id="cash"),
            _tx("dec_bank", date(2026, 12, 15), "20.00"),
            _tx("jan_cash", date(2027, 1, 1), "70.00", account_id="cash"),
            _tx("moved", date(2026, 12, 30), "30.00"),
        ),
        rules=(),
        rulings=(
            attribute_ruling("dec_pay", "2026-12"),
            attribute_ruling("jan_pay", "2027-01"),
            counted_on_ruling("jan_pay", "2027-01-01"),
            counted_on_ruling("moved", "2027-01-02"),
            *(ruling(f"category:{i}", i, category) for i, category in spendings.items()),
        ),
        categories=("food", "gifts", "Income"), fx_rates=(), category_colours={})
    return store_conn


def _read(conn, today: date):
    return (
        screens.meta(conn, today=today),
        screens.cycle(conn, today=today, month=None, view="ALL"),
        screens.months(conn, today=today, view="ALL"),
        # no screen shows cash in hand; this is the read the cash and transfer services take it from
        queries.month_summary(conn, None, today=today).cash_in_hand,
    )


def _day_dependent(read) -> tuple:
    meta, cycle, _, cash = read
    return meta.open_month, cycle.headline.month, cycle.headline.days_left, cash


def _results(conn) -> dict[str, dict]:
    return {c: {d["_id"]: d for d in conn.db[c].find()} for c in store.RESULTS}


def test_the_next_day_reads_right_with_no_rebuild(seeded):
    rebuild(seeded, today=_OLD_YEAR)
    old, new = _read(seeded, _OLD_YEAR), _read(seeded, _NEW_YEAR)
    assert _day_dependent(old) == ("2026-12", "2026-12", 0, Decimal("950.00"))
    assert _day_dependent(new) == ("2027-01", "2027-01", 30, Decimal("880.00"))
    rebuild(seeded, today=_NEW_YEAR)
    assert _read(seeded, _NEW_YEAR) == new


def test_the_next_day_the_stored_results_are_still_current(seeded):
    rebuild(seeded, today=_OLD_YEAR)
    version, results = store.load_version(seeded), _results(seeded)
    assert check(seeded, today=_NEW_YEAR) == {name: Difference((), (), {}) for name in store.RESULTS}
    rebuild(seeded, today=_NEW_YEAR)
    assert store.load_version(seeded) == version
    assert _results(seeded) == results


def test_a_row_counted_on_a_later_day_is_stored_in_that_month(seeded):
    rebuild(seeded, today=_OLD_YEAR)
    cells = {d["_id"]: {c["category"]: c for c in d["cells"]} for d in seeded.db.month_totals.find()}
    assert "gifts" not in cells["2026-12"]
    assert cells["2027-01"]["gifts"]["spent_count"] == 1
    assert cells["2027-01"]["gifts"]["last_kept"] == datetime(2026, 12, 30)


def _cash_row(conn, today: date):
    return next(r["balance"] for r in transfers.accounts(conn, today=today)["accounts"] if r["id"] == "cash")


def test_the_cash_balance_is_right_in_a_cycle_that_started_with_no_rebuild(seeded):
    rebuild(seeded, today=_OLD_YEAR)
    assert (_cash_row(seeded, _OLD_YEAR), _cash_row(seeded, _NEW_YEAR)) == (Decimal("950.00"), Decimal("880.00"))
