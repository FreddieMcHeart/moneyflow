"""What every kind of entry shares: the shape of a kind, its refusal and the small checks of fields."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from moneyflow.core.cycles import parse_day
from moneyflow.core.model import Inputs, StoredDocument
from moneyflow.core.names import NoSuchName
from moneyflow.storage import store

Documents = tuple[StoredDocument, ...]
_MONEY = re.compile(r"[0-9]+(\.[0-9]{1,2})?")


class EntryRefused(ValueError):
    """An entry or a change of it that is not accepted."""


def _anything(before: Documents, after: Documents, inputs: Inputs) -> None:
    """For a kind that leaves every refusal of a change to the build and the store."""


@dataclass(frozen=True)
class Kind:
    parse: Callable[[object, datetime, Inputs, store.Connection], tuple[str, Documents]]  # JSON -> key, documents
    wanted: Callable[[str | None], Sequence[tuple[str, dict]]]  # filters for one key, or for all with None
    entries: Callable[[Documents], dict[str, dict]]  # stored documents -> entry as JSON, by key
    guard: Callable[[Documents, Documents, Inputs], None] = _anything  # refuses a change: set, remove or undo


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
        value = raw.get(name)
        if value is None and required:
            raise EntryRefused(f"missing field: {where}{name}")
        if value is not None and type(value) is not expected:
            raise EntryRefused(f"wrong type of field: {where}{name}")
    return {name: raw.get(name) for name in table}


def bad(field: str) -> EntryRefused:
    return EntryRefused(f"bad value of field: {field}")


def day(value: str, field: str) -> str:
    if parse_day(value) is None:
        raise bad(field)
    return value


def money(value: str, field: str, *, zero: bool = False) -> str:
    """An amount with at most 2 decimals, positive unless `zero` is allowed, kept as it was written."""
    if not _MONEY.fullmatch(value) or not (zero or Decimal(value)):
        raise bad(field)
    return value


def names(conn: store.Connection, category: str, subcategory: str | None, where: str = "") -> None:
    """The app's own check of a category and subcategory."""
    try:
        store.refuse_unknown_names(conn, category, subcategory)
    except NoSuchName as missing:
        raise EntryRefused(f"unknown {where}{missing.kind}") from missing
