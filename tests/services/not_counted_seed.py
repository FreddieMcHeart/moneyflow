"""One January 2026 cycle with a row of every kind the "not counted" table names (MF-48/T1). Mock data only.

salary anchors the cycle, t1 is unresolved, t2 is a rule's row, t3 is excluded by another ruling, t4 has an import
ruling, t5 has an operator category ruling, inc1 is income on a card, m1 is a manual row, t7 is on an account that
is not included.
"""

import dataclasses
from datetime import datetime

from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import TODAY, account, attribute_ruling, owner, rule, ruling, tx
from tests.store_rows import insert_row, read_rows

MARK = "exclude:operator:"


def plant_ruling(conn, ruling_id, transaction_id, kind, payload, created_by="operator"):
    insert_row(conn, "rulings", {
        "id": ruling_id, "transaction_id": transaction_id, "kind": kind, "payload": payload,
        "created_by": created_by, "created_at": datetime(2026, 1, 1)})


def seed(conn):
    store.replace_imported(
        conn, owners=(owner(),),
        accounts=(account("acc1"), account("inc", role="income"), account("off", include=False)),
        transactions=(
            tx("salary", account_id="inc", direction="income", amount="500.00", day=5),
            tx("t1", amount="11.00", day=6, description="mystery"),
            tx("t2", amount="22.00", day=7, description="cafe latte"),
            tx("t3", amount="33.00", day=8, description="held"),
            tx("t4", amount="44.00", day=9, description="old ruled"),
            tx("t5", amount="55.00", day=10, description="app ruled"),
            tx("inc1", amount="66.00", day=11, description="a gift", direction="income"),
            tx("m1", amount="77.00", day=12, description="cafe by hand", source="manual"),
            tx("t7", account_id="off", amount="88.00", day=13, description="elsewhere")),
        rules=(dataclasses.replace(rule("r1", 10, 0, "food", "cafe", description_contains="cafe"), created_by="import"),),
        rulings=tuple(dataclasses.replace(r, created_by="import") for r in (
            attribute_ruling("salary", "2026-01"), ruling("override:t4", "t4", "food"))),
        categories=("food", "misc"), fx_rates=(), category_colours={})
    plant_ruling(conn, "category:t5", "t5", "category", {"category": "misc", "subcategory": None, "note": None})
    plant_ruling(conn, "x3", "t3", "exclude", {"reason": "hold", "note": None})
    rebuild(conn, today=TODAY)


def documents(conn, *collections):
    return {c: sorted(conn.db[c].find(), key=lambda d: str(d["_id"])) for c in collections}


def written(conn):
    """What a refusal must leave as it was."""
    return documents(conn, "rulings", "ruling_changes", "ledger_entries")


def marks(conn):
    return [r for r in read_rows(conn, "rulings") if r["id"].startswith(MARK)]


def entry_of(conn, transaction_id):
    [found] = [e for e in store.load_ledger(conn) if e.transaction_id == transaction_id]
    return found
