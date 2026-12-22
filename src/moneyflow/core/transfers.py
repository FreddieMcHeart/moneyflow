"""Transfers between the cash account and a debt or investment account, minted into transactions and rulings.

A stored transfer is one input row; the build sees it as a manual transaction on the cash account plus a ruling (debt;
for an investment account category or reimbursement), so the checks, the cycles and cash in hand all work on it as they
do on a bank row.
"""

import dataclasses

from moneyflow.core.kinds import investment
from moneyflow.core.model import Account, BuildRefused, Inputs, Ruling, Transaction, Transfer


def _sides(t: Transfer, accounts: dict[str, Account]) -> tuple[Account, Account]:
    """(cash account, debt or investment account) of a transfer, or a refusal for any other pair."""
    for account_id in (t.from_account, t.to_account):
        if account_id not in accounts:
            raise BuildRefused(f"transfer {t.id}: unknown account {account_id}", None)
    source, target = accounts[t.from_account], accounts[t.to_account]
    if {source.kind, target.kind} not in ({"cash", "debt"}, {"cash", "investment"}):
        kinds = f"{source.kind} -> {target.kind}"
        raise BuildRefused(
            f"transfer {t.id}: only cash <-> debt and cash <-> investment are supported ({kinds})", None
        )
    return (source, target) if source.kind == "cash" else (target, source)


def _mint(t: Transfer, accounts: dict[str, Account]) -> tuple[Transaction, Ruling]:
    cash, other = _sides(t, accounts)
    for currency in (t.currency, cash.currency, other.currency):
        if currency != "UAH":
            raise BuildRefused(f"transfer {t.id}: {other.kind}s are UAH only ({currency})", None)
    if cash.cash_from is not None and t.date < cash.cash_from:
        raise BuildRefused(f"transfer {t.id} is before the cash account starts ({cash.cash_from.isoformat()})", None)
    incoming = t.from_account == other.id
    minted_id = f"transfer:{t.id}"
    transaction = Transaction(
        id=minted_id, account_id=cash.id, date=t.date, time=t.time, amount=t.amount, currency=t.currency,
        direction="income" if incoming else "expense", mcc=None, description=other.name,
        comment=t.note,  # type: ignore[arg-type]  # a missing note stays None, as the spec has it
        source="manual",
    )
    return transaction, _ruling(t, minted_id, other, incoming)


def _ruling(t: Transfer, minted_id: str, other: Account, incoming: bool) -> Ruling:
    if other.kind == "debt":
        kind, payload = "debt", {"person": other.id, "kind": "repaid" if incoming else "lent"}
    else:
        kind = "reimbursement" if incoming else "category"
        payload = {"category": investment.CATEGORY, "subcategory": other.name}
    return Ruling(
        id=minted_id, transaction_id=minted_id, kind=kind,  # type: ignore[arg-type]
        payload={**payload, "note": t.note}, created_by="operator",
    )


def expand(inputs: Inputs) -> Inputs:
    """The inputs with one manual transaction and one ruling added per stored transfer."""
    accounts = {a.id: a for a in inputs.accounts}
    taken = {t.id for t in inputs.transactions} | {r.id for r in inputs.rulings}
    transactions: list[Transaction] = []
    rulings: list[Ruling] = []
    for t in inputs.transfers:
        minted_id = f"transfer:{t.id}"
        if minted_id in taken:
            raise BuildRefused(f"transfer {t.id}: {minted_id} is already a transaction or a ruling", None)
        taken.add(minted_id)
        transaction, ruling = _mint(t, accounts)
        transactions.append(transaction)
        rulings.append(ruling)
    return dataclasses.replace(
        inputs, transactions=(*inputs.transactions, *transactions), rulings=(*inputs.rulings, *rulings)
    )
