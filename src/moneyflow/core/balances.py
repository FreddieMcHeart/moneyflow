"""Account balances and their total in the base currency (MF-39). `balance_uah` is the value in that currency."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from moneyflow.core.model import Account, BalanceRate, BankBalance

_KINDS = ("bank", "cash", "investment", "debt")
_CENT = Decimal("0.01")
# Accounts of one load are read minutes apart; the bank job stops after 30 minutes.
_SAME_LOAD = timedelta(hours=1)


@dataclass(frozen=True)
class AccountRow:
    id: str
    name: str
    kind: str
    owner: str
    currency: str
    balance: Decimal | None
    balance_uah: Decimal | None
    read_at: datetime | None
    stale: bool
    available: Decimal | None


@dataclass(frozen=True)
class Total:
    amount: Decimal
    currency: str
    rates: tuple[BalanceRate, ...]
    by_kind: tuple[tuple[str, Decimal], ...]
    left_out: tuple[str, ...]


def _listed(accounts: Sequence[Account]) -> list[Account]:
    """Bank accounts that are included plus every other account, by kind and then name."""
    return sorted(
        (a for a in accounts if a.kind != "bank" or a.include), key=lambda a: (_KINDS.index(a.kind), a.name)
    )


def _base_value(
    balance: Decimal | None, currency: str, rates: Mapping[str, BalanceRate], base_currency: str
) -> Decimal | None:
    """The balance in the base currency, rounded half up to 0.01; None when the balance or the rate is not known.

    Rates are to UAH, so with another base no other currency has a value.
    """
    if balance is None:
        return None
    if currency != base_currency:
        if base_currency != "UAH" or currency not in rates:
            return None
        balance = balance * rates[currency].rate
    return balance.quantize(_CENT, rounding=ROUND_HALF_UP)


def _row(
    account: Account, owner: str, read: BankBalance | None, newest: datetime | None,
    computed: Mapping[str, Decimal], rates: Mapping[str, BalanceRate], base_currency: str,
) -> AccountRow:
    if account.kind != "bank":
        balance = computed.get(account.id)
    else:
        balance = None if read is None else read.amount
    limit = None if read is None else read.credit_limit
    return AccountRow(
        account.id, account.name, account.kind, owner, account.currency, balance,
        _base_value(balance, account.currency, rates, base_currency), None if read is None else read.read_at,
        read is not None and newest - read.read_at > _SAME_LOAD,
        None if limit is None else balance + limit,
    )


def _total(rows: Sequence[AccountRow], rates: Mapping[str, BalanceRate], base_currency: str) -> Total:
    """The sum of the rows that have a value in the base currency, the same sum per kind, and the ids of the other rows."""
    counted = [r for r in rows if r.balance_uah is not None]
    by_kind: dict[str, Decimal] = {}
    for r in counted:
        by_kind[r.kind] = by_kind.get(r.kind, Decimal("0")) + r.balance_uah
    used = dict.fromkeys(r.currency for r in counted if r.currency != base_currency)
    return Total(
        sum(by_kind.values(), Decimal("0")), base_currency, tuple(rates[c] for c in used), tuple(by_kind.items()),
        tuple(r.id for r in rows if r.balance_uah is None),
    )


def overview(
    accounts: Sequence[Account], *, owner_names: Mapping[str, str], bank: Mapping[str, BankBalance],
    computed: Mapping[str, Decimal], rates: Mapping[str, BalanceRate], base_currency: str,
) -> tuple[Total, tuple[AccountRow, ...]]:
    """Every listed account and the total in the base currency. A row is stale when an included bank account was read
    more than an hour later.

    A balance stored in another currency than the account's now is no balance.
    """
    listed = _listed(accounts)
    reads = {
        a.id: bank[a.id] for a in listed if a.kind == "bank" and a.id in bank and bank[a.id].currency == a.currency
    }
    newest = max((r.read_at for r in reads.values()), default=None)
    rows = tuple(
        _row(a, owner_names[a.owner], reads.get(a.id), newest, computed, rates, base_currency) for a in listed)
    return _total(rows, rates, base_currency), rows
