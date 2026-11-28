"""MongoDB storage: connection, migration, ledger write and read."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from bson.decimal128 import Decimal128
from pymongo import ASCENDING, MongoClient
from pymongo.client_session import ClientSession
from pymongo.database import Database
from pymongo.uri_parser import parse_uri

from moneyflow.core.model import Ledger, LedgerEntry
from moneyflow.core.reports import MonthSummary
from moneyflow.storage.mongo_checks import StoreRefused, check_ledger

COLLECTIONS = (
    "plan_lines", "fx_rates", "month_summaries", "ledger_entries", "rulings", "rules", "categories", "people",
    "transactions", "accounts", "owners",
)
_INDEXES = (
    ("plan_lines", ("budget_month", "category", "subcategory", "currency"), "plan_lines_key", True),
    ("accounts", ("owner",), "accounts_owner_idx", False),
    ("transactions", ("account_id",), "transactions_account_id_idx", False),
    ("rulings", ("transaction_id",), "rulings_transaction_id_idx", False),
    ("ledger_entries", ("account_id",), "ledger_entries_account_id_idx", False),
    ("ledger_entries", ("category",), "ledger_entries_category_idx", False),
    ("plan_lines", ("category",), "plan_lines_category_idx", False),
    ("transactions", ("date",), "transactions_date_idx", False),
)
_CENT = Decimal("0.01")
_ENTRY_MONEY = ("amount", "amount_uah")
_SUMMARY_MONEY = ("income", "total_actual", "cash_in_hand")
_MAX_DIGITS = 14  # numeric(14,2) in Postgres


@dataclass(frozen=True)
class MongoStore:
    client: MongoClient
    db: Database


@contextmanager
def connect(url: str) -> Iterator[MongoStore]:
    """A store on the database named in the URL; the client is closed on exit."""
    name = parse_uri(url)["database"]
    if not name:
        raise ValueError("mongodb URL has no database name")
    client: MongoClient = MongoClient(url, tz_aware=False)
    try:
        yield MongoStore(client, client[name])
    finally:
        client.close()


def migrate(url: str) -> None:
    """Create every index; running it again changes nothing."""
    with connect(url) as store:
        for collection, fields, name, unique in _INDEXES:
            store.db[collection].create_index([(f, ASCENDING) for f in fields], name=name, unique=unique)


def _cents(value: Decimal | None) -> Decimal | None:
    """Two decimals, half away from zero, refused past numeric(14,2): what Postgres stores."""
    if value is None:
        return None
    try:
        cents = value.quantize(_CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise StoreRefused("numeric_overflow") from None
    if len(cents.as_tuple().digits) > _MAX_DIGITS:
        raise StoreRefused("numeric_overflow")
    return cents


def _money(value: Decimal | None) -> Decimal128 | None:
    cents = _cents(value)
    return None if cents is None else Decimal128(cents)


def _rounded(doc: dict, fields: tuple[str, ...]) -> dict:
    """The document with its money fields at column scale, so the checks see what Postgres would store."""
    return doc | {f: _cents(doc[f]) for f in fields}


def _rate(value: Decimal | None) -> Decimal128 | None:
    return None if value is None else Decimal128(value)


def _day(value: date | None) -> datetime | None:
    return None if value is None else datetime(value.year, value.month, value.day)


def _decimal(value: Decimal128 | None) -> Decimal | None:
    return None if value is None else value.to_decimal()


def _date(value: datetime | None) -> date | None:
    return None if value is None else value.date()


def _instant(value: datetime | None) -> datetime | None:
    """A naive UTC datetime: an aware one is converted, a naive one is taken as UTC already (db._naive_utc)."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


# Column order per input collection (the table's columns), with the codec of each column that needs one.
_INPUT_COLUMNS: dict[str, tuple[tuple[str, str | None], ...]] = {
    "owners": (("id", None), ("display", None), ("counterparty_strings", None), ("budget", None)),
    "accounts": (
        ("id", None), ("name", None), ("currency", None), ("owner", None), ("role", None), ("include", None),
        ("cash_from", "day"), ("fx_income_floor_step", "money"), ("cash_opening", "money"),
    ),
    "transactions": (
        ("id", None), ("account_id", None), ("date", "day"), ("time", "instant"), ("amount", "money"),
        ("currency", None), ("direction", None), ("mcc", None), ("description", None), ("comment", None),
        ("source", None),
    ),
    "rules": (
        ("id", None), ("kind", None), ("priority", None), ("ordinal", None), ("match", None), ("result", None),
        ("active", None), ("note", None), ("created_by", None), ("created_at", "instant"),
    ),
    "rulings": (
        ("id", None), ("transaction_id", None), ("kind", None), ("payload", None), ("created_by", None),
        ("created_at", "instant"),
    ),
    "categories": (("name", None), ("created_by", None)),
    "people": (("id", None), ("display", None), ("opening_balance", "money"), ("note", None)),
    "fx_rates": (
        ("id", None), ("date", "day"), ("rate", "rate"), ("kind", None), ("method", None), ("source_ids", None),
        ("observed_at", "instant"), ("note", None),
    ),
    "plan_lines": (
        ("id", None), ("budget_month", None), ("category", None), ("subcategory", None), ("currency", None),
        ("amount", "money"), ("source", None), ("handed_over", None),
    ),
}
_ENCODE = {
    "money": _money, "rate": _rate, "day": _day, "instant": _instant,
}
_DECODE = {"money": _decimal, "rate": _decimal, "day": _date, "instant": lambda v: v}


