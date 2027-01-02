"""One load of the bank: the lock, the requests, the save and the progress, in the document `bank_load`."""

import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from pymongo.errors import PyMongoError

from moneyflow.adapters import monobank, rates
from moneyflow.core.bank_plan import (
    GAP, Balances, Statement, also_needed, balances, daily, distinct, from_bank, mark_of, most_left, next_request,
    next_share, rest_of, start_of, statements,
)
from moneyflow.core.model import Account, BankBalance, BuildRefused, Inputs, Transaction
from moneyflow.services.bank_import import Changed, Held, Options, Saved, save_rows
from moneyflow.services.check import check
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from moneyflow.storage.store import BankLoad, LoadLost

__all__ = ["Clock", "LoadFailed", "LoadGoing", "LoadLost", "Wanted", "load", "missing"]


class LoadGoing(Exception):
    def __init__(self) -> None:
        super().__init__("another load is going")


class LoadFailed(Exception):
    """The run failed; the document says why, with the same code."""

    def __init__(self, code: str) -> None:
        super().__init__(f"the load failed: {code}")
        self.code = code


@dataclass(frozen=True)
class Clock:
    """The time and the waiting of a run, given by the command."""

    now: Callable[[], datetime]  # UTC
    sleep: Callable[[float], None]


@dataclass(frozen=True)
class Wanted:
    """What one run was asked to do."""

    asked: Mapping[str, date]  # --from, by account id
    held_only: bool
    options: Options
    answer_within: float  # seconds one answer of the bank may take


def missing(accounts: Sequence[Account], tokens: Mapping[str, str]) -> tuple[str, ...]:
    """The settings a run needs and doesn't have."""
    return tuple(one.token_env for one in balances(accounts) if not tokens.get(one.token_env))


def _pairs(held: tuple[Held, ...]) -> tuple[tuple[Transaction, str], ...]:
    return tuple((one.row, one.reason) for one in held)


def _refused_ids(refusal: BuildRefused) -> list[str]:
    """The rows a person has to answer for: ids only, the log holds nothing else of a row."""
    return sorted({i for i in (refusal.transaction_id, *refusal.group) if i})


def _code(error: Exception) -> str:
    if isinstance(error, monobank.BankError):  # of a statement, one of the balances stops nothing
        return error.code
    if isinstance(error, (BuildRefused, EntryRefused, StoreRefused)):
        return "row_refused"
    return "database" if isinstance(error, PyMongoError) else "other"


