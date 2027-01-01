"""The two answers of a person to a held transfer, with no second side or waiting for rows: spending, or not counted."""

from collections.abc import Callable
from datetime import date, datetime

from moneyflow.services.bank_import import Options, import_rows
from moneyflow.storage import store

_REASON = "cross-owner-unpaired"  # what --exclude of the command says for such a row


def count_as_spending(
    conn: store.Connection, transaction_id: str, category: str, subcategory: str | None, *, today: date,
    now: Callable[[], datetime], fetch: Callable[[str], bytes],
) -> None:
    """Save the held row as spending in this category."""
    options = Options(white_cards={transaction_id: (category, subcategory)}, replace=True)
    new = {"category": category, "subcategory": subcategory}
    _save(conn, transaction_id, options, new, today=today, now=now, fetch=fetch)


def leave_out(
    conn: store.Connection, transaction_id: str, note: str, *, today: date, now: Callable[[], datetime],
    fetch: Callable[[str], bytes],
) -> None:
    """Save the held row out of every total, with the words of the person."""
    options = Options(exclude={transaction_id: _REASON}, note=note, replace=True)
    _save(conn, transaction_id, options, note, today=today, now=now, fetch=fetch)


def _save(
    conn: store.Connection, transaction_id: str, options: Options, new: object, *, today: date,
    now: Callable[[], datetime], fetch: Callable[[str], bytes],
) -> None:
    """The row and its answer in one change, which also takes the row out of `held`."""
    row = store.find_held(conn, transaction_id, now=now())

    def take(session) -> None:  # a load may have started since: the time is asked again
        store.take_from_held(conn, transaction_id, new, now=now(), session=session)

    # always: the command may have saved the same answer already, and the row must still leave `held`
    import_rows(conn, (row,), options, today=today, fetch=fetch, guard=take, always=True)
