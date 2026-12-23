"""Edit one transaction's category from the app, as one change (MF-31/T1)."""

import dataclasses
from datetime import date

from moneyflow.core.model import Inputs, Ruling, RulingChange
from moneyflow.services.change import Proposed, change, no_check
from moneyflow.storage import store


def _without_category(inputs: Inputs, transaction_id: str) -> tuple[Ruling, ...]:
    return tuple(r for r in inputs.rulings if not (r.transaction_id == transaction_id and r.kind == "category"))


def set_category(
    conn: store.Connection, transaction_id: str, category: str, subcategory: str | None, *, today: date
) -> RulingChange:
    """Refuses in the spec's order: no such transaction, not categorizable, unknown name, build."""
    payload = {"category": category, "subcategory": subcategory, "note": None}
    ruling = Ruling(f"category:{transaction_id}", transaction_id, "category", payload, "operator")

    def propose(inputs: Inputs) -> Proposed[RulingChange]:
        store.refuse_category_edit(conn, transaction_id)
        store.refuse_unknown_names(conn, category, subcategory)
        rulings = (*_without_category(inputs, transaction_id), ruling)
        return Proposed(
            dataclasses.replace(inputs, rulings=rulings),
            lambda session: store.set_category_ruling(conn, transaction_id, category, subcategory, session=session),
            no_check,
        )

    return change(conn, propose, today=today)


def clear_category(conn: store.Connection, transaction_id: str, *, today: date) -> RulingChange:
    """Refuses in the spec's order: no such transaction, not categorizable, no ruling to clear, build."""

    def propose(inputs: Inputs) -> Proposed[RulingChange]:
        store.refuse_category_edit(conn, transaction_id)
        others = _without_category(inputs, transaction_id)
        if len(others) == len(inputs.rulings):
            raise store.NoRuling(transaction_id)
        return Proposed(
            dataclasses.replace(inputs, rulings=others),
            lambda session: store.clear_category_ruling(conn, transaction_id, session=session),
            no_check,
        )

    return change(conn, propose, today=today)