def _primary_key(collection: str) -> str:
    return "name" if collection == "categories" else "id"


def _to_document(collection: str, row: dict) -> dict:
    """The stored document of one input row: _id is the primary key, the key field stays, codecs per column.

    A column the row does not carry is not written.
    """
    doc: dict = {"_id": row[_primary_key(collection)]}
    for name, codec in _INPUT_COLUMNS[collection]:
        if name in row:
            doc[name] = row[name] if codec is None else _ENCODE[codec](row[name])
    return doc


def _from_document(collection: str, doc: dict) -> dict:
    """The row of one stored input document: every column of the table, None where the document has none."""
    return {
        name: doc.get(name) if codec is None else _DECODE[codec](doc.get(name))
        for name, codec in _INPUT_COLUMNS[collection]
    }


def _entry_doc(e: LedgerEntry) -> dict:
    return {
        "_id": f"{e.transaction_id}|{e.part}", "transaction_id": e.transaction_id, "part": e.part, "date": e.date,
        "account_id": e.account_id, "category": e.category, "subcategory": e.subcategory or "", "amount": e.amount,
        "currency": e.currency, "status": e.status, "reason": e.reason, "decided_by": e.decided_by,
        "direction": e.direction, "via": e.via, "budget_month": e.budget_month, "amount_uah": e.amount_uah,
        "rate": e.rate, "rate_kind": e.rate_kind,
    }


def _summary_docs(s: MonthSummary, built_for: date) -> list[dict]:
    return [
        {
            "_id": f"{s.budget_month}|{currency}", "budget_month": s.budget_month, "currency": currency,
            "income": s.income.get(currency, Decimal(0)), "total_actual": s.total_actual.get(currency, Decimal(0)),
            "cycle_start": s.cycle_start, "cycle_end": s.cycle_end, "cycle_open": s.cycle_open,
            "days_total": s.days_total, "days_left": s.days_left, "cash_in_hand": s.cash_in_hand,
            "built_for": built_for,
        }
        for currency in sorted(set(s.income) | set(s.total_actual))
    ]


def _encode_entry(doc: dict) -> dict:
    return doc | {
        "date": _day(doc["date"]), "amount": _money(doc["amount"]), "amount_uah": _money(doc["amount_uah"]),
        "rate": _rate(doc["rate"]),
    }


def _encode_summary(doc: dict) -> dict:
    return doc | {
        "income": _money(doc["income"]), "total_actual": _money(doc["total_actual"]),
        "cash_in_hand": _money(doc["cash_in_hand"]), "cycle_start": _day(doc["cycle_start"]),
        "cycle_end": _day(doc["cycle_end"]), "built_for": _day(doc["built_for"]),
    }


def _references(store: MongoStore, session: ClientSession) -> dict[str, set[str]]:
    def ids(collection: str, field: str) -> set[str]:
        return {d[field] for d in store.db[collection].find({}, {field: 1}, session=session)}

    return {
        "transaction_ids": ids("transactions", "_id"),
        "account_ids": ids("accounts", "_id"),
        "categories": ids("categories", "name"),
    }


def save_ledger(
    store: MongoStore, ledger: Ledger, *, summaries: Iterable[MonthSummary], built_for: date
) -> None:
    """Replace the stored ledger and its month summaries in one transaction, as `db.save_ledger` does.

    The Postgres constraints are checked first (`check_ledger`); a refusal aborts the transaction and the old
    ledger stays.
    """
    entries = [_rounded(_entry_doc(e), _ENTRY_MONEY) for e in ledger]
    rows = [_rounded(doc, _SUMMARY_MONEY) for s in summaries for doc in _summary_docs(s, built_for)]
    with store.client.start_session() as session, session.start_transaction():
        check_ledger(entries, rows, **_references(store, session))
        encoded = {
            "ledger_entries": [_encode_entry(d) for d in entries],
            "month_summaries": [_encode_summary(d) for d in rows],
        }
        for collection, docs in encoded.items():
            store.db[collection].delete_many({}, session=session)
            if docs:
                store.db[collection].insert_many(docs, session=session)


def _entry(d: dict) -> LedgerEntry:
    return LedgerEntry(
        d["transaction_id"], d["part"], _date(d["date"]), d["account_id"], d["category"], d["subcategory"] or None,
        _decimal(d["amount"]), d["currency"], d["status"], d["reason"], d["decided_by"], d["direction"], d["via"],
        d["budget_month"], _decimal(d["amount_uah"]), _decimal(d["rate"]), d["rate_kind"],
    )


def load_ledger(store: MongoStore) -> Ledger:
    """Every stored entry, sorted by binary (transaction_id, part).

    Row order is not a contract shared with Postgres, which orders by its database collation (for ids B1, a1, a_2, A2
    it gives a1, a_2, A2, B1). No production caller depends on it: the reports sort or sum, and parity compares by id.
    """
    docs = store.db.ledger_entries.find().sort([("transaction_id", ASCENDING), ("part", ASCENDING)])
    return tuple(_entry(d) for d in docs)


def counts(store: MongoStore) -> dict[str, int]:
    return {name: store.db[name].count_documents({}) for name in COLLECTIONS}
