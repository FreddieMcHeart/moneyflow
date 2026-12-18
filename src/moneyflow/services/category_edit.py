"""Edit one transaction's category from the app: check in memory, write, rebuild (MF-31/T1).

The service calls the build through the module (`from moneyflow.core import build as core_build`; `core_build.build(...)`)
so that a test can patch `moneyflow.core.build.build` and reach it.
"""

import dataclasses
from datetime import date

from moneyflow.core import build as core_build
from moneyflow.core.model import Ruling, RulingChange
from moneyflow.services import rebuild
from moneyflow.storage import store


def _check(
    conn: store.Connection, transaction_id: str, proposed: tuple[str, str | None] | None, *, today: date
) -> None:
    """Refuse in the spec's order: no such transaction, not categorizable, unknown name, no ruling to clear, build."""
    store.refuse_category_edit(conn, transaction_id)
    if proposed is not None:
        store.refuse_unknown_names(conn, *proposed)
    inputs = store.load_inputs(conn, today=today)
    others = tuple(r for r in inputs.rulings if not (r.transaction_id == transaction_id and r.kind == "category"))
    if proposed is None:
        if len(others) == len(inputs.rulings):
            raise store.NoRuling(transaction_id)
        rulings = others
    else:
        category, subcategory = proposed
        payload = {"category": category, "subcategory": subcategory, "note": None}
        rulings = (*others, Ruling(f"category:{transaction_id}", transaction_id, "category", payload, "operator"))
    core_build.build(dataclasses.replace(inputs, rulings=rulings))


def set_category(
    conn: store.Connection, transaction_id: str, category: str, subcategory: str | None, *, today: date
) -> RulingChange:
    _check(conn, transaction_id, (category, subcategory), today=today)
    change = store.set_category_ruling(conn, transaction_id, category, subcategory)
    rebuild.rebuild(conn, today=today)
    return change


def clear_category(conn: store.Connection, transaction_id: str, *, today: date) -> RulingChange:
    _check(conn, transaction_id, None, today=today)
    change = store.clear_category_ruling(conn, transaction_id)
    rebuild.rebuild(conn, today=today)
    return change
