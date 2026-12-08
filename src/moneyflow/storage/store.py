"""One storage API over Postgres and MongoDB: the URL scheme (or the connection type) picks the backend."""

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from types import ModuleType

import psycopg

from moneyflow.core.model import Inputs, Ledger, PlanLine
from moneyflow.core.names import NameChange
from moneyflow.core.reports import MonthSummary
from moneyflow.storage import db, mongo
from moneyflow.storage.db import Counts, ImportCollision

__all__ = ["Connection", "Counts", "ImportCollision"]

Connection = psycopg.Connection | mongo.MongoStore

_POSTGRES = frozenset({"postgresql", "postgres"})
_MONGO = frozenset({"mongodb", "mongodb+srv"})


def _backend(url: str) -> ModuleType:
    scheme, separator, _ = url.partition("://")
    if scheme in _POSTGRES and separator:
        return db
    if scheme in _MONGO and separator:
        return mongo
    raise ValueError(f"unsupported storage scheme {scheme if separator else ''!r}")


def _module(conn: object) -> ModuleType:
    return mongo if isinstance(conn, mongo.MongoStore) else db


def connect(url: str):
    return _backend(url).connect(url)


def migrate(url: str) -> None:
    _backend(url).migrate(url)


def save_ledger(conn, ledger: Ledger, *, summaries: Iterable[MonthSummary], built_for: date) -> None:
    _module(conn).save_ledger(conn, ledger, summaries=summaries, built_for=built_for)


def load_ledger(conn) -> Ledger:
    return _module(conn).load_ledger(conn)


def counts(conn) -> dict[str, int]:
    """Row counts per collection; MongoDB only."""
    if not isinstance(conn, mongo.MongoStore):
        raise TypeError("counts needs a MongoDB store")
    return mongo.counts(conn)


def load_inputs(conn, *, today: date) -> Inputs:
    return _module(conn).load_inputs(conn, today=today)


def load_category_colours(conn) -> dict[str, str]:
    return _module(conn).load_category_colours(conn)


def load_category_names(conn) -> frozenset[str]:
    return _module(conn).load_category_names(conn)


def set_category_colour(conn, name: str, colour: str) -> None:
    return _module(conn).set_category_colour(conn, name, colour)


def set_plan_amount(conn, month: str, category: str, subcategory: str, currency: str, amount: Decimal) -> PlanLine:
    return _module(conn).set_plan_amount(conn, month, category, subcategory, currency, amount)


def load_plan_lines(conn) -> tuple[PlanLine, ...]:
    return _module(conn).load_plan_lines(conn)


def find_transactions(conn, **kw) -> list[dict]:
    """Facts joined to ledger entries, newest first; see `db.find_transactions`, the keyword arguments are the same."""
    return _module(conn).find_transactions(conn, **kw)


def stale_transaction_ids(conn, source_ids: Iterable[str]) -> list[str]:
    return _module(conn).stale_transaction_ids(conn, source_ids)


def replace_imported(conn, **incoming) -> dict[str, Counts]:
    """The importer's one write: see `db.replace_imported`; the keyword arguments are the same."""
    return _module(conn).replace_imported(conn, **incoming)


def _need_mongo(conn) -> None:
    if not isinstance(conn, mongo.MongoStore):
        raise NotImplementedError("category edits need MongoDB")


def add_category(conn, name: str) -> None:
    _need_mongo(conn)
    return mongo.add_category(conn, name)


def rename_category(conn, old: str, new: str) -> None:
    _need_mongo(conn)
    return mongo.rename_category(conn, old, new)


def remove_category(conn, name: str) -> None:
    _need_mongo(conn)
    return mongo.remove_category(conn, name)


def add_subcategory(conn, category: str, name: str) -> None:
    _need_mongo(conn)
    return mongo.add_subcategory(conn, category, name)


def rename_subcategory(conn, category: str, old: str, new: str) -> None:
    _need_mongo(conn)
    return mongo.rename_subcategory(conn, category, old, new)


def remove_subcategory(conn, category: str, name: str) -> None:
    _need_mongo(conn)
    return mongo.remove_subcategory(conn, category, name)


def load_subcategories(conn) -> tuple[tuple[str, str, datetime], ...]:
    return _module(conn).load_subcategories(conn)


def load_name_changes(conn) -> tuple[NameChange, ...]:
    return _module(conn).load_name_changes(conn)
