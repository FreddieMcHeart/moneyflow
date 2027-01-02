"""The month of a salary: read it, preview a change, save it and take it back (MF-52/T2)."""

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moneyflow.core.cycles import (
    build_cycles, counted_days, is_salary, month_choices, start_without, suggested_month, suggested_start,
)
from moneyflow.core.model import Inputs, Ruling
from moneyflow.core.screens import StoredRow
from moneyflow.services.change import Built, Proposed, apply_change, current, no_check
from moneyflow.storage import store


@dataclass(frozen=True)
class Salary:
    transaction_id: str
    date: date
    amount: Decimal
    currency: str
    amount_uah: Decimal | None
    description: str
    month: str | None
    start: date | None
    months: tuple[str, ...]
    suggested_month: str


@dataclass(frozen=True)
class Previous:
    month: str | None
    end: date | None


@dataclass(frozen=True)
class Effect:
    month: str
    start: date | None  # None: a removal
    month_start: date | None
    start_changes: bool
    previous: Previous
    moved: int
    counted_month: str | None


class NotASalary(Exception):
    """The transaction is not a counted income of an income account."""


class MonthNotOffered(Exception):
    """The month is not one to choose from."""


class NoAnswer(Exception):
    """There is no month to remove."""


class SplitSalary(Exception):
    """A split salary is changed with the entries command."""

    code = "salary_split"

    def __str__(self) -> str:
        return "change it with the entries command"


class OnlyMonth(Exception):
    """Without the only month no row would be in any."""

    code = "salary_only_month"

    def __str__(self) -> str:
        return "this is the only month, it can't be removed"


def _salary_row(conn: store.Connection, transaction_id: str) -> StoredRow:
    """Refuses: no such transaction, not a salary, split. With calendar months no row is a salary."""
    if not store.transaction_exists(conn, transaction_id):
        raise store.NoSuchTransaction(transaction_id)
    if store.load_settings(conn).months == "calendar":
        raise NotASalary(transaction_id)
    income = store.load_income_account_ids(conn)
    rows = [r for r in store.load_transaction_rows(conn, transaction_id) if is_salary(r.entry, income)]
    if not rows:
        raise NotASalary(transaction_id)
    if any(r.entry.part for r in rows):
        raise SplitSalary
    return rows[0]


def read(conn: store.Connection, transaction_id: str) -> Salary:
    row = _salary_row(conn, transaction_id)
    entry, cycles = row.entry, store.load_cycles(conn)
    month, start = store.load_salary_answer(conn, transaction_id) or (None, None)
    return Salary(
        transaction_id=transaction_id, date=entry.date, amount=entry.amount, currency=entry.currency,
        amount_uah=entry.amount_uah, description=row.description, month=month,
        start=None if month is None else start or entry.date,
        months=month_choices(cycles, entry.date),
        suggested_month=month or suggested_month(cycles, entry.date),
    )


def _without_answer(inputs: Inputs, transaction_id: str) -> tuple[Ruling, ...]:
    return tuple(
        r for r in inputs.rulings
        if r.transaction_id != transaction_id
        or not (r.kind == "attribute" or (r.kind == "counted_on" and r.payload.get("part") is None))
    )


def _first_start(conn: store.Connection, inputs: Inputs, transaction_id: str, month: str, day: date) -> date:
    """The start offered for `month`: the stored day for the salary's own month, else the suggested one."""
    answer = store.load_salary_answer(conn, transaction_id)
    if answer and answer[0] == month:
        return answer[1] or day
    started = start_without(list(store.load_ledger(conn)), inputs, month, transaction_id)
    return suggested_start(day, month, started)


