from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.model import Account, Inputs, NO_SETTINGS, Settings


def test_account_requires_cash_from():
    with pytest.raises(TypeError):
        Account(id="a", name="a", currency="UAH", owner="o", role="main", include=True)  # type: ignore[call-arg]


def test_account_requires_fx_floor_step_and_cash_opening():
    base = dict(id="a", name="a", currency="UAH", owner="o", role="main", include=True, cash_from=None)
    with pytest.raises(TypeError):
        Account(**base, cash_opening=None)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        Account(**base, fx_income_floor_step=Decimal("5"))  # type: ignore[call-arg]


def test_inputs_requires_cash_edits():
    with pytest.raises(TypeError, match="cash_edits"):
        Inputs(owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=frozenset(), fx_rates=(),
               today=date(2026, 1, 1), transfers=(), settings=NO_SETTINGS)  # type: ignore[call-arg]


def test_inputs_requires_fx_rates_and_today():
    base = dict(owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=frozenset(), settings=NO_SETTINGS)
    with pytest.raises(TypeError):
        Inputs(**base, today=date(2026, 1, 1))  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        Inputs(**base, fx_rates=())  # type: ignore[call-arg]


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_uah_counts_uah_and_usd():
    assert NO_SETTINGS.currencies == ("UAH", "USD")


@pytest.mark.parametrize("base", ["EUR", "USD"])
def test_another_base_currency_counts_only_itself(base):
    assert Settings(base, "salary", None, Decimal(5)).currencies == (base,)
