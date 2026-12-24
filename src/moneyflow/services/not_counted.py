"""Leave one transaction out of the numbers, and count it again (MF-48/T1)."""

from datetime import date

from moneyflow.core.model import RulingChange
from moneyflow.storage import store


def leave_out(conn: store.Connection, transaction_id: str, note: str, *, today: date) -> RulingChange:
    return None  # type: ignore[return-value]  # stub


def count_again(conn: store.Connection, transaction_id: str, *, today: date) -> RulingChange:
    return None  # type: ignore[return-value]  # stub
