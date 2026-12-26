"""Cycles stage (A24): give every counted row the budget month of its counted day; a row counted before the
first cycle is outside_cycle. A salary with no month (counted income on an income account that no attribute ruling
gives one) is waiting instead, with no budget month, wherever its day falls.

Outside-cycle beats unresolved, as in the old pipeline: a leftover row is never an open question.
Excluded and waiting rows carry no budget month. With no cycle at all the stage only marks the waiting rows.
Refused: a counted_on ruling that is not on a counted row; then, with cycles, a split part without its own
counted_on ruling outside its parent's cycle, a split parent outside every cycle, and a debt row outside
every cycle.
"""

from dataclasses import replace
from datetime import date

from moneyflow.core.cycles import (
    Cycle, build_cycles, counted_day, counted_days, cycle_of, describe, outside_text, salaries_without_month,
)
from moneyflow.core.model import BuildRefused, Inputs, LedgerEntry
from moneyflow.core.stages.split import REASON as SPLIT_REASON


def _refuse_counted_on(entries: list[LedgerEntry], days: dict[tuple[str, int], date]) -> None:
    counted = {(e.transaction_id, e.part) for e in entries if e.status in ("kept", "unresolved")}
    for transaction_id, _ in sorted(days.keys() - counted):
        raise BuildRefused("counted_on ruling is not on a counted row", transaction_id)


def _wait(entries: list[LedgerEntry], inputs: Inputs) -> list[LedgerEntry]:
    waiting = set(salaries_without_month(entries, inputs))
    return [
        replace(e, status="waiting") if e.transaction_id in waiting and e.status in ("kept", "unresolved") else e
        for e in entries
    ]


def _assign(entries: list[LedgerEntry], found: tuple[Cycle, ...], days: dict[tuple[str, int], date]) -> list[LedgerEntry]:
    out: list[LedgerEntry] = []
    for e in entries:
        if e.status not in ("kept", "unresolved"):
            out.append(e)
            continue
        cycle = cycle_of(found, counted_day(e, days))
        out.append(replace(e, status="outside_cycle") if cycle is None else replace(e, budget_month=cycle.budget_month))
    return out


def _split_days(entries: list[LedgerEntry]) -> dict[str, date]:
    """The day of every split parent, a waiting salary left out: it has no cycle to leave."""
    waiting = {e.transaction_id for e in entries if e.status == "waiting"}
    return {
        e.transaction_id: e.date for e in entries
        if e.status == "excluded" and e.reason == SPLIT_REASON and e.transaction_id not in waiting
    }


def _refuse_split(entries: list[LedgerEntry], found: tuple[Cycle, ...], days: dict[tuple[str, int], date]) -> None:
    """Old `apply_splits`: a part stays in its parent's cycle (the lower bound holds for the last cycle too).
    A part with its own counted_on ruling is free to move."""
    home = {transaction_id: cycle_of(found, day) for transaction_id, day in _split_days(entries).items()}
    for transaction_id in sorted(home):
        if home[transaction_id] is None:
            raise BuildRefused("falls outside every cycle and cannot be split", transaction_id)
    for e in entries:
        cycle = None if (e.transaction_id, e.part) in days else home.get(e.transaction_id)
        if cycle is not None and cycle_of(found, e.date) != cycle:
            raise BuildRefused(f"part {e.part} dated {e.date}, outside the row's cycle {describe(cycle)}", e.transaction_id)


def _refuse_debt_outside(entries: list[LedgerEntry], inputs: Inputs, found: tuple[Cycle, ...]) -> None:
    debts = {r.transaction_id for r in inputs.rulings if r.kind == "debt"}
    for e in entries:
        if e.status == "outside_cycle" and e.transaction_id in debts:
            raise BuildRefused(
                f"debt on {e.transaction_id} is outside every budget cycle ({outside_text(e, found)})",
                e.transaction_id, code="not_in_a_month",
            )


def cycles(entries: list[LedgerEntry], inputs: Inputs) -> list[LedgerEntry]:
    found = build_cycles(entries, inputs)
    days = counted_days(inputs)
    _refuse_counted_on(entries, days)
    entries = _wait(entries, inputs)
    if not found:
        return entries
    _refuse_split(entries, found, days)
    out = _assign(entries, found, days)
    _refuse_debt_outside(out, inputs, found)
    return out