@dataclass
class _Run:
    """One run that holds the lock, and how far it is."""

    conn: store.Connection
    tokens: Mapping[str, str]
    wanted: Wanted
    clock: Clock
    fetch: Callable[[str], bytes]
    ask: Callable[[str, str, float], monobank.Answer]
    say: Callable[..., None]
    found: BankLoad  # the document as the lock was taken
    waiting: list[Statement | Balances] = field(default_factory=list)
    free_at: dict[str, datetime] = field(default_factory=dict)  # by token setting
    marks: dict[str, datetime] = field(default_factory=dict)  # of the accounts this run asks
    read: list[BankBalance] = field(default_factory=list)
    balances_ok: bool | None = None  # None: no balance was asked
    step: int = 0
    steps: int = 1  # saving; each request adds one
    share: float = 0.0
    grew: bool = False
    since: datetime | None = None  # the start of the step
    token_env: str | None = None  # of the last request
    status: int | None = None  # of its last answer

    def go(self) -> None:
        inputs = store.load_inputs(self.conn, today=self._today())
        rows = self._still_held()
        if not self.wanted.held_only:
            rows += self._statements_of(inputs)
        self._save(distinct(rows), inputs.accounts)  # the bank's copy of a held row wins

    def fail(self, error: Exception) -> str:
        """Write the failure down, as far as the database lets it; the code."""
        code = _code(error)
        ids = {"ids": _refused_ids(error)} if isinstance(error, BuildRefused) else {}
        status = {"status": self.status} if isinstance(error, monobank.BankError) else {}
        self.say(severity="ERROR", code=code, error=type(error).__name__, **ids, **status)
        refused = self.token_env if code == "token_refused" else None
        try:
            self._write(state="failed", error=code, error_token=refused, ended_at=self.clock.now())
        except Exception as unwritten:
            self.say(severity="ERROR", code="not_written", error=type(unwritten).__name__)
        return code

    def _today(self) -> date:
        return self.clock.now().date()

    def _write(self, **fields: object) -> None:
        store.step_bank_load(self.conn, self.found.run, fields)

    def _alive(self, **fields: object) -> None:
        self._write(alive_until=self.clock.now() + store.LOAD_LEASE, **fields)

    def _still_held(self) -> tuple[Transaction, ...]:
        """The held rows that aren't stored by now."""
        rows = tuple(row for row, _ in self.found.held)
        stored = store.stored_documents(self.conn, [("transactions", {"_id": {"$in": [row.id for row in rows]}})])
        gone = {one.document["_id"] for one in stored}
        return tuple(row for row in rows if row.id not in gone)

    def _statements(
        self, accounts: Sequence[Account], marks: Mapping[str, datetime | None],
    ) -> tuple[Statement, ...]:
        run_at = self.found.started_at
        self.marks.update({a.id: run_at for a in accounts})
        return tuple(
            one for a in accounts
            for one in statements(a, start_of(run_at, marks[a.id], self.wanted.asked.get(a.id)), run_at)
        )

    def _plan(self, more: Sequence[Statement | Balances]) -> None:
        self.waiting += more
        self.steps += len(more)
        self._alive(
            step=self.step, steps=self.steps, share=self.share, grew=self.grew, left=most_left(self.waiting))

    def _statements_of(self, inputs: Inputs) -> tuple[Transaction, ...]:
        """Plan the run and ask every statement, those it turns out to need too; their rows."""
        accounts = inputs.accounts
        newest = {t.account_id: t.date for t in sorted(inputs.transactions, key=lambda t: t.date)}
        marks = {a.id: mark_of(a.id, self.found.marks, newest) for a in accounts}
        named = tuple(a for a in accounts if a.id in self.wanted.asked and a.pull != "always")
        self._plan((*self._statements((*daily(accounts), *named), marks), *balances(accounts)))
        rows: list[Transaction] = []
        on_demand_seen = False
        while any(isinstance(one, Statement) for one in self.waiting):
            request = self._wait(Statement)
            more = self._statement(request, accounts, rows)
            if not (on_demand_seen or any(isinstance(one, Statement) for one in (*self.waiting, *more))):
                on_demand_seen = True
                needed = [a for a in also_needed(accounts, rows, marks) if a.id not in self.marks]
                more += self._statements(needed, marks)
            if more:
                self.grew = True
                self._plan(more)
            self._answered(request, "statement")
        return tuple(rows)

    def _ask_balances(self, accounts: Sequence[Account]) -> None:
        """The balance requests of the plan, asked last: the rows are saved by now."""
        while self.waiting:
            request = self._wait(Balances)
            self._balances(request, accounts)
            self._answered(request, "balances")

    def _wait(self, kind: type) -> Statement | Balances:
        """The next request of a kind, after the wait its token needs."""
        waiting = [one for one in self.waiting if isinstance(one, kind)]
        request, wait = next_request(waiting, self.free_at, self.clock.now())
        self.waiting.remove(request)
        self.since, self.token_env, self.status = self.clock.now(), request.token_env, None
        self._alive(doing="balances" if kind is Balances else "statement")
        if wait:
            self._sleep(wait.total_seconds())
        return request

    def _answered(self, request: Statement | Balances, kind: str) -> None:
        self.free_at[request.token_env] = self.clock.now() + GAP
        self._finished(kind, self.status)

    def _sleep(self, seconds: float) -> None:
        self._alive()
        self.clock.sleep(seconds)

    def _ask(self, path: str, token: str, timeout: float) -> monobank.Answer:
        self._alive()
        self.status = None  # a try with no answer leaves no code of an earlier one
        answer = self.ask(path, token, timeout)
        self.status = answer.status
        return answer

    def _statement(
        self, request: Statement, accounts: Sequence[Account], rows: list[Transaction],
    ) -> tuple[Statement, ...]:
        account = next(a for a in accounts if a.id == request.account_id)
        found = monobank.read_statement(
            request, account, self.tokens[request.token_env], sleep=self._sleep,
            timeout=self.wanted.answer_within, ask=self._ask)
        rows += found
        rest = rest_of(request, found)
        return (rest,) if rest else ()

    def _balances(self, request: Balances, accounts: Sequence[Account]) -> None:
        asked = [a for a in accounts if from_bank(a) and a.token_env == request.token_env]
        try:
            read, unread = monobank.read_balances(
                asked, self.tokens[request.token_env], self.clock.now(), sleep=self._sleep,
                timeout=self.wanted.answer_within, ask=self._ask)
        except monobank.BankError:
            self.balances_ok = False
            return
        self.read += read
        self.balances_ok = self.balances_ok is not False and not unread

    def _finished(self, kind: str, status: object, **fields: object) -> None:
        """Count one step, write it down with `fields` and log it."""
        self.share = next_share(self.share, self.steps - self.step)
        self.step += 1
        self._alive(step=self.step, share=self.share, left=most_left(self.waiting), **fields)
        taken = self.clock.now() - self.since
        self.say(step=self.step, kind=kind, status=status, ms=round(taken.total_seconds() * 1000))

    def _guard(self, session, held: tuple[Held, ...], changed: tuple[Changed, ...]) -> None:
        """Held rows are written with the saved ones: the next run may not ask for their days again. The changed
        answers too, so that a person is told of each."""
        fields = {"alive_until": self.clock.now() + store.LOAD_LEASE, "held": _pairs(held)}
        if changed:  # an older app can't read the document with this key, so none before it says something
            new = tuple((one.row, one.category, one.subcategory) for one in changed)
            fields["answers_changed"] = (*self.found.answers_changed, *new)
        store.step_bank_load(self.conn, self.found.run, fields, session=session)

    def _save_balances(self) -> None:
        """What was read is saved, also when there is no rate for it."""
        if not self.read:
            return
        rate = ()
        if store.load_settings(self.conn).base_currency == "UAH":  # another base converts nothing
            try:
                rate = (rates.balance_rate(self._today(), self.fetch),)
            except rates.NoRate:
                self.balances_ok = False
        self._alive()  # the rate took time, and a run that lost its lock saves nothing
        if store.save_balances(self.conn, self.read, rate):
            self.balances_ok = False

    def _save(self, rows: tuple[Transaction, ...], accounts: Sequence[Account]) -> None:
        """The rows, then the balances; saving counts as the last step, when both are in."""
        started = self.clock.now()
        self._alive(doing="save", step=self.step, steps=self.steps, share=self.share)
        saved = save_rows(
            self.conn, rows, self.wanted.options, today=self._today(), fetch=self.fetch, guard=self._guard)
        self._alive(held=_pairs(saved.held))  # with nothing to save the guard isn't called
        spent = self.clock.now() - started
        self._ask_balances(accounts)
        self.since = self.clock.now() - spent
        self._alive(doing="save")
        self._save_balances()
        self._done(saved)

    def _done(self, saved: Saved) -> None:
        differences = check(self.conn, today=self._today())
        counts = {
            "added": len(saved.imported.added), "changed": len(saved.imported.changed),
            "balances_ok": self.balances_ok,
            "differences": sum(len(d.missing) + len(d.extra) + len(d.changed) for d in differences.values()),
        }
        now = self.clock.now()
        self._finished(
            "save", "ok", state="done", ended_at=now,
            last_ok_at=self.found.last_ok_at if self.wanted.held_only else now, marks={**self.found.marks, **self.marks}, **counts)
        self.say(held=len(saved.held), answers_changed=len(saved.changed), **counts)


def load(
    conn: store.Connection, tokens: Mapping[str, str], wanted: Wanted, *, clock: Clock,
    fetch: Callable[[str], bytes], ask: Callable[[str, str, float], monobank.Answer], say: Callable[..., None],
) -> None:
    """One run; raises LoadGoing, LoadFailed or LoadLost. `say(**fields)` writes one log line."""
    found = store.take_bank_load(conn, run=secrets.token_hex(8), now=clock.now())
    if found is None:
        raise LoadGoing
    run = _Run(conn, tokens, wanted, clock, fetch, ask, say, found)
    try:
        run.go()
    except LoadLost:
        raise
    except Exception as error:
        raise LoadFailed(run.fail(error)) from None
