"""What every kind of entry shares: the shape of a kind, its refusal and the small checks of fields."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from moneyflow.core.cycles import parse_day
from moneyflow.core.model import FxRate, Inputs, StoredDocument
from moneyflow.core.names import NoSuchName
from moneyflow.storage import store

Documents = tuple[StoredDocument, ...]
_MONEY = re.compile(r"[0-9]{1,12}(\.[0-9]{1,2})?")  # 12 digits before the point, as in the app
_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
_NOT_EMPTY = ("key", "description", "id", "name")


class EntryRefused(ValueError):
    """An entry or a change of it that is not accepted."""


def refuse_unmoved(conn: store.Connection) -> None:
    """Until the move the files are the source, and an import would put back what was changed here."""
    if store.files_moved_at(conn) is None:
        raise EntryRefused("the account fields are not moved yet, run python -m tools.move_files first")


def _anything(before: Documents, after: Documents, inputs: Inputs, conn: store.Connection) -> None:
    """For a kind that leaves every refusal of a change to the build and the store."""


def no_rate(inputs: Inputs) -> FxRate | None:
    """For a change that brings no rate with it."""
    return None


def _no_rate_needed(
    raw: object, conn: store.Connection, fetch: Callable[[str], bytes]
) -> Callable[[Inputs], FxRate | None]:
    return no_rate


@dataclass(frozen=True)
class Kind:
    parse: Callable[[object, datetime, Inputs, store.Connection], tuple[str, Documents]]  # JSON -> key, documents
    wanted: Callable[[str | None], Sequence[tuple[str, dict]]]  # filters for one key, or for all with None
    entries: Callable[[Documents], dict[str, dict]]  # stored documents -> entry as JSON, by key
    guard: Callable[[Documents, Documents, Inputs, store.Connection], None] = _anything  # refuses set, remove or undo
    # called before the change of a set: reads what rate the entry needs and returns the one to save with it
    rate: Callable[
        [object, store.Connection, Callable[[str], bytes]], Callable[[Inputs], FxRate | None]
    ] = _no_rate_needed


def fields(raw: object, table: dict[str, tuple[type, bool]], where: str = "") -> dict:
    """Every field of `table` (name -> type, required), None for an absent optional one.

    `where` goes before each name in a refusal, "parts 2 " for the second part of a split.
    """
    if not isinstance(raw, dict):
        raise EntryRefused(f"{where or 'the entry '}is not a JSON object")
    unknown = sorted(set(raw) - set(table))
    if unknown:
        raise EntryRefused(f"unknown field: {', '.join(where + name for name in unknown)}")
    for name, (expected, required) in table.items():
        _check_value(name, raw.get(name), expected, required, where)
    return {name: raw.get(name) for name in table}


def _check_value(name: str, value: object, expected: type, required: bool, where: str) -> None:
    if value is None:
        if required:
            raise EntryRefused(f"missing field: {where}{name}")
    elif type(value) is not expected:
        raise EntryRefused(f"wrong type of field: {where}{name}")
    elif value == "" and name in _NOT_EMPTY:
        raise bad(where + name)


def bad(field: str) -> EntryRefused:
    return EntryRefused(f"bad value of field: {field}")


def day(value: str, field: str) -> str:
    if parse_day(value) is None:
        raise bad(field)
    return value


def month(value: str, field: str) -> str:
    if not _MONTH.fullmatch(value):
        raise bad(field)
    return value


def money(value: str, field: str, *, zero: bool = False) -> str:
    """An amount with at most 2 decimals, positive unless `zero` is allowed, kept as it was written."""
    if not _MONEY.fullmatch(value) or not (zero or Decimal(value)):
        raise bad(field)
    return value


def stored_amount(value) -> str | None:
    """A stored amount as text."""
    return None if value is None else f"{value.to_decimal():.2f}"


def operator_ruling(ruling_id: str, transaction_id: str, kind: str, payload: dict, now: datetime) -> StoredDocument:
    return store.to_document("rulings", {
        "id": ruling_id, "transaction_id": transaction_id, "kind": kind, "payload": payload,
        "created_by": "operator", "created_at": now,
    })


def names(conn: store.Connection, category: str, subcategory: str | None, where: str = "") -> None:
    """The app's own check of a category and subcategory."""
    try:
        store.refuse_unknown_names(conn, category, subcategory)
    except NoSuchName as missing:
        raise EntryRefused(f"unknown {where}{missing.kind}") from missing
