"""Rebuild service: load inputs, build the ledger and its month summaries, save both. A refusal saves nothing."""

from datetime import date

from moneyflow.core.build import build
from moneyflow.core.cycles import build_cycles
from moneyflow.core.model import Ledger
from moneyflow.core.reports import month_summaries
from moneyflow.storage import store


def rebuild(conn: store.Connection, *, today: date) -> Ledger:
    """`today` is required: the caller owns the clock (the CLI passes `date.today()`)."""
    inputs = store.load_inputs(conn, today=today)
    ledger = build(inputs)
    summaries = month_summaries(ledger, build_cycles(list(ledger), inputs), inputs)
    store.save_ledger(conn, ledger, summaries=summaries, built_for=today)
    return ledger
