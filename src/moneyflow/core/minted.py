"""Adds the transactions and rulings that stored input records stand for, each under its own minted id."""

import dataclasses
from collections.abc import Callable, Iterable

from moneyflow.core.model import BuildRefused, Inputs, Ruling, Transaction


def add_minted(
    inputs: Inputs, records: Iterable, label: str, prefix: str, mint: Callable[..., tuple[Transaction, Ruling]]
) -> Inputs:
    """The inputs with `mint(record)` added per record, refused when `prefix:id` is already taken."""
    taken = {t.id for t in inputs.transactions} | {r.id for r in inputs.rulings}
    transactions: list[Transaction] = []
    rulings: list[Ruling] = []
    for record in records:
        minted_id = f"{prefix}:{record.id}"
        if minted_id in taken:
            raise BuildRefused(f"{label} {record.id}: {minted_id} is already a transaction or a ruling", None)
        taken.add(minted_id)
        transaction, ruling = mint(record)
        transactions.append(transaction)
        rulings.append(ruling)
    return dataclasses.replace(
        inputs, transactions=(*inputs.transactions, *transactions), rulings=(*inputs.rulings, *rulings)
    )
