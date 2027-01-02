"""Record and undo a transfer between cash and a debt or investment account, each as one change.

The check is the build itself over the inputs with the transfer added (or removed), so a refusal aborts before any
write; an investment account's two refusals read the ledger that build returns.
"""

import dataclasses
import datetime as dt
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal

from pymongo.client_session import ClientSession

from moneyflow.core import balances as core_balances
from moneyflow.core.cycles import Cycle
from moneyflow.core.kinds import investment
from moneyflow.core.model import Account, BuildRefused, CodedRefusal, Inputs, Ledger, Transfer
from moneyflow.core.reports import cash_at, only_cash, open_cycle
from moneyflow.core.totals import AccountTotal
from moneyflow.services.change import Proposed, change, no_check
from moneyflow.services.months import cycles as month_cycles
from moneyflow.storage import store


class NoSuchTransfer(Exception):
    pass


class BadRequest(CodedRefusal, ValueError):
    """A request the service refuses before any build: the message is the 400 detail."""


def _cents(amount: Decimal) -> bool:
    return amount.is_finite() and amount > 0 and amount == amount.quantize(Decimal("0.01"))


def _check_request(inputs: Inputs, date: dt.date, from_account: str, to_account: str, amount: Decimal, today: dt.date):
    if not _cents(amount):
        raise BadRequest("amount must be a positive number with at most 2 decimals", "bad_request")
    known = {a.id: a for a in inputs.accounts}
    for account_id in (from_account, to_account):
        if account_id not in known:
            raise BadRequest(f"unknown account {account_id}", "unknown_account", account=account_id)
    if date > today:
        raise BadRequest("date is after today", "date_after_today")
    return known


@contextmanager
def plain_refusals() -> Iterator[None]:
    """A refusal on a minted row is worded without its internal id."""
    try:
        yield
    except BuildRefused as exc:
        if exc.transaction_id is not None and exc.transaction_id.startswith(("transfer:", "cash-edit:")):
            raise BuildRefused(exc.reason, None, refusal=exc.refusal or exc.code, params=exc.params) from exc
        raise


def _investment_side(t: Transfer, accounts: dict[str, Account]) -> tuple[Account, Decimal] | None:
    """The investment account of a transfer with the signed amount of its cash row: money taken out is positive."""
    for account_id, signed in ((t.from_account, t.amount), (t.to_account, -t.amount)):
        if accounts[account_id].kind == "investment":
            return accounts[account_id], signed
    return None


def _money(amount: Decimal) -> str:
    return f"{amount:,.2f}".replace(",", " ")


def _check_investment(t: Transfer, accounts: dict[str, Account], ledger: Ledger) -> None:
    """Refuse a movement a bank row already has, then taking out more than the account holds.

    `ledger` is the build with `t` in it, so what the account held before is its net plus the amount taken out.
    """
    side = _investment_side(t, accounts)
    if side is None:
        return
    account, signed = side
    row = investment.same_movement(account, ledger, t.date, signed)
    if row is not None:
        raise BuildRefused(
            f"{account.name} already has this movement: {_money(t.amount)} on {t.date.isoformat()}, "
            f"{accounts[row.account_id].name}. Nothing was recorded", None, refusal="movement_exists",
            params={
                "account": account.name, "other": accounts[row.account_id].name, "amount": f"{t.amount:.2f}",
                "currency": t.currency, "date": t.date.isoformat(),
            },
        )
    after = investment.position(account, ledger)
    if signed > 0 and after.over_withdrawn:
        held = max(t.amount - after.over_withdrawn, Decimal(0))
        raise BuildRefused(
            f"{account.name} holds {_money(held)}, can't take out {_money(t.amount)}. Nothing was recorded", None,
            refusal="not_enough_held",
            params={"account": account.name, "held": f"{held:.2f}", "amount": f"{t.amount:.2f}", "currency": t.currency},
        )


def _bank_row_date(t: Transfer, accounts: dict[str, Account], ledger: Ledger) -> dt.date | None:
    """The date of a bank row with the same movement: the day itself, then the day before, then the day after."""
    side = _investment_side(t, accounts)
    if side is None:
        return None
    for days in (0, -1, 1):
        row = investment.same_movement(side[0], ledger, t.date + dt.timedelta(days=days), side[1])
        if row is not None:
            return row.date
    return None


