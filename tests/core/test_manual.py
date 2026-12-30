from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.build import build
from moneyflow.core.model import BuildRefused
from tests.core._builders import exclude_ruling, inputs, ruling, tx
from tests.settings_helpers import by_calendar


def test_manual_expense_with_category_ruling_is_kept():
    manual = tx("manual-1", amount="40.00", source="manual")
    ledger = build(inputs(transactions=(manual,), rulings=(ruling("manual:manual-1", "manual-1", "food"),)))
    (entry,) = ledger
    assert (entry.status, entry.category, entry.amount, entry.direction) == ("kept", "food", Decimal("-40.00"), "expense")


def test_manual_income_is_kept_as_income():
    manual = tx("manual-2", amount="75.00", direction="income", source="manual")
    ledger = build(inputs(transactions=(manual,), rulings=(ruling("manual:manual-2", "manual-2", "misc"),)))
    (entry,) = ledger
    assert (entry.status, entry.amount, entry.direction) == ("kept", Decimal("75.00"), "income")


def test_manual_transaction_excluded_refuses():
    manual = tx("manual-3", source="manual")
    with pytest.raises(BuildRefused) as e:
        build(inputs(transactions=(manual,), rulings=(exclude_ruling("exclude:x:manual-3", "manual-3", "x"),)))
    assert e.value.reason == "manual transaction manual-3 did not end kept"
    assert e.value.transaction_id is None


def test_manual_transaction_left_unresolved_refuses():
    with pytest.raises(BuildRefused) as e:
        build(inputs(transactions=(tx("manual-4", source="manual"),)))
    assert "manual transaction manual-4 did not end kept" in e.value.reason


def test_bank_transaction_excluded_does_not_refuse():
    bank = tx("b1")
    ledger = build(inputs(transactions=(bank,), rulings=(exclude_ruling("exclude:x:b1", "b1", "x"),)))
    assert [e.status for e in ledger] == ["excluded"]


def test_a_manual_salary_with_no_month_waits():
    from tests.core._builders import account, attribute_ruling

    accounts = (account("acc1"), account("inc", role="income"))
    first = tx("a", account_id="inc", direction="income", amount="500.00", day=10, hour=9)
    manual = tx("manual-6", account_id="inc", direction="income", amount="75.00", day=20, source="manual")
    rulings = (attribute_ruling("a", "2026-01"), ruling("manual:manual-6", "manual-6", "misc"))
    ledger = build(inputs(transactions=(first, manual), rulings=rulings, accounts=accounts))
    (entry,) = (e for e in ledger if e.transaction_id == "manual-6")
    assert (entry.status, entry.budget_month) == ("waiting", None)


def test_manual_transaction_outside_cycle_refuses():
    from tests.core._builders import account, attribute_ruling

    accounts = (account("acc1"), account("inc", role="income"))
    salary = tx("a", account_id="inc", direction="income", amount="500.00", day=10, hour=9)
    manual = tx("manual-5", source="manual", day=2)
    rulings = (attribute_ruling("a", "2026-01"), ruling("manual:manual-5", "manual-5", "food"))
    with pytest.raises(BuildRefused, match=r"manual-5 is outside every budget cycle \(2026-01-02, first cycle starts 2026-01-10\)"):
        build(inputs(transactions=(salary, manual), rulings=rulings, accounts=accounts))


def test_manual_transaction_after_the_last_calendar_month_refuses():
    manual = tx("manual-7", source="manual", day=2, month=4)
    given = inputs(
        transactions=(manual,), rulings=(ruling("manual:manual-7", "manual-7", "food"),), settings=by_calendar("2026-01"))
    with pytest.raises(BuildRefused, match=r"manual-7 is outside every budget cycle \(2026-04-02, first cycle starts 2026-01-01, last cycle ends 2026-03-31\)"):
        build(replace(given, today=date(2026, 3, 10)))
