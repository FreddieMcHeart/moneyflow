"""The debt ruling kind (A19): money lent to or repaid by a person, booked under `Debts`.

Ported from the old `apply_debts` and `check_debts`, the checks one build can see: base currency only, kind
matches the bank direction, known person, running balance never below zero. Not ported: "no Debts
row without an entry" (a Debts category can now only come from a debt ruling or a categorize rule,
and a categorize rule on a kept entry is not a debt check).
The "outside every budget cycle" check needs cycles and lives in the cycles stage.
"""

from collections.abc import Iterable, Iterator
from decimal import Decimal

from moneyflow.core.kinds._fields import _text
from moneyflow.core.model import Account, BuildRefused, Inputs, Ruling, Transaction

CATEGORY = "Debts"
WANTED_DIRECTION = {"lent": "expense", "repaid": "income"}

Booked = tuple[Account, str, Transaction]


def debt_accounts(inputs: Inputs) -> dict[str, Account]:
    return {a.id: a for a in inputs.accounts if a.kind == "debt"}


def parse(ruling: Ruling, accounts: dict[str, Account]) -> tuple[Account, str]:
    """(debt account, kind) of a debt ruling, or a refusal for an unknown person or kind."""
    where = f"debt ruling {ruling.id}"
    person_id = _text(ruling.payload, "person", where, ruling.transaction_id)
    kind = _text(ruling.payload, "kind", where, ruling.transaction_id)
    if person_id not in accounts:
        raise BuildRefused(f"{where}: unknown person {person_id}", ruling.transaction_id)
    if kind not in WANTED_DIRECTION:
        raise BuildRefused(f"{where}: kind {kind} is not lent or repaid", ruling.transaction_id)
    return accounts[person_id], kind


def check_row(tx: Transaction, kind: str, base_currency: str) -> None:
    if tx.currency != base_currency:
        raise BuildRefused(f"debt on a {tx.currency} transaction, debts are {base_currency} only", tx.id)
    if tx.direction != WANTED_DIRECTION[kind]:
        raise BuildRefused(f"debt kind {kind} needs a {WANTED_DIRECTION[kind]} transaction, this one is {tx.direction}", tx.id)


def _walk(booked: list[Booked], opening: dict[str, Decimal]) -> Iterator[tuple[Account, str, Transaction, Decimal, Decimal]]:
    """Per debt account in (time, id) order from its opening balance: (account, kind, tx, before, after)."""
    balance = dict(opening)
    for account, kind, tx in sorted(booked, key=lambda b: (b[2].time, b[2].id)):
        before = balance[account.id]
        balance[account.id] = after = before + tx.amount if kind == "lent" else before - tx.amount
        yield account, kind, tx, before, after


def _opening(accounts: Iterable[Account]) -> dict[str, Decimal]:
    return {a.id: a.opening_balance or Decimal(0) for a in accounts}


def check_balances(booked: list[Booked]) -> None:
    """Per person in time order from `opening_balance`: lent adds, repaid subtracts, never below 0."""
    for account, _kind, tx, before, after in _walk(booked, _opening(b[0] for b in booked)):
        if after < 0:
            raise BuildRefused(
                f"repaid {tx.amount:.2f} is more than {account.name} owes ({before:.2f} before this row)", tx.id,
                code="debt_over",
            )


def balances(inputs: Inputs) -> dict[str, Decimal]:
    """Opening + lent - repaid per debt account over the debt rulings as they are; never refuses on the running balance."""
    accounts = debt_accounts(inputs)
    txs = {t.id: t for t in inputs.transactions}
    booked: list[Booked] = []
    for ruling in inputs.rulings:
        if ruling.kind == "debt":
            account, kind = parse(ruling, accounts)
            booked.append((account, kind, txs[ruling.transaction_id]))
    result = _opening(accounts.values())
    for account, _kind, _tx, _before, after in _walk(booked, result):
        result[account.id] = after
    return result
