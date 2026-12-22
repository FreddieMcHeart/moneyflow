"""An investment account's position, read from the ledger rows booked to `Investments / <account name>`."""

from dataclasses import dataclass
from decimal import Decimal

from moneyflow.core.model import Account, BuildRefused, Ledger

CATEGORY = "Investments"


@dataclass(frozen=True)
class Position:
    opening: Decimal
    contributed: Decimal
    withdrawn: Decimal
    balance: Decimal
    over_withdrawn: Decimal


def position(account: Account, ledger: Ledger) -> Position:
    """Money put in minus money taken out, not market value; the sign of `amount_uah` decides which is which."""
    contributed = withdrawn = Decimal(0)
    for entry in ledger:
        if (entry.category, entry.subcategory) != (CATEGORY, account.name) or entry.status not in ("kept", "outside_cycle"):
            continue
        if entry.amount_uah is None:
            raise BuildRefused("investment row without a UAH amount", entry.transaction_id)
        contributed -= min(entry.amount_uah, Decimal(0))
        withdrawn += max(entry.amount_uah, Decimal(0))
    net = account.opening_balance + contributed - withdrawn
    return Position(account.opening_balance, contributed, withdrawn, max(net, Decimal(0)), max(-net, Decimal(0)))
