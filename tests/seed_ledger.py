"""Store a ledger as it is given, for tests that need stored results without a build."""

from collections.abc import Iterable
from datetime import date

from moneyflow.core.model import Ledger
from moneyflow.core.reports import MonthSummary
from moneyflow.storage import store


def _ids(conn, collection: str, field: str) -> set[str]:
    return {d[field] for d in conn.db[collection].find({}, {field: 1})}


def seed_ledger(conn, ledger: Ledger, *, summaries: Iterable[MonthSummary], built_for: date) -> None:
    """Checked against the ids stored now, then saved as a difference on the current version."""
    references = {
        "transaction_ids": _ids(conn, "transactions", "_id")
        | {f"transfer:{i}" for i in _ids(conn, "transfers", "_id")}
        | {f"cash-edit:{i}" for i in _ids(conn, "cash_edits", "_id")},
        "account_ids": _ids(conn, "accounts", "_id"),
        "categories": _ids(conn, "categories", "name"),
    }
    derived = store.result_documents(ledger, summaries=summaries, built_for=built_for, references=references)
    store.save(
        conn, version=store.load_version(conn), write=lambda session: None, stored=store.load_results(conn),
        derived=derived,
    )
