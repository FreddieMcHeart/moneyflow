"""Leave one transaction out of the numbers, and count it again (MF-48/T1)."""

import dataclasses
from datetime import date

from moneyflow.core.kinds.exclude import NOT_COUNTED, OPERATOR_MARK
from moneyflow.core.model import Inputs, Ruling, RulingChange
from moneyflow.services.change import Proposed, change, no_check
from moneyflow.storage import store


def leave_out(conn: store.Connection, transaction_id: str, note: str, *, today: date) -> RulingChange:
    """Refuses in the spec's order, then whatever the build refuses."""
    payload = {"reason": NOT_COUNTED, "note": note}
    mark = Ruling(f"{OPERATOR_MARK}{transaction_id}", transaction_id, "exclude", payload, "operator")

    def propose(inputs: Inputs) -> Proposed[RulingChange]:
        store.refuse_not_counted(conn, transaction_id)
        return Proposed(
            dataclasses.replace(inputs, rulings=(*inputs.rulings, mark)),
            lambda session: store.set_not_counted(conn, transaction_id, note, session=session),
            no_check,
        )

    return change(conn, propose, today=today)


def count_again(conn: store.Connection, transaction_id: str, *, today: date) -> RulingChange:
    """Refuses: no such transaction, no mark to undo, build."""

    def propose(inputs: Inputs) -> Proposed[RulingChange]:
        store.refuse_counted_again(conn, transaction_id)
        others = tuple(r for r in inputs.rulings if r.id != f"{OPERATOR_MARK}{transaction_id}")
        return Proposed(
            dataclasses.replace(inputs, rulings=others),
            lambda session: store.clear_not_counted(conn, transaction_id, session=session),
            no_check,
        )

    return change(conn, propose, today=today)
