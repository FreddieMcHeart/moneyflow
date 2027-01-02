"""Record and undo a cash edit, each as one change."""

import dataclasses
import datetime as dt
import uuid
from decimal import Decimal

from pymongo.client_session import ClientSession

from moneyflow.core import names
from moneyflow.core.cash_edits import INCOME, NOT_SPENDING
from moneyflow.core.model import BuildRefused, CashEdit, CodedRefusal, Inputs
from moneyflow.services import transfers
from moneyflow.services.change import Proposed, change, no_check
from moneyflow.services.transfers import plain_refusals
from moneyflow.storage import store


class NoSuchCashEdit(Exception):
    pass


class BadRequest(CodedRefusal, ValueError):
    """A request the service refuses before any build: the message is the 400 detail."""


class Stale(Exception):
    """The app's number is no longer the one the page showed: the message is the 409 detail."""

    code = "cash_moved"

    def __init__(self, now: str) -> None:
        super().__init__(f"cash in hand is now {now}")
        self.params = {"now": now}


def _difference(conn: store.Connection, counted: Decimal, expected: Decimal, kind: str, today: dt.date) -> Decimal:
    current = transfers.cash_in_hand(conn, today=today)
    if current is None:
        raise BuildRefused("no cash account to edit", None, refusal="no_cash_account")
    if expected != current:
        raise Stale(f"{current:.2f}")
    difference = counted - current
    if difference == 0:
        raise BadRequest("no difference to save", "cash_no_difference")
    if kind == "spending" and difference > 0:
        raise BadRequest("spending needs less cash than the app shows", "cash_spending_needs_less")
    if kind == "income" and difference < 0:
        raise BadRequest("income needs more cash than the app shows", "cash_income_needs_more")
    return difference


def _spending_category(conn: store.Connection, category: str | None, subcategory: str | None) -> str:
    """The category of a spending, known by the same rule as a transaction category edit."""
    if category is None:
        raise BadRequest("spending needs a category", "cash_needs_category")
    if category in NOT_SPENDING:
        raise BadRequest(f"{category} can't be used for cash spending", "cash_bad_category", name=category)
    try:
        store.refuse_unknown_names(conn, category, subcategory)
    except names.NoSuchName as exc:
        name = category if exc.kind == "category" else subcategory
        raise BadRequest(f"unknown {exc.kind} {name}", f"cash_unknown_{exc.kind}", name=name) from exc
    return category


def _category(
    conn: store.Connection, inputs: Inputs, kind: str, category: str | None, subcategory: str | None
) -> str | None:
    """The category to store for this kind of edit."""
    if kind == "spending":
        return _spending_category(conn, category, subcategory)
    if category is not None or subcategory is not None:
        raise BadRequest(f"{kind} takes no category", "bad_request")
    if kind == "correction":
        return None
    if INCOME not in inputs.categories:
        raise BuildRefused(f"no category {INCOME}", None)
    return INCOME


def record(
    conn: store.Connection, *, counted: Decimal, expected: Decimal, kind: str, category: str | None,
    subcategory: str | None, today: dt.date, now: dt.datetime,
) -> CashEdit:
    edit_id = uuid.uuid4().hex
    now = now.replace(microsecond=now.microsecond // 1000 * 1000)  # the store keeps milliseconds

    def propose(inputs: Inputs) -> Proposed[CashEdit]:
        # computed again on every try: another edit may have moved the number the page showed
        difference = _difference(conn, counted, expected, kind, today)
        edit = CashEdit(
            id=edit_id, date=today, time=dt.datetime.combine(today, now.time()),
            kind=kind,  # type: ignore[arg-type]
            difference=difference, counted=counted, category=_category(conn, inputs, kind, category, subcategory),
            subcategory=subcategory, created_at=now,
        )

        def write(session: ClientSession) -> CashEdit:
            store.insert_cash_edit(conn, edit, session=session)
            return edit

        return Proposed(dataclasses.replace(inputs, cash_edits=(*inputs.cash_edits, edit)), write, no_check)

    with plain_refusals():
        return change(conn, propose, today=today)


def undo(conn: store.Connection, edit_id: str, *, today: dt.date) -> None:
    def propose(inputs: Inputs) -> Proposed[None]:
        others = tuple(e for e in inputs.cash_edits if e.id != edit_id)
        if len(others) == len(inputs.cash_edits):
            raise NoSuchCashEdit(edit_id)
        return Proposed(
            dataclasses.replace(inputs, cash_edits=others),
            lambda session: store.delete_cash_edit(conn, edit_id, session=session),
            no_check,
        )

    with plain_refusals():
        change(conn, propose, today=today)


def listing(conn: store.Connection, *, today: dt.date) -> list[CashEdit]:
    """Every stored edit by (created_at, id), the latest first."""
    edits = store.load_cash_edits(conn)
    return sorted(edits, key=lambda e: (e.created_at, e.id), reverse=True)