def _answering(
    conn: store.Connection, transaction_id: str, month: str, start: date | None
) -> Callable[[Inputs], Proposed[None]]:
    """Refuses: the salary, then the month; the build refuses months out of order."""

    def propose(inputs: Inputs) -> Proposed[None]:
        day = _salary_row(conn, transaction_id).entry.date
        if month not in month_choices(store.load_cycles(conn), day):
            raise MonthNotOffered(month)
        chosen = start or _first_start(conn, inputs, transaction_id, month, day)
        stored = None if chosen == day else chosen  # the own day needs no counted_on
        answer = [Ruling(f"attribute:{transaction_id}", transaction_id, "attribute", {"budget_month": month}, "operator")]
        if stored:
            payload = {"date": stored.isoformat(), "part": None}
            answer.append(Ruling(f"counted_on:{transaction_id}", transaction_id, "counted_on", payload, "operator"))

        def write(session) -> None:
            store.set_salary_month(conn, transaction_id, month, stored, session=session)

        rulings = (*_without_answer(inputs, transaction_id), *answer)
        return Proposed(dataclasses.replace(inputs, rulings=rulings), write, no_check)

    return propose


def _removing(conn: store.Connection, transaction_id: str, left: list[str]) -> Callable[[Inputs], Proposed[None]]:
    """Refuses: the salary, no answer, the only month. The month the salary leaves goes to `left`."""

    def propose(inputs: Inputs) -> Proposed[None]:
        _salary_row(conn, transaction_id)
        answer = store.load_salary_answer(conn, transaction_id)
        if answer is None:
            raise NoAnswer(transaction_id)
        rulings = _without_answer(inputs, transaction_id)
        if not any(r.kind == "attribute" for r in rulings):
            raise OnlyMonth
        left.append(answer[0])

        def write(session) -> None:
            store.clear_salary_month(conn, transaction_id, session=session)

        return Proposed(dataclasses.replace(inputs, rulings=rulings), write, no_check)

    return propose


def _moved(built: Built, transaction_id: str) -> int:
    """The transactions other than this one with a row whose budget month the build changes."""
    old, new = (
        {d["_id"]: (d["transaction_id"], d["budget_month"]) for d in side["ledger_entries"]}
        for side in (built.stored, built.derived)
    )
    changed = {old[i][0] for i in old.keys() & new.keys() if old[i] != new[i]}
    return len(changed - {transaction_id})


def _effect(built: Built, transaction_id: str, month: str) -> Effect:
    """What the build does to `month`; the preview, the save and the removal all answer with this."""
    inputs = built.proposed.inputs
    cycles = build_cycles(list(built.ledger), inputs)
    day = next(e.date for e in built.ledger if e.transaction_id == transaction_id)
    answered = any(r.kind == "attribute" and r.transaction_id == transaction_id for r in inputs.rulings)
    before = [c for c in cycles if c.budget_month < month]
    old, new = (
        {d["budget_month"]: d["cycle_start"] for d in side["month_summaries"]}
        for side in (built.stored, built.derived)
    )
    return Effect(
        month=month,
        start=counted_days(inputs).get((transaction_id, 0), day) if answered else None,
        month_start=next((c.start for c in cycles if c.budget_month == month), None),
        start_changes=old.get(month) != new.get(month),
        previous=Previous(before[-1].budget_month, before[-1].end) if before else Previous(None, None),
        moved=_moved(built, transaction_id),
        counted_month=next(
            d["budget_month"] for d in built.derived["ledger_entries"] if d["transaction_id"] == transaction_id
        ) if answered else None,
    )


def preview(conn: store.Connection, transaction_id: str, month: str, start: date | None, *, today: date) -> Effect:
    built = current(conn, _answering(conn, transaction_id, month, start), today=today)
    return _effect(built, transaction_id, month)


def preview_removal(conn: store.Connection, transaction_id: str, *, today: date) -> Effect:
    left: list[str] = []
    built = current(conn, _removing(conn, transaction_id, left), today=today)
    return _effect(built, transaction_id, left[-1])


def save(conn: store.Connection, transaction_id: str, month: str, start: date, *, today: date) -> Effect:
    propose = _answering(conn, transaction_id, month, start)
    built, _ = apply_change(conn, propose, today=today, only_if_different=False)
    return _effect(built, transaction_id, month)


def remove(conn: store.Connection, transaction_id: str, *, today: date) -> Effect:
    left: list[str] = []
    built, _ = apply_change(conn, _removing(conn, transaction_id, left), today=today, only_if_different=False)
    return _effect(built, transaction_id, left[-1])
