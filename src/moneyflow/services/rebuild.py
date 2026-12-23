"""Rebuild service: load inputs, build the ledger and its month summaries, save the difference. A refusal saves nothing."""

from datetime import date

from moneyflow.core.model import Ledger
from moneyflow.services.change import Proposed, apply_change, no_check
from moneyflow.storage import store


def rebuild(conn: store.Connection, *, today: date) -> Ledger:
    """A change with no input change: nothing different, nothing written.

    `today` is required: the caller owns the clock (the CLI passes `date.today()`).
    """
    ledger, _ = apply_change(
        conn, lambda inputs: Proposed(inputs, lambda session: None, no_check), today=today, only_if_different=True
    )
    return ledger
