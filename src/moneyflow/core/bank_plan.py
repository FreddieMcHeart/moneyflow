"""What a pull asks the bank and when. No I/O and no clock: the caller gives the accounts, the marks and the time."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise

from moneyflow.core.model import Account, Transaction

SPAN = timedelta(days=31)  # the most one statement request covers
OVERLAP = timedelta(days=7)  # asked again before the mark, for late rows
FOP_BACK = timedelta(days=3)  # the bank may show the FOP side later than the card side
MAX_ROWS = 500  # the most one statement answer holds
GAP = timedelta(seconds=65)  # between two requests on one token
FOP_TEXT = "рахунку ФОП"  # a card row that says money came from a FOP account


@dataclass(frozen=True)
class Statement:
    """One statement request."""

    account_id: str
    token_env: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Balances:
    """One balance request."""

    token_env: str


def from_bank(account: Account) -> bool:
    """Whether the account is one the bank can be asked about."""
    return account.include and account.kind == "bank" and bool(account.token_env)


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time(), UTC)


def _moment(row: Transaction) -> datetime:
    return row.time.replace(tzinfo=UTC)  # a row's time has no zone and means UTC


def _any_since(called: Sequence[datetime], mark: datetime | None) -> bool:
    return any(mark is None or at > mark - FOP_BACK for at in called)


def daily(accounts: Sequence[Account]) -> tuple[Account, ...]:
    """The accounts every run asks."""
    return tuple(a for a in accounts if from_bank(a) and a.pull == "always")


def mark_of(account_id: str, marks: Mapping[str, datetime], newest: Mapping[str, date]) -> datetime | None:
    """The account's mark, else the start of its newest row's day."""
    if account_id in marks:
        return marks[account_id]
    return _day_start(newest[account_id]) if account_id in newest else None


def start_of(run_at: datetime, mark: datetime | None, asked: date | None = None) -> datetime:
    """Where the statement of one account starts."""
    found = [run_at - SPAN]
    if mark is not None:
        found.append(mark - OVERLAP)
    if asked is not None:
        found.append(_day_start(asked))
    return min(found)


def statements(account: Account, start: datetime, end: datetime) -> tuple[Statement, ...]:
    """The requests from `start` to `end`, oldest first."""
    edges = [start]
    while end - edges[-1] > SPAN:
        edges.append(edges[-1] + SPAN)
    edges.append(end)
    return tuple(Statement(account.id, account.token_env, since, until) for since, until in pairwise(edges))


def rest_of(asked: Statement, rows: Sequence[Transaction]) -> Statement | None:
    """The request for the rows a full answer left out."""
    if len(rows) < MAX_ROWS:
        return None
    oldest = min(_moment(row) for row in rows)
    if oldest >= asked.end:
        raise ValueError("no row is before the end of the request")
    return replace(asked, end=oldest) if oldest > asked.start else None


def distinct(rows: Sequence[Transaction]) -> tuple[Transaction, ...]:
    """One row per id, the last copy wins."""
    return tuple({row.id: row for row in rows}.values())


def also_needed(
    accounts: Sequence[Account], rows: Sequence[Transaction], marks: Mapping[str, datetime | None],
) -> tuple[Account, ...]:
    """The on-demand accounts that the card rows call for."""
    on_demand = [a for a in accounts if a.pull == "on-demand"]
    own = {a.id for a in on_demand}
    called = [_moment(row) for row in rows if FOP_TEXT in row.description and row.account_id not in own]
    return tuple(a for a in on_demand if from_bank(a) and _any_since(called, marks.get(a.id)))


def balances(accounts: Sequence[Account]) -> tuple[Balances, ...]:
    """One balance request per token."""
    return tuple(Balances(env) for env in dict.fromkeys(a.token_env for a in accounts if from_bank(a)))


def most_left(waiting: Sequence[Statement | Balances]) -> int:
    """The count of the token that has the most requests waiting, 0 for none."""
    return max(Counter(one.token_env for one in waiting).values(), default=0)


def minutes_left(left: int) -> int:
    """The minutes that `left` requests and the save take, rounded up."""
    return -(-(left * GAP + timedelta(seconds=30)) // timedelta(minutes=1))


def next_share(share: float, left: int) -> float:
    """The share of the bar after one more step; `left` counts that step."""
    if left < 1:
        raise ValueError("no step is left")
    return share + (1 - share) / left


def next_request(
    waiting: Sequence[Statement | Balances], free_at: Mapping[str, datetime], now: datetime,
) -> tuple[Statement | Balances, timedelta]:
    """The request that can go first and how long to wait for it."""
    def order(request: Statement | Balances) -> tuple[timedelta, bool]:
        wait = max(free_at.get(request.token_env, now) - now, timedelta())
        return wait, isinstance(request, Balances)

    chosen = min(waiting, key=order)  # min keeps the given order of equal requests
    return chosen, order(chosen)[0]
