"""The sums of a month added up row by row from a ledger: the old way the stored totals are compared with."""

from collections.abc import Iterable
from decimal import Decimal

from moneyflow.core.model import Ledger, LedgerEntry
from moneyflow.core.screens import View, value
from moneyflow.core.totals import counts_as_income, counts_as_spent


def _priced(entries: Iterable[LedgerEntry], view: View) -> list[tuple[LedgerEntry, Decimal]]:
    pairs = [(e, value(e, view)) for e in entries]
    return [(e, v) for e, v in pairs if v is not None]


def spent_rows(ledger: Ledger, month: str, view: View) -> list[tuple[LedgerEntry, Decimal]]:
    return _priced((e for e in ledger if e.budget_month == month and counts_as_spent(e)), view)


def income_rows(ledger: Ledger, month: str, view: View) -> list[tuple[LedgerEntry, Decimal]]:
    return _priced((e for e in ledger if e.budget_month == month and counts_as_income(e)), view)
