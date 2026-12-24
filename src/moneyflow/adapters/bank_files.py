"""The files a bank pull writes: one CSV per account and span, and balances.json."""

import csv
import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from moneyflow.core.model import Account, BalanceRate, BankBalance, Transaction

_DIRECTIONS = ("income", "expense")


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _transaction(row: dict, account: Account) -> Transaction:
    tid = row["id"]
    amount = Decimal(row["amount_uah"] if "amount_uah" in row else row["amount"])
    if amount < 0:
        raise ValueError(f"negative amount (transaction {tid})")
    if row["direction"] not in _DIRECTIONS:
        raise ValueError(f"direction {row['direction']!r} is not income or expense (transaction {tid})")
    declared = (row.get("currency") or "").strip()
    if declared and declared != account.currency:
        raise ValueError(f"currency {declared!r} differs from account {account.id} ({account.currency}) (transaction {tid})")
    return Transaction(
        id=tid, account_id=account.id, date=date.fromisoformat(row["date"]), time=_utc(row["time"]),
        amount=amount, currency=account.currency, direction=row["direction"],
        mcc=int(row["mcc"]) if row["mcc"] else None,
        description=row["description"], comment=row["comment"], source="bank",
    )


def _file_rows(path: Path, accounts: dict[str, Account]) -> list[Transaction]:
    account_id = path.name.rsplit("_", 2)[0]
    if account_id not in accounts:
        raise ValueError(f"raw file {path.name} belongs to unknown account {account_id!r}")
    with open(path, encoding="utf-8", newline="") as handle:
        return [_transaction(row, accounts[account_id]) for row in csv.DictReader(handle)]


def read_raw(directory: Path, accounts: tuple[Account, ...]) -> tuple[Transaction, ...]:
    """`directory/*.csv`, no recursion. Last copy of an id wins; ids whose copies differ are printed."""
    by_id = {a.id: a for a in accounts}
    kept: dict[str, Transaction] = {}
    differing: list[str] = []
    for path in sorted(Path(directory).glob("*.csv")):
        for t in _file_rows(path, by_id):
            if t.id in kept and kept[t.id] != t and t.id not in differing:
                differing.append(t.id)
            kept[t.id] = t
    print(f"differing duplicates: {len(differing)}")
    for tid in differing:
        print(f"  {tid}")
    return tuple(kept.values())


def read_balances(path: Path) -> tuple[tuple[BankBalance, ...], tuple[BalanceRate, ...]]:
    """The bank balances and rates of `data/balances.json`; a ValueError reason never carries an amount."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("not JSON") from None
    except OSError:
        raise ValueError("the file can't be read") from None
    if type(_field(data, "schema", "file")) is not int or data["schema"] != 1:
        raise ValueError("schema is not 1")
    accounts, rates = (_field(data, name, "file") for name in ("accounts", "rates"))
    if not isinstance(accounts, dict) or not isinstance(rates, dict):
        raise ValueError("accounts and rates must be objects")
    return (
        tuple(
            BankBalance(
                account_id, _number(entry, "own", account_id, 2), _string(entry, "currency", account_id),
                _read_at(entry, account_id), _credit_limit(entry, account_id),
            )
            for account_id, entry in accounts.items()
        ),
        tuple(
            BalanceRate(currency, _number(entry, "rate", currency, 4), _day_of(entry, currency))
            for currency, entry in rates.items()
        ),
    )


def _field(entry: object, name: str, where: str) -> object:
    if not isinstance(entry, dict):
        raise ValueError(f"{where}: not an object")
    if name not in entry:
        raise ValueError(f"{where}: no {name}")
    return entry[name]


def _string(entry: object, name: str, where: str) -> str:
    value = _field(entry, name, where)
    if not isinstance(value, str):
        raise ValueError(f"{where}: {name} is not a string")
    return value


def _number(entry: object, name: str, where: str, decimals: int) -> Decimal:
    """A plain number the store can hold as it is: up to 12 integer digits and `decimals` more."""
    text = _string(entry, name, where)
    if not re.fullmatch(rf"-?[0-9]{{1,12}}(\.[0-9]{{1,{decimals}}})?", text):
        raise ValueError(f"{where}: {name} is not a number with up to {decimals} decimals")
    return Decimal(text)


def _credit_limit(entry: dict, where: str) -> Decimal | None:
    value = entry.get("raw_credit_limit", 0)
    if type(value) is not int or not 0 <= value < 10**14:
        raise ValueError(f"{where}: raw_credit_limit is not a whole number of up to 14 digits")
    return Decimal(value).scaleb(-2) if value else None


def _read_at(entry: object, where: str) -> datetime:
    text = _string(entry, "read_at", where)
    try:
        value = datetime.fromisoformat(text)
        if value.tzinfo is not None:
            return value.astimezone(UTC)
    except (ValueError, OverflowError):
        pass
    raise ValueError(f"{where}: read_at is not a time with an offset")


def _day_of(entry: object, where: str) -> date:
    text = _string(entry, "date", where)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{where}: date is not a date") from None
