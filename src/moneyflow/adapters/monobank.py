"""Monobank's personal API: the statement of an account and the balances of a token."""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPException

from moneyflow.core.bank_plan import GAP, Statement
from moneyflow.core.model import Account, BankBalance, Transaction

BANK = "https://api.monobank.ua"  # the only address a token is sent to
_CURRENCY_NUMBERS = {"UAH": 980, "USD": 840, "EUR": 978, "GBP": 826, "PLN": 985}  # ISO 4217
_LIMITED_WAIT, _LONGEST_WAIT = 60, 120  # seconds after a 429


class BankError(Exception):
    """The bank gave nothing to use; the message is fixed, so it carries no data."""


class TokenRefused(BankError):
    code = "token_refused"

    def __init__(self) -> None:
        super().__init__("the bank refused the token")


class BankDown(BankError):
    code = "bank_down"

    def __init__(self) -> None:
        super().__init__("the bank didn't answer")


@dataclass(frozen=True)
class BankAccount:
    """One account of a token."""

    id: str
    type: str
    currency: str  # the ISO number as text when the code isn't known here


@dataclass(frozen=True)
class Answer:
    """What one request brought."""

    status: int
    body: bytes
    retry_after: str | None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib sends the headers on to the address of a redirect, the token with them."""

    def redirect_request(self, *args) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def ask_bank(path: str, token: str, timeout: float) -> Answer:
    """The one place that opens a connection."""
    request = urllib.request.Request(BANK + path, headers={"X-Token": token})
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return Answer(response.status, response.read(), response.headers.get("Retry-After"))
    except urllib.error.HTTPError as error:
        with error:
            return Answer(error.code, error.read(), error.headers.get("Retry-After"))


def _try(ask: Callable[[str, str, float], Answer], path: str, token: str, timeout: float) -> Answer | None:
    """One try; None when the bank didn't answer."""
    try:
        return ask(path, token, timeout)
    except (OSError, HTTPException):
        return None
    except ValueError:  # a request that can't be sent; urllib's text may hold the token
        return Answer(0, b"", None)


def _retry_after(value: str | None) -> int:
    seconds = int(value) if value and value.isascii() and value.isdigit() else _LIMITED_WAIT
    return min(seconds, _LONGEST_WAIT)


def _wait_of(answer: Answer | None, left: dict[str, int]) -> float | None:
    """How long to wait before asking again; None when this answer is the last word."""
    if answer is None or 500 <= answer.status < 600:
        kind, wait = "failed", GAP.total_seconds()
    elif answer.status == 429:
        kind, wait = "limited", _retry_after(answer.retry_after)
    else:
        return None
    if not left[kind]:
        raise BankDown
    left[kind] -= 1
    return wait


def _body(answer: Answer) -> bytes:
    if answer.status == 200:
        return answer.body
    if answer.status == 401 or (answer.status == 403 and isinstance(_parsed(answer.body), dict)):
        raise TokenRefused
    raise BankDown


def _get(
    path: str, token: str, sleep: Callable[[float], None], timeout: float,
    ask: Callable[[str, str, float], Answer],
) -> bytes:
    """The body of a 200, asked again as the answers allow."""
    left = {"failed": 2, "limited": 1}
    while True:
        answer = _try(ask, path, token, timeout)
        wait = _wait_of(answer, left)
        if wait is None:
            return _body(answer)
        sleep(wait)


def _parsed(body: bytes) -> object:
    """The parsed JSON, None when it isn't JSON."""
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        return None


def _whole(value: object) -> bool:
    return type(value) is int  # true and 10.0 are not whole numbers


def _utc(seconds: int) -> datetime | None:
    """The UTC moment without a zone, None when datetime can't hold it."""
    try:
        return datetime.fromtimestamp(seconds, UTC).replace(tzinfo=None)
    except (OverflowError, ValueError, OSError):
        return None


