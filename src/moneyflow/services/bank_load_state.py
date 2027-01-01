"""What the app tells about the bank load, and the start of one."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from moneyflow.adapters import cloud_run
from moneyflow.core.bank_plan import minutes_left
from moneyflow.core.model import Transaction
from moneyflow.storage import store
from moneyflow.storage.store import BankLoad


@dataclass(frozen=True)
class Progress:
    step: int | None
    steps: int | None
    share: float
    doing: str | None
    grew: bool
    minutes_left: int | None


@dataclass(frozen=True)
class Result:
    added: int
    changed: int
    balances_ok: bool | None
    differences: int


@dataclass(frozen=True)
class Failure:
    code: str
    person: str | None = None


@dataclass(frozen=True)
class HeldLine:
    day: date
    amount: Decimal
    currency: str
    account: str
    reason: str
    id: str
    description: str
    comment: str


@dataclass(frozen=True)
class ChangedLine:
    id: str
    description: str
    comment: str
    day: date
    amount: Decimal
    currency: str
    account: str
    category: str | None
    subcategory: str | None


@dataclass(frozen=True)
class LoadState:
    state: str  # never, starting, going, done, failed
    run: str | None
    by: str | None
    started_at: datetime | None
    ended_at: datetime | None
    last_ok_at: datetime | None
    progress: Progress | None
    result: Result | None
    error: Failure | None
    held: tuple[HeldLine, ...]
    answers_changed: tuple[ChangedLine, ...]


_RUNNING = ("starting", "going")


def _progress(found: BankLoad) -> Progress:
    minutes = None if found.left is None else minutes_left(found.left)
    return Progress(found.step, found.steps, found.share or 0, found.doing, found.grew, minutes)


def _result(found: BankLoad) -> Result:
    return Result(found.added, found.changed, found.balances_ok, found.differences)


def _failure(conn: store.Connection, code: str, token_env: str | None) -> Failure:
    refused = code == "token_refused" and token_env
    return Failure(code, store.load_token_person(conn, token_env) if refused else None)


def _held(conn: store.Connection, held: tuple[tuple[Transaction, str], ...]) -> tuple[HeldLine, ...]:
    if not held:
        return ()
    names = store.load_account_names(conn)
    return tuple(
        HeldLine(row.date, row.amount, row.currency, names.get(row.account_id, ""), reason, row.id, row.description, row.comment)
        for row, reason in held)


def _changed(
    conn: store.Connection, changed: tuple[tuple[Transaction, str | None, str | None], ...],
) -> tuple[ChangedLine, ...]:
    """Newest day first."""
    if not changed:
        return ()
    names = store.load_account_names(conn)
    return tuple(
        ChangedLine(
            row.id, row.description, row.comment, row.date, row.amount, row.currency, names.get(row.account_id, ""),
            category, subcategory)
        for row, category, subcategory in sorted(changed, key=lambda one: one[0].date, reverse=True))


def read(conn: store.Connection, *, now: datetime) -> LoadState:
    """The state of the load as the page needs it; nothing is written."""
    found = store.load_bank_load(conn)
    if found is None:
        return LoadState("never", None, None, None, None, None, None, None, None, (), ())
    state, code = found.state, found.error
    if state in _RUNNING and found.alive_until <= now:
        state, code = "failed", "stopped"
    return LoadState(
        state, found.run, found.by, found.started_at, found.ended_at, found.last_ok_at,
        _progress(found) if state in _RUNNING else None,
        _result(found) if state == "done" else None,
        _failure(conn, code, found.error_token) if state == "failed" else None,
        _held(conn, found.held), _changed(conn, found.answers_changed))


def start(
    conn: store.Connection, *, now: datetime, run_job: Callable[[], None], say: Callable[..., None],
) -> bool | None:
    """Start a run. None: one is going. True: started. False: Google refused."""
    run = secrets.token_hex(8)
    if store.start_bank_load(conn, run=run, now=now) is None:
        return None
    try:
        run_job()
    except cloud_run.NotStarted as error:
        say(severity="ERROR", code="not_started", status=error.status)
        store.refuse_bank_start(conn, run, now=now)
        return False
    except cloud_run.NoAnswer:  # the job takes the run over, or its lease ends and it reads as stopped
        say(severity="WARNING", code="no_answer")
    return True
