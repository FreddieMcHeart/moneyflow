"""Store a ledger as it is given, for tests that need stored results without a build."""

from collections.abc import Iterable

from moneyflow.core.model import Ledger
from moneyflow.core.reports import MonthSummary
from moneyflow.storage import store
from tests.core._builders import TODAY


def seed_ledger(conn, ledger: Ledger, *, summaries: Iterable[MonthSummary]) -> None:
    """Checked against the inputs stored now, then saved as a difference on the current version."""
    inputs = store.load_inputs(conn, today=TODAY)
    derived = store.result_documents(ledger, summaries=summaries, inputs=inputs)
    store.save(
        conn, version=store.load_version(conn), write=lambda session: None, stored=store.load_results(conn),
        derived=derived,
    )
