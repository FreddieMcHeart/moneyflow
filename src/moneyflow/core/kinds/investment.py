"""An investment account's position, read from the ledger rows booked to `Investments / <account name>`."""

import datetime as dt
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from moneyflow.core.model import Account, BuildRefused, Ledger, LedgerEntry

CATEGORY = "Investments"


@dataclass(frozen=True)
class Position:
    opening: Decimal
    contributed: Decimal
    withdrawn: Decimal
    balance: Decimal
    over_withdrawn: Decimal


def _counted(account: Account, ledger: Ledger) -> Iterator[LedgerEntry]:
    for entry in ledger:
        if (entry.category, entry.subcategory) == (CATEGORY, account.name) and entry.status in ("kept", "outside_cycle"):
            yield entry


def position_of(opening: Decimal, contributed: Decimal, withdrawn: Decimal) -> Position:
    """Stub."""
    zero = Decimal(0)
    return Position(zero, zero, zero, zero, zero)


def position(account: Account, ledger: Ledger) -> Position:
    """Money put in minus money taken out, not market value; the sign of `amount_uah` decides which is which."""
    contributed = withdrawn = Decimal(0)
    for entry in _counted(account, ledger):
        if entry.amount_uah is None:
            raise BuildRefused("investment row without a UAH amount", entry.transaction_id)
        contributed -= min(entry.amount_uah, Decimal(0))
        withdrawn += max(entry.amount_uah, Decimal(0))
    net = account.opening_balance + contributed - withdrawn
    return Position(account.opening_balance, contributed, withdrawn, max(net, Decimal(0)), max(-net, Decimal(0)))


def same_movement(account: Account, ledger: Ledger, date: dt.date, signed_amount: Decimal) -> LedgerEntry | None:
    """A counted row of this account with the same date and signed amount that no transfer minted, or None."""
    return next((
        e for e in _counted(account, ledger)
        if e.date == date and e.amount_uah == signed_amount and not e.transaction_id.startswith("transfer:")
    ), None)
