"""The rows that wait for a ruling, as the Transactions page lists them, and the JSON shape of one row."""

from dataclasses import asdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import BaseModel, PlainSerializer

from moneyflow.services import screens
from moneyflow.storage import store

_CENTS = Decimal("0.01")


def _money(amount: Decimal) -> str:
    return str(amount.quantize(_CENTS, rounding=ROUND_HALF_UP))


Money = Annotated[Decimal, PlainSerializer(_money, return_type=str)]


class TxRow(BaseModel):
    transaction_id: str
    part: int
    date: date
    description: str
    account: str
    category: str | None
    subcategory: str | None
    amount: Money
    currency: str
    amount_uah: Money | None
    mcc: str | None
    editable: bool
    ruled: bool
    salary: bool


def to_review(conn: store.Connection, *, today: date) -> dict:
    """`{"to_review_count": int, "rows": [...]}`, the rows of every listed month."""
    meta = screens.meta(conn, today=today)
    rows = [
        TxRow.model_validate(asdict(row)).model_dump(mode="json")
        for month in meta.months
        for row in screens.transactions(
            conn, today=today, month=month, view="ALL", category=None, text=None).to_review
    ]
    return {"to_review_count": meta.to_review_count, "rows": rows}
