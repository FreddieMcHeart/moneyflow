"""Cash edits: the operator corrects Cash in hand, as spending, income or a correction."""

from datetime import date
from decimal import Decimal

from moneyflow.core import credit
from moneyflow.core.kinds import debt, investment
from moneyflow.core.minted import add_minted
from moneyflow.core.model import Account, BuildRefused, CashEdit, Inputs, Ruling, Transaction

INCOME = "Income"
NOT_SPENDING = frozenset({INCOME, debt.CATEGORY, investment.CATEGORY, credit.CATEGORY})


def _mint(edit: CashEdit, cash: Account | None) -> tuple[Transaction, Ruling]:
    if cash is None:
        raise BuildRefused(f"cash edit {edit.id}: no cash account", None, refusal="no_cash_account")
    minted_id = f"cash-edit:{edit.id}"
    direction = "income" if edit.kind == "income" else "expense"
    transaction = Transaction(
        id=minted_id, account_id=cash.id, date=edit.date, time=edit.time, amount=abs(edit.difference),
        currency=cash.currency, direction=direction, mcc=None, description="Cash edit", comment="", source="manual",
    )
    payload = {"category": edit.category, "subcategory": edit.subcategory, "note": None}
    return transaction, Ruling(minted_id, minted_id, "category", payload, "operator")


def expand(inputs: Inputs) -> Inputs:
    """The inputs with one manual transaction and one ruling added per spending or income edit."""
    cash = next((a for a in inputs.accounts if a.kind == "cash"), None)
    edits = (e for e in inputs.cash_edits if e.kind != "correction")
    return add_minted(inputs, edits, "cash edit", "cash-edit", lambda e: _mint(e, cash))


def corrections(edits: tuple[CashEdit, ...], start: date, end: date) -> Decimal:
    """The sum of the corrections dated from `start` to `end`, both included."""
    return sum((e.difference for e in edits if e.kind == "correction" and start <= e.date <= end), Decimal(0))
