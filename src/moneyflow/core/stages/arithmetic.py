"""Arithmetic: the sign and the value in the base currency. Expense is negative; income and reimbursement stay positive.

An entry in the base currency is not converted. With base UAH a USD entry converts at the rate of its own day:
an income row at the `official` rate only, any other row at `sell`, else `official`. As in the old `convert_rows`, the bank-positive magnitude is floored
(to the account's `fx_income_floor_step` for an income row, otherwise to the settings' `usd_floor_step`) and the sign is applied after,
so an expense of 1009.00 at 41.45 is -41820, never -41825. Excluded entries are not converted; a waiting one is, so that its rate is there before it gets a month.
"""

from dataclasses import replace
from decimal import Decimal

from moneyflow.core.fx import official_rate_for, rate_for, to_uah
from moneyflow.core.model import BuildRefused, FxRate, Inputs, LedgerEntry

_CONVERTED = ("kept", "unresolved", "outside_cycle", "waiting")


def _step(e: LedgerEntry, income_steps: dict[str, Decimal], usd_step: Decimal) -> Decimal:
    return income_steps[e.account_id] if e.direction == "income" else usd_step


def _sign(e: LedgerEntry) -> int:
    return -1 if e.direction == "expense" else 1


def _convert(
    e: LedgerEntry, rate: tuple[Decimal, str] | None, income_steps: dict[str, Decimal], usd_step: Decimal
) -> LedgerEntry:
    """No rate: the entry is in the base currency."""
    signed = _sign(e) * e.amount
    if rate is None:
        return replace(e, amount=signed, amount_uah=signed, rate=None, rate_kind=None)
    value = _sign(e) * to_uah(e.amount, rate[0], _step(e, income_steps, usd_step))
    return replace(e, amount=signed, amount_uah=value, rate=rate[0], rate_kind=rate[1])


def _rate(e: LedgerEntry, fx_rates: tuple[FxRate, ...]) -> tuple[Decimal, str] | None:
    """An income row converts at the NBU `official` rate only; every other row at `sell`, else `official`."""
    return official_rate_for(e.date, fx_rates) if e.direction == "income" else rate_for(e.date, fx_rates)


def lacks_rate(e: LedgerEntry, inputs: Inputs) -> bool:
    """A USD entry to be converted that has no rate it can convert at."""
    if inputs.settings.base_currency != "UAH":
        return False
    return e.status in _CONVERTED and e.currency == "USD" and _rate(e, inputs.fx_rates) is None


def _rates(entries: list[LedgerEntry], inputs: Inputs) -> list[tuple[Decimal, str] | None]:
    """The rate per entry (None for a base currency or an uncounted entry); refuses every entry the rule cannot convert."""
    found: list[tuple[Decimal, str] | None] = []
    missing: list[str] = []
    missing_income: list[str] = []
    base = inputs.settings.base_currency
    for e in entries:
        if e.status not in _CONVERTED or e.currency == base:
            found.append(None)
            continue
        if (base, e.currency) != ("UAH", "USD"):  # the one conversion there is
            raise BuildRefused(f"currency {e.currency} has no conversion rule", e.transaction_id)
        if lacks_rate(e, inputs):
            (missing_income if e.direction == "income" else missing).append(e.transaction_id)
        found.append(_rate(e, inputs.fx_rates))
    if missing_income:
        raise BuildRefused(f"no official USD rate for {len(missing_income)} income row(s)", missing_income[0])
    if missing:
        raise BuildRefused(f"no sell or official USD rate for {len(missing)} row(s)", missing[0])
    return found


def arithmetic(entries: list[LedgerEntry], inputs: Inputs) -> list[LedgerEntry]:
    income_steps = {a.id: a.fx_income_floor_step for a in inputs.accounts}
    rates = _rates(entries, inputs)
    return [
        _convert(e, rate, income_steps, inputs.settings.usd_floor_step) if e.status in _CONVERTED else replace(e, amount=_sign(e) * e.amount)
        for e, rate in zip(entries, rates)
    ]
