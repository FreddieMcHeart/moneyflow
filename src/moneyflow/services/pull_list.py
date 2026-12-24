"""The accounts for the scripts that download from the bank, in the shape of their accounts.yaml."""

from datetime import date

from moneyflow.core.model import Account
from moneyflow.storage import store


def _account(account: Account, last: date | None) -> dict:
    return {
        "id": account.id, "name": account.name, "currency": account.currency, "owner": account.owner,
        "role": account.role, "include": account.include, "token_env": account.token_env,
        "type": "manual" if account.token_env is None else "bank", "pull": account.pull,
        "last_date": None if last is None else last.isoformat(),
    }


def pull_list(conn: store.Connection) -> dict:
    """`owners`, `budget_owner` and `accounts`; every value is plain JSON."""
    inputs = store.load_inputs(conn, today=date.min)  # no clock: nothing here depends on the day
    last: dict[str, date] = {}
    for t in inputs.transactions:
        if t.source != "bank":
            continue  # the next pull starts at this date: a later row added by hand would hide the bank's
        last[t.account_id] = max(t.date, last.get(t.account_id, t.date))
    return {
        "owners": {
            o.id: {"display": o.display, "counterparty_strings": list(o.counterparty_strings)} for o in inputs.owners
        },
        "budget_owner": next((o.id for o in inputs.owners if o.budget), None),
        "accounts": [
            _account(a, last.get(a.id))
            for a in sorted(inputs.accounts, key=lambda a: a.id) if a.kind in ("bank", "cash")
        ],
    }
