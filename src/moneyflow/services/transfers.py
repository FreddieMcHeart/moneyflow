"""Record and undo a transfer between cash and a debt account: check in memory, write, rebuild (MF-36/T2).

The check is the build itself over the inputs with the transfer added (or removed), so a refusal aborts before any
write. Like `category_edit`, the build is called through the module so a test can patch it.
"""

import dataclasses
import datetime as dt
import uuid
from decimal import Decimal

from moneyflow.core import build as core_build
from moneyflow.core.kinds import debt
from moneyflow.core.model import BuildRefused, Inputs, Transfer
from moneyflow.core.transfers import expand
from moneyflow.services import queries, rebuild
from moneyflow.storage import store


class NoSuchTransfer(Exception):
    pass


class BadRequest(ValueError):
    """A request the service refuses before any build: the message is the 400 detail."""


def _cents(amount: Decimal) -> bool:
    return amount.is_finite() and amount > 0 and amount == amount.quantize(Decimal("0.01"))


def _check_request(inputs: Inputs, date: dt.date, from_account: str, to_account: str, amount: Decimal, today: dt.date):
    if not _cents(amount):
        raise BadRequest("amount must be a positive number with at most 2 decimals")
    known = {a.id: a for a in inputs.accounts}
    for account_id in (from_account, to_account):
        if account_id not in known:
            raise BadRequest(f"unknown account {account_id}")
    if date > today:
        raise BadRequest("date is after today")
    return known


def _build(inputs: Inputs) -> None:
    """The check: the build over the inputs. A refusal on a minted row is worded without its internal id."""
    try:
        core_build.build(inputs)
    except BuildRefused as exc:
        if exc.transaction_id is not None and exc.transaction_id.startswith("transfer:"):
            raise BuildRefused(exc.reason, None) from exc
        raise


def record(
    conn: store.Connection, *, date: dt.date, from_account: str, to_account: str, amount: Decimal, note: str | None,
    today: dt.date, now: dt.datetime,
) -> Transfer:
    inputs = store.load_inputs(conn, today=today)
    known = _check_request(inputs, date, from_account, to_account, amount, today)
    sides = (known[from_account], known[to_account])
    # the cash account's currency; any other pair is refused by the build below
    currency = next((a for a in sides if a.kind == "cash"), sides[0]).currency
    now = now.replace(microsecond=now.microsecond // 1000 * 1000)  # the store keeps milliseconds
    transfer = Transfer(
        id=uuid.uuid4().hex, date=date, time=dt.datetime.combine(date, now.time()), from_account=from_account,
        to_account=to_account, amount=amount, currency=currency, note=note, created_at=now,
    )
    _build(dataclasses.replace(inputs, transfers=(*inputs.transfers, transfer)))
    store.insert_transfer(conn, transfer)
    rebuild.rebuild(conn, today=today)
    return transfer


def undo(conn: store.Connection, transfer_id: str, *, today: dt.date) -> None:
    inputs = store.load_inputs(conn, today=today)
    if transfer_id not in {t.id for t in inputs.transfers}:
        raise NoSuchTransfer(transfer_id)
    _build(dataclasses.replace(inputs, transfers=tuple(t for t in inputs.transfers if t.id != transfer_id)))
    store.delete_transfer(conn, transfer_id)
    rebuild.rebuild(conn, today=today)


def accounts(conn: store.Connection, *, today: dt.date) -> dict:
    """The cash account with cash in hand today and the debt accounts with their balances, by name; for the page."""
    inputs = store.load_inputs(conn, today=today)
    cash = next((a for a in inputs.accounts if a.kind == "cash"), None)
    balances = debt.balances(expand(inputs))
    return {
        "cash": None if cash is None else {
            "id": cash.id, "name": cash.name, "currency": cash.currency,
            "balance": queries.month_summary(conn, None, today=today).cash_in_hand,
        },
        "debts": [
            {"id": a.id, "name": a.name, "currency": a.currency, "balance": balances[a.id]}
            for a in sorted((a for a in inputs.accounts if a.kind == "debt"), key=lambda a: a.name)
        ],
    }


def listing(conn: store.Connection, *, today: dt.date) -> list[dict]:
    """Every stored transfer with account names, the most recently recorded first."""
    inputs = store.load_inputs(conn, today=today)
    names = {a.id: a.name for a in inputs.accounts}
    return [
        {
            "id": t.id, "date": t.date, "from_account": t.from_account, "to_account": t.to_account,
            "from_name": names[t.from_account], "to_name": names[t.to_account], "amount": t.amount,
            "currency": t.currency, "note": t.note, "created_at": t.created_at,
        }
        for t in sorted(inputs.transfers, key=lambda t: (t.created_at, t.id), reverse=True)
    ]
