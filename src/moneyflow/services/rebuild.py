"""Rebuild service: load inputs, build the ledger and its month summaries, save the difference. A refusal saves nothing."""

from datetime import date

from moneyflow.core.build import build
from moneyflow.core.cycles import build_cycles
from moneyflow.core.model import Ledger
from moneyflow.core.reports import month_summaries
from moneyflow.storage import store


def rebuild(conn: store.Connection, *, today: date) -> Ledger:
    """`today` is required: the caller owns the clock (the CLI passes `date.today()`).

    The version is read before the inputs, so an input that changes meanwhile fails the save.
    """
    version = store.load_version(conn)
    inputs = store.load_inputs(conn, today=today)
    stored = store.load_results(conn)
    ledger = build(inputs)
    summaries = month_summaries(ledger, build_cycles(list(ledger), inputs), inputs)
    derived = store.result_documents(ledger, summaries=summaries, built_for=today, references=store.references(inputs))
    if not store.same_results(stored, derived):
        store.save(conn, version=version, write=lambda session: None, stored=stored, derived=derived)
    return ledger
