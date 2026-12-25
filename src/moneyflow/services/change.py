"""One way to change the build inputs: propose, build in memory, save what differs under the version."""

from collections.abc import Callable, Iterator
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


def unchanged(inputs: Inputs) -> Proposed[None]:
    """The inputs as they are, for a run that only builds what the source data gives."""
    return Proposed(inputs, lambda session: None, no_check)


@dataclass(frozen=True)
class Built[T]:
    """One build and what it was read at. Nothing is saved yet."""

    version: int
    proposed: Proposed[T]
    ledger: Ledger
    stored: store.Results
    derived: store.Results


def builds[T](conn: store.Connection, propose: Callable[[Inputs], Proposed[T]], *, today: date) -> Iterator[Built[T]]:
    """Read, build and derive, again each time the caller asks for more; Busy after the last try.

    The version is read before anything else, so whatever changes meanwhile shows as a moved version.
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
            derived = store.result_documents(ledger, summaries=summaries, inputs=proposed.inputs)
        except Exception:
            # The collections are read one by one: a failure on inputs that moved meanwhile says nothing about them.
            # The caller saves outside this block, a commit that may have landed is never tried again.
            if store.load_version(conn) == version:
                raise
            continue
        yield Built(version, proposed, ledger, stored, derived)
    raise Busy


def apply_change[T](
    conn: store.Connection, propose: Callable[[Inputs], Proposed[T]], *, today: date, only_if_different: bool
) -> tuple[Built[T], T | None]:
    """The loop behind `change` and `rebuild`: what was built and what `write` returned.

    A save over a version that moved builds again. With `only_if_different` nothing is written, `write` included,
    when the results are the stored ones.
    """
    for built in builds(conn, propose, today=today):
        if only_if_different and store.same_results(built.stored, built.derived):
            return built, None
        try:
            return built, store.save(
                conn, version=built.version, write=built.proposed.write, stored=built.stored, derived=built.derived
            )
        except store.VersionMoved:
            continue
    raise AssertionError("unreachable: builds ends with Busy")


@dataclass(frozen=True)
class Preview:
    """What a change would do to the ledger: the number of entries and their budget months."""

    entries: int
    months: tuple[str, ...]


def preview[T](conn: store.Connection, propose: Callable[[Inputs], Proposed[T]], *, today: date) -> Preview:
    """What `change` would do to the ledger with the same `propose`; writes nothing."""
    return difference(current(conn, propose, today=today))


def current[T](conn: store.Connection, propose: Callable[[Inputs], Proposed[T]], *, today: date) -> Built[T]:
    """A build of what is stored now; writes nothing."""
    for built in builds(conn, propose, today=today):
        if store.load_version(conn) == built.version:
            return built
    raise AssertionError("unreachable: builds ends with Busy")


def difference[T](built: Built[T]) -> Preview:
    """The ledger entries the build changes, against the ones stored when it read."""
    old, new = ({d["_id"]: d for d in results["ledger_entries"]} for results in (built.stored, built.derived))
    moved = [i for i in old.keys() | new.keys() if old.get(i) != new.get(i)]
    months = {side[i]["budget_month"] for side in (old, new) for i in moved if i in side}
    return Preview(len(moved), tuple(sorted(months - {None})))


def change[T](conn: store.Connection, propose: Callable[[Inputs], Proposed[T]], *, today: date) -> T:
    """Apply what `propose` returns for the current inputs; it runs again when someone else saved meanwhile.

    It always saves: an input can change with no difference in the results.
    """
    return apply_change(conn, propose, today=today, only_if_different=False)[1]  # type: ignore[return-value]
