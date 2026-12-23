"""One way to change the build inputs: propose, build in memory, save what differs under the version."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from pymongo.client_session import ClientSession

from moneyflow.core import build as core_build  # called through the module, so a test can patch the build
from moneyflow.core.cycles import build_cycles
from moneyflow.core.model import Inputs, Ledger
from moneyflow.core.reports import month_summaries
from moneyflow.storage import store

_TRIES = 5


@dataclass(frozen=True)
class Proposed[T]:
    inputs: Inputs  # the inputs with the change in them
    write: Callable[[ClientSession], T]  # runs inside the transaction; calls store functions with the session
    check: Callable[[Ledger], None]  # a last refusal that needs the built ledger


class Busy(Exception):
    """Every try found that someone else had saved first."""

    def __str__(self) -> str:
        return "another change is being saved, try again"


def no_check(ledger: Ledger) -> None:
    """For a change the build alone can refuse."""


def apply_change[T](
    conn: store.Connection, propose: Callable[[Inputs], Proposed[T]], *, today: date, only_if_different: bool
) -> tuple[Ledger, T | None]:
    """The loop behind `change` and `rebuild`: the built ledger and what `write` returned.

    The version is read before anything else, so whatever changes meanwhile fails the save. With `only_if_different`
    nothing is written, `write` included, when the results are the stored ones.
    """
    for _ in range(_TRIES):
        version = store.load_version(conn)
        try:
            inputs = store.load_inputs(conn, today=today)
            stored = store.load_results(conn)
            proposed = propose(inputs)
            ledger = core_build.build(proposed.inputs)
            proposed.check(ledger)
            summaries = month_summaries(ledger, build_cycles(list(ledger), proposed.inputs), proposed.inputs)
            derived = store.result_documents(
                ledger, summaries=summaries, built_for=today, references=store.references(proposed.inputs)
            )
        except Exception:
            # The collections are read one by one: a failure on inputs that moved meanwhile says nothing about them.
            # `save` stays outside, a commit that may have landed is never tried again.
            if store.load_version(conn) == version:
                raise
            continue
        if only_if_different and store.same_results(stored, derived):
            return ledger, None
        try:
            return ledger, store.save(conn, version=version, write=proposed.write, stored=stored, derived=derived)
        except store.VersionMoved:
            continue
    raise Busy


def change[T](conn: store.Connection, propose: Callable[[Inputs], Proposed[T]], *, today: date) -> T:
    """Apply what `propose` returns for the current inputs; it runs again when someone else saved meanwhile.

    It always saves: an input can change with no difference in the results.
    """
    return apply_change(conn, propose, today=today, only_if_different=False)[1]  # type: ignore[return-value]