def record(
    conn: store.Connection, *, date: dt.date, from_account: str, to_account: str, amount: Decimal, note: str | None,
    today: dt.date, now: dt.datetime,
) -> Transfer:
    transfer_id = uuid.uuid4().hex
    now = now.replace(microsecond=now.microsecond // 1000 * 1000)  # the store keeps milliseconds

    def propose(inputs: Inputs) -> Proposed[Transfer]:
        known = _check_request(inputs, date, from_account, to_account, amount, today)
        sides = (known[from_account], known[to_account])
        # the cash account's currency; any other pair is refused by the build
        currency = next((a for a in sides if a.kind == "cash"), sides[0]).currency
        transfer = Transfer(
            id=transfer_id, date=date, time=dt.datetime.combine(date, now.time()), from_account=from_account,
            to_account=to_account, amount=amount, currency=currency, note=note, created_at=now,
        )

        def write(session: ClientSession) -> Transfer:
            store.insert_transfer(conn, transfer, session=session)
            return transfer

        return Proposed(
            dataclasses.replace(inputs, transfers=(*inputs.transfers, transfer)), write,
            lambda ledger: _check_investment(transfer, known, ledger),
        )

    with plain_refusals():
        return change(conn, propose, today=today)


def undo(conn: store.Connection, transfer_id: str, *, today: dt.date) -> None:
    def propose(inputs: Inputs) -> Proposed[None]:
        others = tuple(t for t in inputs.transfers if t.id != transfer_id)
        if len(others) == len(inputs.transfers):
            raise NoSuchTransfer(transfer_id)
        return Proposed(
            dataclasses.replace(inputs, transfers=others),
            lambda session: store.delete_transfer(conn, transfer_id, session=session),
            no_check,
        )

    with plain_refusals():
        change(conn, propose, today=today)


def _parts(position: investment.Position | None) -> dict | None:
    """What an investment row's balance is made of; None for every other kind."""
    if position is None:
        return None
    return {key: getattr(position, key) for key in ("opening", "contributed", "withdrawn", "over_withdrawn")}


def _total(totals: dict[str, AccountTotal], account_id: str) -> AccountTotal:
    """Every save writes one for each cash, debt and investment account, so a missing one means old results."""
    if account_id not in totals:
        raise BuildRefused(store.OLD_RESULTS, None, refusal="old_results")
    return totals[account_id]


def _cash(account: Account, cycle: Cycle | None, totals: dict[str, AccountTotal], today: dt.date) -> Decimal | None:
    return cash_at(account, cycle, today, _total(totals, account.id).days)


def cash_in_hand(conn: store.Connection, *, today: dt.date) -> Decimal | None:
    """The cash balance of the accounts page; None with no cash account or before its start."""
    cycle = open_cycle(month_cycles(conn, today), today)
    account = only_cash(store.stored_accounts(conn))
    if account is None:
        return None
    return _cash(account, cycle, store.load_account_totals(conn), today)


def _balances(
    listed: tuple[Account, ...], cycles: tuple[Cycle, ...], totals: dict[str, AccountTotal], today: dt.date
) -> tuple[dict[str, Decimal | None], dict[str, investment.Position]]:
    """The balance of every account that is not a bank one, and what each investment's is made of."""
    computed: dict[str, Decimal | None] = {
        a.id: (a.opening_balance or Decimal(0)) + _total(totals, a.id).moved for a in listed if a.kind == "debt"
    }
    positions = {
        a.id: investment.position_of(a.opening_balance, _total(totals, a.id).contributed, _total(totals, a.id).withdrawn)
        for a in listed if a.kind == "investment"
    }
    computed |= {account_id: p.balance for account_id, p in positions.items()}
    cash = only_cash(listed)
    if cash is not None:  # with no cycle yet the cash is counted up to today
        computed[cash.id] = _cash(cash, open_cycle(cycles, today) if cycles else None, totals, today)
    return computed, positions


def accounts(conn: store.Connection, *, today: dt.date) -> dict:
    """Every account with its balance and the total in the base currency; for the page."""
    cycles = month_cycles(conn, today)  # first: it refuses old results
    listed = store.stored_accounts(conn)
    computed, positions = _balances(listed, cycles, store.load_account_totals(conn), today)
    bank, rates = store.load_balances(conn)
    total, rows = core_balances.overview(
        listed, owner_names=store.load_owner_names(conn), bank=bank, computed=computed, rates=rates,
        base_currency=store.load_settings(conn).base_currency,
    )
    return {
        "total": dataclasses.asdict(total) | {"by_kind": [{"kind": k, "amount": v} for k, v in total.by_kind]},
        "accounts": [dataclasses.asdict(row) | {"investment": _parts(positions.get(row.id))} for row in rows],
    }


def listing(conn: store.Connection, *, today: dt.date) -> list[dict]:
    """Every stored transfer with account names, the most recently recorded first."""
    store.refuse_old_results(conn)
    known = {a.id: a for a in store.stored_accounts(conn)}
    ledger = store.load_category_entries(conn, investment.CATEGORY)
    return [
        {
            "id": t.id, "date": t.date, "from_account": t.from_account, "to_account": t.to_account,
            "from_name": known[t.from_account].name, "to_name": known[t.to_account].name, "amount": t.amount,
            "currency": t.currency, "note": t.note, "created_at": t.created_at,
            "same_as_bank_row": _bank_row_date(t, known, ledger),
        }
        for t in sorted(store.load_transfers(conn), key=lambda t: (t.created_at, t.id), reverse=True)
    ]
