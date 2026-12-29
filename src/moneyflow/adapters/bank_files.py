"""The files a bank pull writes: one CSV per account and span, and balances.json."""

import csv
import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path

from moneyflow.core.model import Account, BalanceRate, BankBalance, Transaction

_DIRECTIONS = ("income", "expense")
_NEEDED = ("date", "amount", "direction", "description")
_OPTIONAL = ("id", "time", "mcc", "comment", "currency")


class BadFile(ValueError):
    pass


def account_of(name: str, ids: Collection[str]) -> str:
    """The account a CSV file is of: its name without `.csv` when that is an id, else the name before a date span."""
    stem = name.removesuffix(".csv")
    return stem if stem in ids else name.rsplit("_", 2)[0]


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _matching(pattern: str, value: str) -> str:
    if not re.fullmatch(pattern, value):
        raise ValueError
    return value


def _cell(row: dict, column: str, parse: Callable[[str], object], right: str):
    """The cell of `column` through `parse`; a refusal says what is right there, never what the cell holds."""
    try:
        return parse(row.get(column) or "")
    except (ValueError, OverflowError):
        raise BadFile(f"{column} {right}") from None


def _made_id(account_id: str, day: date, amount: Decimal, direction: str, description: str, n: int) -> str:
    """The id of a row that has none. A change here would save the stored rows a second time."""
    key = [account_id, day.isoformat(), f"{amount:.2f}", direction, description, n]
    text = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
    return "csv-" + hashlib.sha256(text.encode()).hexdigest()[:32]


def _transaction(row: dict, account: Account, seen: Counter) -> Transaction:
    """One row; `seen` counts the equal rows of the file so far."""
    if any(row.get(None, ())):
        raise BadFile("more cells than columns, a text with a comma goes in double quotes")
    day = _cell(row, "date", date.fromisoformat, "must be a day like 2026-01-31")
    amount = _cell(
        row, "amount_uah" if "amount_uah" in row else "amount",
        lambda v: Decimal(_matching(r"[0-9]{1,12}(\.[0-9]{1,2})?", v)), "must be a number like 123.45, without a sign",
    )
    direction = _cell(row, "direction", lambda v: _matching("|".join(_DIRECTIONS), v), "must be income or expense")
    description = row["description"]
    if description is None:
        raise BadFile("description is missing, the row needs one cell for it, which may be empty")
    if None in row.values():
        raise BadFile("fewer cells than columns")
    moment = _cell(
        row, "time", lambda v: _utc(v) if v else datetime.combine(day, time.min),
        "must be a date and time like 2026-01-31T14:05:00, or empty",
    )
    mcc = _cell(row, "mcc", lambda v: int(_matching("[0-9]+", v)) if v else None, "must be a whole number, or empty")
    _cell(
        row, "currency", lambda v: _matching(f"|{account.currency}", v.strip()),
        f"must be {account.currency}, the currency of account {account.id}, or empty",
    )
    seen[day, amount, direction, description] += 1
    n = seen[day, amount, direction, description]
    return Transaction(
        id=row.get("id") or _made_id(account.id, day, amount, direction, description, n),
        account_id=account.id, date=day, time=moment, amount=amount, currency=account.currency,
        direction=direction, mcc=mcc, description=description, comment=row.get("comment") or "", source="bank",
    )


def _refuse_columns(name: str, columns: Sequence[str] | None) -> None:
    """A file without a needed column, or with one twice; a file with no line at all has no rows."""
    if columns is None:
        return
    have = Counter("amount" if column == "amount_uah" else column for column in columns)
    for column in _NEEDED:
        if not have[column]:
            raise BadFile(f"{name}: no column {column}, columns are separated by commas")
    for column in (*_NEEDED, *_OPTIONAL):
        if have[column] > 1:
            raise BadFile(f"{name}: two columns {column}")


def _rows(name: str, reader: csv.DictReader, account: Account) -> list[Transaction]:
    _refuse_columns(name, reader.fieldnames)
    seen: Counter = Counter()
    found = []
    for row in reader:
        try:
            found.append(_transaction(row, account, seen))
        except BadFile as bad:
            line = reader.line_num - sum(cell.count("\n") for cell in row.values() if isinstance(cell, str))
            raise BadFile(f"{name}, line {line}: {bad}") from None
    return found


def _file_rows(path: Path, accounts: dict[str, Account]) -> list[Transaction]:
    account_id = account_of(path.name, accounts)
    if account_id not in accounts:
        raise ValueError(f"raw file {path.name} belongs to unknown account {account_id!r}")
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return _rows(path.name, csv.DictReader(handle, strict=True), accounts[account_id])
    except (UnicodeDecodeError, csv.Error):
        raise BadFile(f"{path.name} can't be read as a UTF-8 CSV file") from None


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
    """The bank balances and rates of `balances.json`; a ValueError reason never carries an amount."""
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