def _usable(item: object) -> bool:
    """A dict with an id, and every field the row takes of the type the bank gives it."""
    if not isinstance(item, dict) or not item.get("id"):
        return False
    texts = (item["id"], item.get("description") or "", item.get("comment") or "")
    numbers = (item.get("time"), item.get("amount"), item.get("mcc") or 0)
    return all(isinstance(text, str) for text in texts) and all(_whole(number) for number in numbers)


def _row(item: object, account: Account) -> Transaction | None:
    """The row as read_raw gives it, None when the bank's row can't be one."""
    if not _usable(item):
        return None
    moment = _utc(item["time"])
    if moment is None:
        return None
    return Transaction(
        id=item["id"], account_id=account.id, date=moment.date(), time=moment,
        amount=Decimal(abs(item["amount"])).scaleb(-2), currency=account.currency,
        direction="income" if item["amount"] > 0 else "expense", mcc=item.get("mcc"),
        description=item.get("description") or "", comment=item.get("comment") or "", source="bank",
    )


def _balance(item: dict, account: Account, read_at: datetime) -> BankBalance | None:
    """The account's balance, None when the bank's numbers can't be used."""
    balance, limit = item.get("balance"), item.get("creditLimit")
    if item.get("currencyCode") != _CURRENCY_NUMBERS.get(account.currency, 0):
        return None
    if not (_whole(balance) and _whole(limit) and limit >= 0):
        return None
    return BankBalance(
        account.id, Decimal(balance - limit).scaleb(-2), account.currency, read_at,
        Decimal(limit).scaleb(-2) if limit else None,
    )


def read_statement(
    asked: Statement, account: Account, token: str, *, sleep: Callable[[float], None], timeout: float = 30,
    ask: Callable[[str, str, float], Answer] = ask_bank,
) -> tuple[Transaction, ...]:
    """The rows of one statement request."""
    span = f"{int(asked.start.timestamp())}/{int(asked.end.timestamp())}"
    items = _parsed(_get(f"/personal/statement/{asked.account_id}/{span}", token, sleep, timeout, ask))
    if not isinstance(items, list):
        raise BankDown
    rows = tuple(_row(item, account) for item in items)
    if None in rows:  # a dropped row would be silent
        raise BankDown
    return rows


def _client_accounts(
    token: str, sleep: Callable[[float], None], timeout: float, ask: Callable[[str, str, float], Answer],
) -> list[dict]:
    """The accounts as the bank lists them for the token."""
    answer = _parsed(_get("/personal/client-info", token, sleep, timeout, ask))
    listed = answer.get("accounts") if isinstance(answer, dict) else None
    if not isinstance(listed, list) or not all(isinstance(item, dict) for item in listed):
        raise BankDown
    return listed


def _described(item: dict) -> bool:
    texts = (item.get("id"), item.get("type"))
    return all(isinstance(text, str) and text for text in texts) and _whole(item.get("currencyCode"))


def read_accounts(
    token: str, *, sleep: Callable[[float], None], timeout: float = 30,
    ask: Callable[[str, str, float], Answer] = ask_bank,
) -> tuple[BankAccount, ...]:
    """The accounts of the token."""
    listed = _client_accounts(token, sleep, timeout, ask)
    if not all(_described(item) for item in listed):
        raise BankDown
    codes = {number: code for code, number in _CURRENCY_NUMBERS.items()}
    return tuple(
        BankAccount(item["id"], item["type"], codes.get(item["currencyCode"], str(item["currencyCode"])))
        for item in listed
    )


def read_balances(
    accounts: Sequence[Account], token: str, read_at: datetime, *, sleep: Callable[[float], None], timeout: float = 30,
    ask: Callable[[str, str, float], Answer] = ask_bank,
) -> tuple[tuple[BankBalance, ...], tuple[str, ...]]:
    """The balances that were read, and the ids that were not."""
    listed = _client_accounts(token, sleep, timeout, ask)
    by_id = {item["id"]: item for item in listed if isinstance(item.get("id"), str)}
    found = {a.id: _balance(by_id.get(a.id, {}), a, read_at) for a in accounts}
    return tuple(b for b in found.values() if b), tuple(id for id, b in found.items() if not b)
