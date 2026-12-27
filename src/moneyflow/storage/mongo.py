"""MongoDB storage: connection, migration, ledger write and read."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import cache
from typing import NamedTuple

from bson import ObjectId
from bson.decimal128 import Decimal128
from pymongo import ASCENDING, MongoClient, ReturnDocument
from pymongo.client_session import ClientSession
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.uri_parser import parse_uri

from moneyflow.core.model import (
    Account, BalanceRate, BankBalance, BuildRefused, CashEdit, EntryChange, FxRate, Inputs, Ledger, LedgerEntry, Owner,
    PlanLine, Rule, Ruling, RulingChange, StoredDocument, Transaction, Transfer,
)
from moneyflow.core.cash_edits import INCOME
from moneyflow.core.cycles import Cycle, parse_day
from moneyflow.core.kinds import debt, investment
from moneyflow.core.kinds.exclude import NOT_COUNTED, OPERATOR_MARK
from moneyflow.core.names import FIXED_CATEGORIES, InUse, NameChange, NamedInCode, NameTaken, NoSuchName
from moneyflow.core.screens import Cells, MarkedRow, StoredRow, category_flags
from moneyflow.core.totals import AccountTotal, TotalCell, cell_order
from moneyflow.storage.gcloud_token import GcloudToken, SignInFailed
from moneyflow.storage.marks import refuse_not_live
from moneyflow.storage.mongo_checks import (
    INPUT_COLLECTIONS, StoreRefused, check_balances, check_change, check_entry_change, check_inputs,
    check_ruling_change,
)

COLLECTIONS = (
    "plan_lines", "fx_rates", "month_summaries", "ledger_entries", "rulings", "rules", "categories",
    "transactions", "accounts", "owners", "subcategories", "name_changes", "ruling_changes", "transfers",
    "balances", "balance_rates",
    "cash_edits", "entry_changes", "build_state", "month_totals", "account_totals", "changes",
)
_INDEXES = (
    ("plan_lines", ("budget_month", "category", "subcategory", "currency"), "plan_lines_key", True),
    ("accounts", ("owner",), "accounts_owner_idx", False),
    ("transactions", ("account_id",), "transactions_account_id_idx", False),
    ("rulings", ("transaction_id",), "rulings_transaction_id_idx", False),
    ("ledger_entries", ("account_id",), "ledger_entries_account_id_idx", False),
    ("ledger_entries", ("category",), "ledger_entries_category_idx", False),
    ("ledger_entries", ("status", "budget_month"), "ledger_entries_status_month_idx", False),
    ("ledger_entries", ("transaction_id",), "ledger_entries_transaction_id_idx", False),
    ("plan_lines", ("category",), "plan_lines_category_idx", False),
    ("transactions", ("date",), "transactions_date_idx", False),
    ("subcategories", ("category", "name"), "subcategories_key", True),
    ("transfers", ("date",), "transfers_date_idx", False),
    ("cash_edits", ("date",), "cash_edits_date_idx", False),
    ("transactions", ("source", "date"), "transactions_source_date_idx", False),
    ("fx_rates", ("kind",), "fx_rates_kind_idx", False),
)
# Sparse: a mark written without `seq` does not count; `_id` is the seq the loaders read.
_SEQ_COLLECTIONS = ("name_changes", "ruling_changes")
INDEX_NAMES = (
    *((collection, name) for collection, _, name, _ in _INDEXES),
    *((collection, f"{collection}_seq") for collection in _SEQ_COLLECTIONS),
)
# Firestore refuses the second page of a cursor inside a transaction (the first is 101 documents by default).
_ONE_PAGE = 100_000
_CENT = Decimal("0.01")
_MAX_DIGITS = 14  # money columns are numeric(14,2): 12 integer digits, 2 decimals


@dataclass(frozen=True)
class MongoStore:
    client: MongoClient
    db: Database
    who: str = "command line"


CLOUD_REFUSED = "the local app doesn't open a cloud database, use its address"


def _cloud_hosts(url: str) -> list[bool]:
    """For each host of the URL, whether it is a cloud database."""
    # cut as pymongo does it, urlsplit stops at a # of the password; not parse_uri: for mongodb+srv it asks DNS
    hosts = url.partition("://")[2].partition("?")[0].partition("/")[0].rpartition("@")[2].split(",")
    return [host.partition(":")[0].rstrip(".").lower().endswith(".firestore.goog") for host in hosts]


def is_cloud(url: str) -> bool:
    """Whether any host of the URL is a cloud database."""
    return any(_cloud_hosts(url))


def _sign_in(url: str) -> dict:
    """The client settings that sign in with gcloud, for an OIDC URL that names no environment of its own."""
    options = parse_uri(url)["options"]
    if options.get("authMechanism") != "MONGODB-OIDC" or "ENVIRONMENT" in options.get("authMechanismProperties", {}):
        return {}
    # pymongo checks the host only for a sign-in in the browser, so another host would get the token
    if not all(_cloud_hosts(url)) or not options.get("tls"):
        raise SignInFailed("the gcloud token goes only to a Firestore address with tls=true")
    return {"authMechanismProperties": {"OIDC_CALLBACK": GcloudToken()}}


@cache
def _client(url: str) -> MongoClient:
    return MongoClient(url, tz_aware=False, **_sign_in(url))


@contextmanager
def connect(url: str, who: str = "command line") -> Iterator[MongoStore]:
    """A store on the database named in the URL; `who` goes on the records of its changes.

    The client is shared by every call with this URL and is not closed on exit: a new one per request would
    mean a new TLS connection and sign-in each time.
    """
    name = parse_uri(url)["database"]
    if not name:
        raise ValueError("mongodb URL has no database name")
    client = _client(url)
    yield MongoStore(client, client[name], who)


def migrate(url: str) -> None:
    """Create every collection and index; running it again changes nothing."""
    with connect(url) as store:
        # The app's account on Firestore may not create a collection, so none is left to the first write.
        existing = set(store.db.list_collection_names())
        for collection in COLLECTIONS:
            if collection not in existing:
                store.db.create_collection(collection)
        for collection, fields, name, unique in _INDEXES:
            store.db[collection].create_index([(f, ASCENDING) for f in fields], name=name, unique=unique)
        for collection in _SEQ_COLLECTIONS:
            store.db[collection].create_index([("seq", ASCENDING)], name=f"{collection}_seq", unique=True, sparse=True)



class Counts(NamedTuple):
    """What one import did to one collection; `unchanged` is the incoming rows that needed no write."""

    inserted: int
    updated: int
    deleted: int
    unchanged: int


class ImportCollision(Exception):
    """An incoming import ruling reuses the id of a ruling the operator created."""

    def __init__(self, ruling_id: str) -> None:
        super().__init__(f"import ruling {ruling_id!r} collides with an operator ruling of the same id")
        self.ruling_id = ruling_id


class NoSuchTransaction(Exception):
    pass


class NotCategorizable(Exception):
    pass


class ImportedRuling(NotCategorizable):
    pass


class NoRuling(Exception):
    pass


class CannotLeaveOut(Exception):
    """The transaction cannot be marked as not counted; the text says why."""


class Counted(Exception):
    """There is no operator mark to undo."""


_TABLE_ORDER = ("owners", "accounts", "transactions", "rules", "rulings", "categories", "fx_rates", "plan_lines")

def _cents(value: Decimal | None) -> Decimal | None:
    """Two decimals, half away from zero, refused past 14 digits: the stored scale."""
    if value is None:
        return None
    try:
        cents = value.quantize(_CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise StoreRefused("numeric_overflow") from None
    if len(cents.as_tuple().digits) > _MAX_DIGITS:
        raise StoreRefused("numeric_overflow")
    # Decimal128 keeps a negative zero (-0.004 -> -0.00); a stored zero has no sign.
    return abs(cents) if cents.is_zero() else cents


def _money(value: Decimal | None) -> Decimal128 | None:
    cents = _cents(value)
    return None if cents is None else Decimal128(cents)


def _rounded(doc: dict, fields: tuple[str, ...]) -> dict:
    """The document with its money fields at column scale, so the checks see the stored values."""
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
    """A naive UTC datetime: an aware one is converted, a naive one is taken as UTC already."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


# Column order per input collection (the table's columns), with the codec of each column that needs one.
_INPUT_COLUMNS: dict[str, tuple[tuple[str, str | None], ...]] = {
    "owners": (("id", None), ("display", None), ("counterparty_strings", None), ("budget", None)),
    "accounts": (
        ("id", None), ("name", None), ("currency", None), ("owner", None), ("role", None), ("include", None),
        ("cash_from", "day"), ("fx_income_floor_step", "money"), ("cash_opening", "money"), ("kind", None),
        ("opening_balance", "money"), ("note", None), ("pull", None), ("token_env", None),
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
    "categories": (("name", None), ("colour", None), ("created_by", None)),
    "fx_rates": (
        ("id", None), ("date", "day"), ("rate", "rate"), ("kind", None), ("method", None), ("source_ids", None),
        ("observed_at", "instant"), ("note", None),
    ),
    "plan_lines": (
        ("id", None), ("budget_month", None), ("category", None), ("subcategory", None), ("currency", None),
        ("amount", "money"), ("source", None), ("handed_over", None), ("due_day", None), ("closed", "flag"),
        ("due_prev_month", "flag"),
    ),
    "transfers": (
        ("id", None), ("date", "day"), ("time", "instant"), ("from_account", None), ("to_account", None),
        ("amount", "money"), ("currency", None), ("note", None), ("created_by", None), ("created_at", "instant"),
    ),
    "cash_edits": (
        ("id", None), ("date", "day"), ("time", "instant"), ("kind", None), ("difference", "money"),
        ("counted", "money"), ("category", None), ("subcategory", None), ("created_by", None), ("created_at", "instant"),
    ),
}
_ENCODE = {
    "money": _money, "rate": _rate, "day": _day, "instant": _instant,
    "flag": lambda v: v,  # stored as given, so the check sees a value that is not a bool
}
_DECODE = {"money": _decimal, "rate": _decimal, "day": _date, "instant": lambda v: v, "flag": bool}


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


RESULTS = ("ledger_entries", "month_summaries", "month_totals", "account_totals")
SHAPE = 2  # of the stored results
Results = Mapping[str, list[dict]]  # one list of encoded documents per name in RESULTS


class VersionMoved(Exception):
    """Someone else saved first, or the database reports a write conflict."""


def load_version(store: MongoStore) -> int:
    """The version of the stored results, 0 before the first save."""
    doc = store.db.build_state.find_one({"_id": "ledger"})
    return doc["version"] if doc else 0


def load_results(store: MongoStore) -> Results:
    """The stored result documents as they are, read without a transaction."""
    return {c: list(store.db[c].find()) for c in RESULTS}


def _by_id(docs: list[dict]) -> dict[str, dict]:
    return {d["_id"]: d for d in docs}


def same_results(stored: Results, derived: Results) -> bool:
    """Whether there is nothing to write; the order of the documents does not count."""
    return all(_by_id(stored[c]) == _by_id(docs) for c, docs in derived.items())


def references(inputs: Inputs) -> dict[str, set[str]]:
    """The three keyword arguments of `check_ledger`, transfer and cash edit ids included."""
    return {
        "transaction_ids": {t.id for t in inputs.transactions} | {f"transfer:{t.id}" for t in inputs.transfers}
        | {f"cash-edit:{e.id}" for e in inputs.cash_edits},
        "account_ids": {a.id for a in inputs.accounts},
        "categories": set(inputs.categories),
    }


def _move_version(db: Database, version: int, session: ClientSession) -> None:
    """From `version` to the next one, or VersionMoved. Version 0 has no document yet.

    Only a save of the results comes here, so it also marks their shape and time.
    """
    refuse_not_live(db, session)
    stamp = {"shape": SHAPE, "saved_at": _now()}
    if version == 0:
        try:
            db.build_state.insert_one({"_id": "ledger", "version": 1, **stamp}, session=session)
        except DuplicateKeyError as error:
            raise VersionMoved from error
        return
    moved = db.build_state.update_one(
        {"_id": "ledger", "version": version}, {"$set": {"version": version + 1, **stamp}}, session=session
    )
    if not moved.matched_count:
        raise VersionMoved


def _write_difference(db: Database, collection: str, stored: list[dict], derived: list[dict], session: ClientSession) -> None:
    """Delete the gone documents, replace the changed ones, insert the new ones."""
    old, new = _by_id(stored), _by_id(derived)
    for i in (i for i in old if i not in new):
        db[collection].delete_one({"_id": i}, session=session)
    for i, doc in new.items():
        if i in old and old[i] != doc:
            db[collection].replace_one({"_id": i}, doc, session=session)
    added = [doc for i, doc in new.items() if i not in old]
    if added:
        db[collection].insert_many(added, session=session)


def save[T](
    store: MongoStore, *, version: int, write: Callable[[ClientSession], T], stored: Results, derived: Results
) -> T:
    """The input change, the difference and the next version in one transaction, or VersionMoved.

    The version moves first, so a stale caller writes nothing.
    """
    try:
        with store.client.start_session() as session, session.start_transaction():
            _move_version(store.db, version, session)
            result = write(session)
            for collection, docs in derived.items():
                _write_difference(store.db, collection, stored[collection], docs, session)
    except PyMongoError as error:
        if error.has_error_label("TransientTransactionError"):
            raise VersionMoved from error
        raise
    return result


def _write_input[T](store: MongoStore, body: Callable[[ClientSession], T]) -> T:
    """One transaction for a write of a build input, moving the version first, so a rebuild that read before it
    cannot save over it.

    After a write conflict the whole body runs again, so it changes no Python state outside itself.
    """

    def versioned(session: ClientSession) -> T:
        refuse_not_live(store.db, session)
        store.db.build_state.update_one({"_id": "ledger"}, {"$inc": {"version": 1}}, upsert=True, session=session)
        return body(session)

    with store.client.start_session() as session:
        return session.with_transaction(versioned)


def _people_move(db: Database, session: ClientSession) -> tuple[list[tuple[str, str]], list[dict]]:
    """(account id, kind) to set, and the debt account documents to insert; refuses before anything is written."""
    accounts = list(db.accounts.find(session=session, batch_size=_ONE_PAGE))
    people = list(db.people.find(session=session, batch_size=_ONE_PAGE))
    clash = sorted({p["_id"] for p in people} & {a["_id"] for a in accounts})
    if clash:
        raise AccountRefused(f"a person id is an account id: {', '.join(clash)}")
    if sum(1 for a in accounts if a.get("cash_from") is not None) > 1:
        raise AccountRefused("more than one account has cash_from")
    budget = [o["_id"] for o in db.owners.find({"budget": True}, session=session, batch_size=_ONE_PAGE)]
    if len(budget) != 1:
        raise AccountRefused(f"expected exactly one budget owner, found {len(budget)}")
    kinds = [(a["_id"], "cash" if a.get("cash_from") is not None else "bank") for a in accounts if a.get("kind") is None]
    debts = [
        {
            "_id": p["_id"], "id": p["_id"], "name": p["display"], "currency": "UAH", "owner": budget[0], "role": "debt",
            "include": False, "cash_from": None, "fx_income_floor_step": Decimal128("1.00"), "cash_opening": None,
            "kind": "debt", "opening_balance": p["opening_balance"], "note": p.get("note"),
        }
        for p in people
    ]
    return kinds, debts


def move_people_to_accounts(store: MongoStore) -> dict[str, int]:
    """The one-off move from people to debt accounts, in one transaction; the count per step.

    It reads raw documents: the store is as it was before accounts had a kind. Raises AccountRefused or StoreRefused.
    """
    db = store.db

    def body(session: ClientSession) -> dict[str, int]:
        kinds, debts = _people_move(db, session)
        for account_id, kind in kinds:
            db.accounts.update_one({"_id": account_id}, {"$set": {"kind": kind, "opening_balance": None}}, session=session)
        if debts:
            db.accounts.insert_many(debts, session=session)
        removed = db.people.delete_many({}, session=session).deleted_count
        check_stored_inputs(store, session)
        return {"kinds set": len(kinds), "debt accounts inserted": len(debts), "people deleted": removed}

    return _write_input(store, body)


def _entry(d: dict) -> LedgerEntry:
    return LedgerEntry(
        d["transaction_id"], d["part"], _date(d["date"]), d["account_id"], d["category"], d["subcategory"] or None,
        _decimal(d["amount"]), d["currency"], d["status"], d["reason"], d["decided_by"], d["direction"], d["via"],
        d["budget_month"], _decimal(d["amount_uah"]), _decimal(d["rate"]), d["rate_kind"],
    )


def save_balances(
    store: MongoStore, balances: Iterable[BankBalance], rates: Iterable[BalanceRate]
) -> tuple[str, ...]:
    """Upsert balances by account id and rates by currency in one transaction; nothing is deleted.

    A balance for an account that is not stored, or in another currency than the account's, is skipped and its id
    returned. A row older than the stored one is skipped and not returned.
    """
    balance_docs = [
        {"_id": b.account_id, "amount": _cents(b.amount), "currency": b.currency, "read_at": _instant(b.read_at),
         "credit_limit": _cents(b.credit_limit)}
        for b in balances
    ]
    rate_docs = [{"_id": r.currency, "rate": r.rate, "date": _day(r.date)} for r in rates]
    check_balances(balance_docs, rate_docs)
    skipped: list[str] = []
    db = store.db
    with store.client.start_session() as session, session.start_transaction():
        refuse_not_live(db, session)
        currencies = {d["_id"]: d["currency"] for d in db.accounts.find({}, {"currency": 1}, session=session, batch_size=_ONE_PAGE)}
        for doc in balance_docs:
            if currencies.get(doc["_id"]) != doc["currency"]:
                skipped.append(doc["_id"])
                continue
            old = db.balances.find_one({"_id": doc["_id"]}, session=session)
            if old is None or doc["read_at"] >= old["read_at"]:
                encoded = doc | {"amount": Decimal128(doc["amount"]), "credit_limit": _money(doc["credit_limit"])}
                db.balances.replace_one({"_id": doc["_id"]}, encoded, upsert=True, session=session)
        for doc in rate_docs:
            old = db.balance_rates.find_one({"_id": doc["_id"]}, session=session)
            if old is None or doc["date"] >= old["date"]:
                db.balance_rates.replace_one(
                    {"_id": doc["_id"]}, doc | {"rate": _rate(doc["rate"])}, upsert=True, session=session
                )
    return tuple(skipped)


def load_balances(store: MongoStore) -> tuple[dict[str, BankBalance], dict[str, BalanceRate]]:
    """Balances by account id and rates by currency; `read_at` comes back as aware UTC."""
    balances = {
        d["_id"]: BankBalance(d["_id"], _decimal(d["amount"]), d["currency"], d["read_at"].replace(tzinfo=UTC),
                              _decimal(d.get("credit_limit")))
        for d in store.db.balances.find()
    }
    rates = {d["_id"]: BalanceRate(d["_id"], _decimal(d["rate"]), _date(d["date"])) for d in store.db.balance_rates.find()}
    return balances, rates


def load_ledger(store: MongoStore) -> Ledger:
    """Every stored entry, sorted by binary (transaction_id, part).

    Row order is not a contract: it is binary, not a database collation (ids B1, a1, a_2, A2 come back B1, A2, a1, a_2).
    No production caller depends on it: the reports sort or sum.
    """
    docs = store.db.ledger_entries.find().sort([("transaction_id", ASCENDING), ("part", ASCENDING)])
    return tuple(_entry(d) for d in docs)


OLD_RESULTS = "the stored results are from an older version, run: python -m moneyflow rebuild"


def refuse_old_results(store: MongoStore) -> None:
    state = store.db.build_state.find_one({"_id": "ledger"}) or {}
    # the entries are looked at only when the shape is old: an empty database has no shape and still opens
    if state.get("shape", 0) < SHAPE and store.db.ledger_entries.find_one({}, {"_id": 1}):
        raise BuildRefused(OLD_RESULTS, None)


def load_cycles(store: MongoStore) -> tuple[Cycle, ...]:
    """The cycles of the stored summaries, by start. Every page of months starts here, so old results are refused here."""
    refuse_old_results(store)
    cycles = {
        Cycle(d["budget_month"], _date(d["cycle_start"]), _date(d["cycle_end"])) for d in store.db.month_summaries.find()
    }
    return tuple(sorted(cycles, key=lambda c: c.start))


def _account_total(d: dict) -> AccountTotal:
    """The kind is told by the fields present."""
    kind = "debt" if "moved" in d else "investment" if "contributed" in d else "cash"
    days = tuple((_date(x["date"]), _decimal(x["amount"])) for x in d["days"]) if "days" in d else None
    return AccountTotal(
        d["_id"], kind, moved=_decimal(d.get("moved")), contributed=_decimal(d.get("contributed")),
        withdrawn=_decimal(d.get("withdrawn")), days=days,
    )


def load_account_totals(store: MongoStore) -> dict[str, AccountTotal]:
    return {d["_id"]: _account_total(d) for d in store.db.account_totals.find()}


def load_owner_names(store: MongoStore) -> dict[str, str]:
    return {d["_id"]: d["display"] for d in store.db.owners.find({}, {"display": 1})}


def load_transfers(store: MongoStore) -> tuple[Transfer, ...]:
    """By id."""
    return _transfers(_read_rows(store, "transfers", None))


def load_cash_edits(store: MongoStore) -> tuple[CashEdit, ...]:
    """By id."""
    return _cash_edits(_read_rows(store, "cash_edits", None))


def load_category_entries(store: MongoStore, category: str) -> Ledger:
    return tuple(_entry(d) for d in store.db.ledger_entries.find({"category": category}))


def _cell(d: dict) -> TotalCell:
    """One stored cell of `month_totals`, the way back from `result_docs._cell_doc`."""
    return TotalCell(
        category=d["category"], subcategory=d["subcategory"] or None, currency=d["currency"],
        spent=_decimal(d["spent"]), spent_uah=_decimal(d["spent_uah"]), spent_count=d["spent_count"],
        income=_decimal(d["income"]), income_uah=_decimal(d["income_uah"]), income_count=d["income_count"],
        last_kept=_date(d["last_kept"]),
    )


def _cells(doc: dict) -> Cells:
    return tuple(_cell(d) for d in doc["cells"])


def load_month_cells(store: MongoStore, month: str) -> Cells:
    doc = store.db.month_totals.find_one({"_id": month})
    return _cells(doc) if doc else ()


def load_all_cells(store: MongoStore) -> dict[str | None, Cells]:
    """Every month's cells; the rows of no month are stored under "none"."""
    return {None if d["_id"] == "none" else d["_id"]: _cells(d) for d in store.db.month_totals.find()}


def _stored_row(d: dict) -> StoredRow:
    """One ledger entry with its copies, as `result_docs._entry_docs` wrote them."""
    return StoredRow(
        entry=_entry(d), description=d["description"], comment=d["comment"], mcc=d["mcc"],
        whole_row=d["whole_row"], ruling_owner=d["ruling_owner"],
    )


def load_rows(store: MongoStore, month: str, statuses: tuple[str, ...]) -> tuple[StoredRow, ...]:
    """The rows of one month in the given statuses; no page shows the time, so it is not read."""
    query = {"budget_month": month, "status": {"$in": list(statuses)}}
    return tuple(_stored_row(d) for d in store.db.ledger_entries.find(query, {"time": 0}))


def count_unresolved(store: MongoStore) -> int:
    """Every unresolved row, outside every cycle too."""
    return store.db.ledger_entries.count_documents({"status": "unresolved"})


def load_official_rates(store: MongoStore) -> tuple[FxRate, ...]:
    """The official rates, sorted by id as `load_inputs` has them."""
    rows = (_from_document("fx_rates", d) for d in store.db.fx_rates.find({"kind": "official"}))
    return tuple(_fx_rate(r) for r in _sorted_by(rows, "id"))


def load_account_names(store: MongoStore) -> dict[str, str]:
    return {d["_id"]: d["name"] for d in store.db.accounts.find({}, {"name": 1})}


def latest_bank_day(store: MongoStore) -> date | None:
    """The day of the newest bank transaction: how far the statements reach."""
    doc = store.db.transactions.find_one({"source": "bank"}, {"date": 1}, sort=[("date", -1)])
    return _date(doc["date"]) if doc else None


def _read_rows(store: MongoStore, collection: str, session: ClientSession | None) -> list[dict]:
    return [_from_document(collection, d) for d in store.db[collection].find({}, session=session, batch_size=_ONE_PAGE)]


def load_category_colours(store: MongoStore) -> dict[str, str]:
    """Every stored category that has a colour, name -> colour."""
    return {d["_id"]: d["colour"] for d in store.db.categories.find({"colour": {"$ne": None}})}


def load_category_names(store: MongoStore) -> frozenset[str]:
    """Every stored category name, with or without a colour."""
    return frozenset(d["_id"] for d in store.db.categories.find({}, {"_id": 1}))


def _plan_line(doc: dict) -> PlanLine:
    r = _from_document("plan_lines", doc)
    return PlanLine(
        r["id"], r["budget_month"], r["category"], r["subcategory"], r["currency"], r["amount"], r["source"],
        r["handed_over"], r["due_day"], r["closed"], r["due_prev_month"],
    )


def load_plan_lines(store: MongoStore, *, first: str | None = None, last: str | None = None) -> tuple[PlanLine, ...]:
    """The stored plan lines of the months from `first` to `last`, both included, sorted by binary id (compared as bytes).

    None is no limit on that side.
    """
    limits = {op: month for op, month in (("$gte", first), ("$lte", last)) if month is not None}
    query = {"budget_month": limits} if limits else {}
    return tuple(_plan_line(d) for d in sorted(store.db.plan_lines.find(query), key=lambda d: d["id"]))


def _sorted_by(rows: Iterable[dict], *keys: str) -> list[dict]:
    return sorted(rows, key=lambda r: tuple(r[k] for k in keys))


def _account(r: dict) -> Account:
    """One account row; an account written before the move has no pull fields and is pulled by nobody."""
    return Account(
        r["id"], r["name"], r["currency"], r["owner"], r["role"], r["include"], r["cash_from"],
        r["fx_income_floor_step"], r["cash_opening"], r["kind"], r["opening_balance"], r["note"],
        r["pull"] or "never", r["token_env"],
    )


def _owner(r: dict) -> Owner:
    return Owner(r["id"], r["display"], tuple(r["counterparty_strings"]), r["budget"])


def _transaction(r: dict) -> Transaction:
    return Transaction(
        id=r["id"], account_id=r["account_id"], date=r["date"], time=r["time"], amount=r["amount"],
        currency=r["currency"], direction=r["direction"], mcc=r["mcc"], description=r["description"],
        comment=r["comment"], source=r["source"],
    )


def _rule(r: dict) -> Rule:
    return Rule(r["id"], r["kind"], r["priority"], r["ordinal"], r["match"], r["result"], r["active"], r["created_by"])


def _ruling(r: dict) -> Ruling:
    return Ruling(r["id"], r["transaction_id"], r["kind"], r["payload"], r["created_by"])


# The collections an entry can touch: how a stored row becomes an object, the order, which objects the build sees.
_LOADERS: dict[str, tuple[Callable, tuple[str, ...], Callable]] = {
    "owners": (_owner, ("id",), lambda o: True),
    "accounts": (_account, ("id",), lambda a: True),
    "transactions": (_transaction, ("id",), lambda t: True),
    "rules": (_rule, ("priority", "ordinal", "id"), lambda r: r.active),
    "rulings": (_ruling, ("id",), lambda r: True),
}


def _ordered(collection: str, objects: Iterable) -> tuple:
    _, order, seen = _LOADERS[collection]
    return tuple(sorted(filter(seen, objects), key=lambda o: tuple(getattr(o, f) for f in order)))


def _loaded(collection: str, rows: Iterable[dict]) -> tuple:
    return _ordered(collection, map(_LOADERS[collection][0], rows))


def _fx_rate(r: dict) -> FxRate:
    return FxRate(r["id"], r["date"], r["rate"], r["kind"], r["method"])


def _transfers(rows: Iterable[dict]) -> tuple[Transfer, ...]:
    return tuple(
        Transfer(
            r["id"], r["date"], r["time"], r["from_account"], r["to_account"], r["amount"], r["currency"],
            r["note"], r["created_at"],
        )
        for r in _sorted_by(rows, "id")
    )


def _cash_edits(rows: Iterable[dict]) -> tuple[CashEdit, ...]:
    return tuple(
        CashEdit(
            r["id"], r["date"], r["time"], r["kind"], r["difference"], r["counted"], r["category"],
            r["subcategory"], r["created_at"],
        )
        for r in _sorted_by(rows, "id")
    )


def load_inputs(store: MongoStore, *, today: date) -> Inputs:
    """Everything the core needs, read without a transaction; only active rules, sorted by binary order.

    The order is compared as bytes, not by a database collation (the same ruling as `load_ledger`).
    """
    rows = {c: _read_rows(store, c, None) for c in INPUT_COLLECTIONS if c != "plan_lines"}
    unmoved = sorted(r["id"] for r in rows["accounts"] if r["kind"] is None)
    if unmoved:
        raise BuildRefused(
            f"accounts without a kind: {', '.join(unmoved)}; run python -m tools.accounts_kind --db URL", None
        )
    return Inputs(
        **{c: _loaded(c, rows[c]) for c in _LOADERS},
        categories=frozenset(r["name"] for r in rows["categories"]),
        fx_rates=tuple(_fx_rate(r) for r in _sorted_by(rows["fx_rates"], "id")),
        today=today,
        transfers=_transfers(rows["transfers"]),
        cash_edits=_cash_edits(rows["cash_edits"]),
    )


def with_documents(
    inputs: Inputs, before: Iterable[StoredDocument], after: Iterable[StoredDocument]
) -> Inputs:
    """The inputs as `load_inputs` would give them after `before` is deleted and `after` inserted."""
    before, after = tuple(before), tuple(after)
    changed = {}
    for collection in {d.collection for d in (*before, *after)}:
        gone = {d.document["_id"] for d in before if d.collection == collection}
        added = [_from_document(collection, d.document) for d in after if d.collection == collection]
        kept = [o for o in getattr(inputs, collection) if o.id not in gone]
        changed[collection] = _ordered(collection, [*kept, *map(_LOADERS[collection][0], added)])
    return replace(inputs, **changed)


def stale_transaction_ids(store: MongoStore, source_ids: Iterable[str]) -> list[str]:
    """Stored transaction ids not in `source_ids`, sorted; reported by the import, never deleted."""
    stale = store.db.transactions.find({"_id": {"$nin": list(source_ids)}}, {"_id": 1})
    return sorted(d["_id"] for d in stale)


@dataclass(frozen=True)
class _Plan:
    """One collection's import: the compared fields, the scope the import owns, and what it writes."""

    collection: str
    fields: tuple[str, ...]
    rows: dict[str, dict]
    extras: Mapping[str, object] = field(default_factory=dict)  # written on insert only, never compared
    owned: bool = False  # scope: rows created by the import
    whole: bool = False  # scope: the whole collection, so a stored row that is not incoming is deleted
    transaction_ids: frozenset[str] | None = None  # rulings: only those of an incoming transaction are in scope


def _in_scope(plan: _Plan, row: dict) -> bool:
    if plan.owned and row["created_by"] != "import":
        return False
    return plan.transaction_ids is None or row["transaction_id"] in plan.transaction_ids


@dataclass
class _Outcome:
    new: set[str]
    changed: set[str]
    gone: set[str]
    final: list[dict]  # the collection as it will be stored
    merged: dict[str, dict]  # the final row of every new or changed id


def _changed_ids(plan: _Plan, scoped: dict[str, dict]) -> set[str]:
    return {i for i, row in plan.rows.items() if i in scoped and any(scoped[i][f] != row[f] for f in plan.fields)}


def _merged_rows(plan: _Plan, scoped: dict[str, dict], new: set[str], changed: set[str]) -> dict[str, dict]:
    merged = {i: scoped[i] | {f: plan.rows[i][f] for f in plan.fields} for i in changed}
    return merged | {i: plan.rows[i] | dict(plan.extras) for i in new}


def _kept_rows(plan: _Plan, stored: list[dict], gone: set[str]) -> list[dict]:
    key = _primary_key(plan.collection)
    return [r for r in stored if r[key] not in gone and not (_in_scope(plan, r) and r[key] in plan.rows)]


def _diff(plan: _Plan, stored: list[dict]) -> _Outcome:
    key = _primary_key(plan.collection)
    scoped = {r[key]: r for r in stored if _in_scope(plan, r)}
    new = {i for i in plan.rows if i not in scoped}
    changed = _changed_ids(plan, scoped)
    gone = {i for i in scoped if i not in plan.rows} if plan.owned or plan.whole else set()
    kept = _kept_rows(plan, stored, gone)
    merged = _merged_rows(plan, scoped, new, changed)
    unchanged = [scoped[i] for i in plan.rows if i in scoped and i not in changed]
    return _Outcome(new, changed, gone, [*kept, *unchanged, *merged.values()], merged)


def _refuse_operator_collision(store: MongoStore, rulings: tuple[Ruling, ...], session: ClientSession) -> None:
    held = {
        d["_id"]
        for d in store.db.rulings.find(
            {"created_by": {"$ne": "import"}, "_id": {"$in": [g.id for g in rulings]}}, {"_id": 1}, session=session, batch_size=_ONE_PAGE
        )
    }
    for g in rulings:
        if g.id in held:
            raise ImportCollision(g.id)


_COMPARED = {
    "owners": ("id", "display", "counterparty_strings", "budget"),
    "accounts": (
        "id", "name", "currency", "owner", "role", "include", "cash_from", "fx_income_floor_step", "cash_opening",
        "kind", "opening_balance", "note",
    ),
    "transactions": (
        "id", "account_id", "date", "time", "amount", "currency", "direction", "mcc", "description", "comment",
        "source",
    ),
    "rules": ("id", "kind", "priority", "ordinal", "match", "result", "active"),
    "rulings": ("id", "transaction_id", "kind", "payload"),
    "categories": ("name", "colour"),
    "fx_rates": ("id", "date", "rate", "kind", "method"),
    "plan_lines": (
        "id", "budget_month", "category", "subcategory", "currency", "amount", "source", "handed_over",
        "due_day", "closed", "due_prev_month",
    ),
}
_MONEY_COLUMNS = {
    "accounts": ("fx_income_floor_step", "cash_opening", "opening_balance"), "transactions": ("amount",),
    "plan_lines": ("amount",),
}


def _incoming_rows(collection: str, objects: Iterable[object]) -> dict[str, dict]:
    """Rows keyed by primary key, money at column scale (a refusal raises here) and times as naive UTC."""
    key = _primary_key(collection)
    rows = {}
    for obj in objects:
        row = (
            {"name": obj[0], "colour": obj[1]} if collection == "categories"
            else {f: getattr(obj, f) for f in _COMPARED[collection]}
        )
        if collection == "owners":
            row["counterparty_strings"] = list(row["counterparty_strings"])
        if collection in ("rules", "rulings"):
            row |= {f: dict(row[f]) for f in ("match", "result", "payload") if f in row}
        if collection == "accounts" and (obj.pull, obj.token_env) != ("never", None):
            # written when the account is inserted and never compared: after that only the app changes them
            row |= {"pull": obj.pull, "token_env": obj.token_env}
        if collection == "transactions":
            row["time"] = _instant(row["time"])
        rows[row[key]] = _rounded(row, _MONEY_COLUMNS.get(collection, ()))
    return rows


def _import_plans(**incoming) -> dict[str, _Plan]:
    now = datetime.now(UTC).replace(tzinfo=None)
    by = {"created_by": "import"}
    transaction_ids = frozenset(t.id for t in incoming["transactions"])
    specs = {
        "owners": {}, "accounts": {}, "transactions": {},
        "rules": {"owned": True, "extras": by | {"created_at": now}},
        "rulings": {"owned": True, "extras": by | {"created_at": now}, "transaction_ids": transaction_ids},
        "categories": {"owned": True, "extras": by}, "fx_rates": {"whole": True},
        "plan_lines": {"whole": True},
    }
    return {
        c: _Plan(c, _COMPARED[c], _incoming_rows(c, objs), **specs[c])
        for c, objs in incoming.items()
        if objs is not None
    }


def _write_outcome(store: MongoStore, plan: _Plan, outcome: _Outcome, session: ClientSession) -> None:
    key = _primary_key(plan.collection)
    collection = store.db[plan.collection]
    if outcome.gone:
        collection.delete_many({"_id": {"$in": sorted(outcome.gone)}}, session=session)
    # Demotions first: a changed budget owner never meets the one-budget index mid-write.
    for i in sorted(outcome.changed, key=lambda i: outcome.merged[i].get("budget") is True):
        doc = _to_document(plan.collection, {key: i, **{f: outcome.merged[i][f] for f in plan.fields if f != key}})
        collection.update_one({"_id": i}, {"$set": {k: v for k, v in doc.items() if k not in ("_id", key)}}, session=session)
    if outcome.new:
        docs = [_to_document(plan.collection, outcome.merged[i]) for i in sorted(outcome.new)]
        for doc in docs:  # a new plan line that is not paid in the month before has no such key; missing reads as false
            if doc.get("due_prev_month") is False:
                del doc["due_prev_month"]
        collection.insert_many(docs, session=session)


def _demote_owners(plan: _Plan, stored: list[dict], outcome: _Outcome) -> None:
    """Owners that lose `budget` because they are not an incoming budget owner; they are merged into the outcome."""
    keep = {i for i, r in plan.rows.items() if r["budget"]}
    demoted = {r["id"] for r in stored if r["budget"] and r["id"] not in keep}
    for r in stored:
        if r["id"] in demoted and r["id"] not in outcome.merged:
            outcome.merged[r["id"]] = r | {"budget": False}
    outcome.final = [
        outcome.merged.get(r["id"], r) if r["id"] in demoted else r for r in outcome.final
    ]
    outcome.changed |= demoted


def replace_imported(
    store: MongoStore,
    *,
    owners: Iterable[Owner],
    accounts: Iterable[Account],
    transactions: Iterable[Transaction],
    rules: Iterable[Rule],
    rulings: Iterable[Ruling],
    categories: Iterable[str],
    fx_rates: Iterable[FxRate],
    category_colours: Mapping[str, str],
    plan_lines: Iterable[PlanLine] | None = None,
) -> dict[str, Counts]:
    """One transaction, only what changed is written, Counts per collection.

    Order: build the incoming documents (a codec refusal raises before any write), open the transaction, refuse an
    operator ruling the import collides with, diff each collection against what is stored, check the final state of all
    eight collections (`check_inputs`), then write only the diff. Any exception aborts the transaction.
    """
    transactions, rulings, categories = tuple(transactions), tuple(rulings), tuple(categories)
    unknown = sorted(set(category_colours) - set(categories))
    if unknown:
        raise ValueError(f"colour for a category not in the categories list: {', '.join(unknown)}")
    # ponytail: this read is outside the import transaction; a colour saved by the app during an import can be
    # lost. Single local user; upgrade by reading inside the session if writers ever run concurrently.
    stored_colours = load_category_colours(store)
    merged = {**category_colours, **{c: v for c, v in stored_colours.items() if c in categories}}
    plans = _import_plans(
        owners=owners, accounts=accounts, transactions=transactions, rules=rules, rulings=rulings,
        categories=[(c, merged.get(c)) for c in categories], fx_rates=fx_rates, plan_lines=plan_lines,
    )

    def body(session: ClientSession) -> dict[str, _Outcome]:
        # R8: an app category that now arrives in categories.yaml is the import's.
        store.db.categories.update_many(
            {"_id": {"$in": list(categories)}, "created_by": {"$ne": "import"}}, {"$set": {"created_by": "import"}},
            session=session,
        )
        _refuse_operator_collision(store, rulings, session)
        stored = {c: _read_rows(store, c, session) for c in INPUT_COLLECTIONS}
        outcomes = {c: _diff(plan, stored[c]) for c, plan in plans.items()}
        _demote_owners(plans["owners"], stored["owners"], outcomes["owners"])
        check_inputs({c: outcomes[c].final if c in outcomes else stored[c] for c in INPUT_COLLECTIONS})
        for c, plan in plans.items():
            _write_outcome(store, plan, outcomes[c], session)
        return outcomes

    outcomes = _write_input(store, body)
    counts = {
        c: Counts(len(o.new), len(o.changed), len(o.gone), len(plans[c].rows) - len(o.new) - len(o.changed))
        for c, o in outcomes.items()
    }
    return {c: counts[c] for c in _TABLE_ORDER if c in counts}


def counts(store: MongoStore) -> dict[str, int]:
    return {name: store.db[name].count_documents({}) for name in COLLECTIONS}


def _entries_by_transaction(store: MongoStore, ids: list[str], session: ClientSession) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for doc in store.db.ledger_entries.find({"transaction_id": {"$in": ids}}, session=session, batch_size=_ONE_PAGE):
        grouped.setdefault(doc["transaction_id"], []).append(doc)
    return grouped


def _joined_row(fact: dict, entry: dict | None) -> dict:
    return {
        "id": fact["id"], "date": fact["date"], "account_id": fact["account_id"], "description": fact["description"],
        "comment": fact["comment"], "fact_amount": fact["amount"], "fact_currency": fact["currency"],
        "category": entry and entry["category"], "subcategory": entry and entry["subcategory"],
        "amount": entry and _decimal(entry["amount"]), "currency": entry and entry["currency"],
        "status": entry and entry["status"],
    }


def _matches(fact: dict, text: str | None) -> bool:
    return text is None or text.lower() in f"{fact['description']} {fact['comment']}".lower()


def find_transactions(
    store: MongoStore, *, text: str | None, date_from: date, date_to: date, account_id: str | None, limit: int,
) -> list[dict]:
    """Facts joined to ledger entries, newest first, then id, then part; a fact with no
    entry gives one row with the ledger fields None; `limit` counts the joined rows. `text` is a plain,
    case-insensitive substring of description and comment (no wildcards)."""
    query: dict = {"date": {"$gte": _day(date_from), "$lte": _day(date_to)}}
    if account_id is not None:
        query["account_id"] = account_id
    with store.client.start_session() as session, session.start_transaction():
        facts = [
            f for f in (_from_document("transactions", d) for d in store.db.transactions.find(query, session=session, batch_size=_ONE_PAGE))
            if _matches(f, text)
        ]
        entries = _entries_by_transaction(store, [f["id"] for f in facts], session)
    facts.sort(key=lambda f: (-f["date"].toordinal(), f["id"]))
    rows = [
        _joined_row(fact, entry)
        for fact in facts
        for entry in sorted(entries.get(fact["id"], [None]), key=lambda e: e["part"] if e else 0)
    ]
    return rows[:limit]


def _in_transaction[T](store: MongoStore, body: Callable[[ClientSession], T]) -> T:
    """One transaction for a write that leaves the version alone; `body` runs again after a write conflict."""

    def marked(session: ClientSession) -> T:
        refuse_not_live(store.db, session)
        return body(session)

    with store.client.start_session() as session:
        return session.with_transaction(marked)


def _inherited_due_day(
    store: MongoStore, month: str, category: str, subcategory: str, session: ClientSession
) -> dict[str, object]:
    """The day of the key's nearest line up to month that has one, else of the nearest later one; lowest first.
    An Income key also takes that same line's due_prev_month."""
    for months, order in (({"$lte": month}, -1), ({"$gt": month}, 1)):
        found = store.db.plan_lines.find_one(
            {"category": category, "subcategory": subcategory, "budget_month": months, "due_day": {"$ne": None}},
            sort=[("budget_month", order), ("due_day", 1)], session=session,
        )
        if found is not None:
            break
    found = found or {}
    due = {"due_day": found.get("due_day")}
    if category == INCOME:
        due["due_prev_month"] = bool(found.get("due_prev_month"))
    return due


def set_plan_amount(
    store: MongoStore, month: str, category: str, subcategory: str, currency: str, amount: Decimal
) -> PlanLine:
    """Upsert one plan line by its key; an existing line keeps its id, handed_over and due_day, and becomes source
    "app"; an inserted one takes the key's nearest due_day, and for Income that line's due_prev_month."""
    line_id = f"{month}|{category}|{subcategory}|{currency}"
    key = {"budget_month": month, "category": category, "subcategory": subcategory, "currency": currency}

    def body(session: ClientSession) -> PlanLine:
        stored = store.db.plan_lines.find_one(key, session=session)
        doc = store.db.plan_lines.find_one_and_update(
            key,
            {"$set": {"amount": _money(amount), "source": "app"},
             "$setOnInsert": {
                 "_id": line_id, "id": line_id, "handed_over": False,
                 **_inherited_due_day(store, month, category, subcategory, session),
             }},
            upsert=True, return_document=ReturnDocument.AFTER, session=session,
        )
        old = None if stored is None else stored["amount"]
        if _decimal(old) != _decimal(doc["amount"]):
            _record(store, session, "plan.amount", line_id, old, doc["amount"])
        return _plan_line(doc)

    return _in_transaction(store, body)


def set_due_day(
    store: MongoStore, month: str, category: str, subcategory: str, due_day: int | None, forward: bool,
    prev_month: bool = False,
) -> int:
    """Set the day on the key's existing lines of month (or month and later); returns how many lines matched.
    An Income line also gets due_prev_month, false when there is no day; any other category refuses it."""
    if prev_month and category != INCOME:
        raise ValueError("only income can be paid in the month before")
    months = {"$gte": month} if forward else month
    query = {"budget_month": months, "category": category, "subcategory": subcategory}
    fields: dict[str, object] = {"due_day": due_day}
    if category == INCOME:
        fields["due_prev_month"] = prev_month and due_day is not None

    def stored(line: dict) -> dict[str, object]:
        was = {"due_day": line.get("due_day"), "due_prev_month": bool(line.get("due_prev_month"))}
        return {name: was[name] for name in fields}

    def body(session: ClientSession) -> int:
        changed = sorted(
            (line for line in store.db.plan_lines.find(query, session=session, batch_size=_ONE_PAGE) if stored(line) != fields),
            key=lambda line: (line["budget_month"], line["currency"]),
        )
        matched = store.db.plan_lines.update_many(query, {"$set": fields}, session=session).matched_count
        if changed:
            old = [
                {"month": line["budget_month"], "currency": line["currency"], **stored(line)}
                for line in changed
            ]
            new = fields if category == INCOME else due_day
            _record(store, session, "plan.due_day", f"{month}|{category}|{subcategory}", old, new)
        return matched

    return _in_transaction(store, body)


def set_line_closed(store: MongoStore, month: str, category: str, subcategory: str, closed: bool) -> int:
    """Mark the key's lines of month closed or open, every currency; returns how many lines matched."""
    query = {"budget_month": month, "category": category, "subcategory": subcategory}

    def body(session: ClientSession) -> int:
        lines = list(store.db.plan_lines.find(query, session=session, batch_size=_ONE_PAGE))
        matched = store.db.plan_lines.update_many(query, {"$set": {"closed": closed}}, session=session).matched_count
        if any(bool(line.get("closed")) != closed for line in lines):
            _record(store, session, "plan.closed", f"{month}|{category}|{subcategory}", not closed, closed)
        return matched

    return _in_transaction(store, body)


def set_category_colour(store: MongoStore, name: str, colour: str) -> None:
    """Set one category's colour; raises KeyError when no category has that name."""

    def body(session: ClientSession) -> None:
        stored = store.db.categories.find_one_and_update({"_id": name}, {"$set": {"colour": colour}}, session=session)
        if stored is None:
            raise KeyError(name)
        if stored.get("colour") != colour:
            _record(store, session, "category.colour", name, stored.get("colour"), colour)

    _in_transaction(store, body)


class AccountRefused(ValueError):
    """An account write the store refuses; the message is the reason."""


def _insert_investment_account(
    db: Database, session: ClientSession, accounts: Iterable[Account], id: str, name: str, opening: Decimal,
    note: str | None,
) -> Account:
    """A new investment account of the budget owner, and its subcategory when nothing has it yet."""
    if any(a.kind == "investment" and a.name == name for a in accounts):
        raise AccountRefused(f"another investment account is named {name}")
    budget = [o["_id"] for o in db.owners.find({"budget": True}, session=session, batch_size=_ONE_PAGE)]
    if len(budget) != 1:
        raise AccountRefused(f"expected exactly one budget owner, found {len(budget)}")
    account = Account(id, name, "UAH", budget[0], "investment", False, None, Decimal(1), None, "investment", opening, note)
    db.accounts.insert_one(_to_document("accounts", asdict(account)), session=session)
    key = f"{investment.CATEGORY}|{name}"
    pair = {"category": investment.CATEGORY, "subcategory": name}
    if not (_count(db, session, "subcategories", {"_id": key}) or _count(db, session, "ledger_entries", pair)):
        db.subcategories.insert_one(
            {"_id": key, "category": investment.CATEGORY, "name": name, "created_at": _now()}, session=session
        )
    return account


def set_investment_account(
    store: MongoStore, *, id: str, name: str, opening: Decimal, note: str | None,
) -> tuple[Account | None, Account]:
    """Create the investment account and its subcategory, or set a stored one's opening balance and note.

    (before, after), in one transaction; `note` None keeps the stored note. Raises AccountRefused or StoreRefused.
    """
    db = store.db

    def body(session: ClientSession) -> tuple[Account | None, Account]:
        accounts = {a.id: a for a in _accounts(store, session)}
        before = accounts.get(id)
        if before is None:
            after = _insert_investment_account(db, session, accounts.values(), id, name, opening, note)
        else:
            if before.kind != "investment":
                raise AccountRefused(f"{id} is a stored {before.kind} account")
            if before.name != name:
                raise AccountRefused(f"the stored account {id} is named {before.name}")
            after = replace(before, opening_balance=opening, note=before.note if note is None else note)
            db.accounts.update_one(
                {"_id": id}, {"$set": {"opening_balance": _money(opening), "note": after.note}}, session=session
            )
        check_stored_inputs(store, session)
        return before, after

    return _write_input(store, body)


_DEBT_PEOPLE = "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _count(db: Database, session: ClientSession, collection: str, query: dict) -> int:
    return db[collection].count_documents(query, session=session)


def _uses(db: Database, session: ClientSession, category: str, subcategory: str | None = None) -> dict[str, int]:
    """R5: what still names a category (or a pair); a category also counts its declared subcategories."""
    if subcategory is None:
        counts = {
            "ledger rows": _count(db, session, "ledger_entries", {"category": category}),
            "plan lines": _count(db, session, "plan_lines", {"category": category}),
            "rules": _count(db, session, "rules", {"result.category": category}),
            "rulings": _count(db, session, "rulings", {"payload.category": category}),
            "subcategories": _count(db, session, "subcategories", {"category": category}),
            "cash edits": _count(db, session, "cash_edits", {"category": category}),
        }
    else:
        counts = {
            "ledger rows": _count(db, session, "ledger_entries", {"category": category, "subcategory": subcategory}),
            "plan lines": _count(db, session, "plan_lines", {"category": category, "subcategory": subcategory}),
            "rules": _count(db, session, "rules", {"result.category": category, "result.subcategory": subcategory}),
            "rulings": _count(db, session, "rulings", {"payload.category": category, "payload.subcategory": subcategory}),
            "cash edits": _count(db, session, "cash_edits", {"category": category, "subcategory": subcategory}),
        }
    return counts


def _refuse_if_used(counts: dict[str, int]) -> None:
    if any(counts.values()):
        raise InUse(counts)


def _need_category(db: Database, session: ClientSession, name: str) -> dict:
    doc = db.categories.find_one({"_id": name}, session=session)
    if doc is None:
        raise NoSuchName("category")
    return doc


def _pair_exists(db: Database, session: ClientSession, category: str, name: str) -> bool:
    declared = _count(db, session, "subcategories", {"_id": f"{category}|{name}"})
    return bool(declared or any(_uses(db, session, category, name).values()))


def _record(store: MongoStore, session: ClientSession, action: str, target: str, old: object, new: object) -> None:
    """Write one `changes` document for a change made in the app, in the caller's transaction."""
    doc = {
        "_id": ObjectId(), "at": now_ms(), "who": store.who, "action": action, "target": target, "old": old, "new": new,
    }
    check_change(doc)
    store.db.changes.insert_one(doc, session=session)


def _append_change(
    db: Database, session: ClientSession, category: str, subcategory: str | None, new_category: str | None,
    new_subcategory: str | None,
) -> None:
    # Every caller moved the version first, so two edits cannot pick the same seq: one conflicts and runs again.
    top = db.name_changes.find_one({}, sort=[("_id", -1)], session=session)
    seq = (top["_id"] if top else 0) + 1
    db.name_changes.insert_one(
        {
            "_id": seq, "seq": seq, "category": category, "subcategory": subcategory, "new_category": new_category,
            "new_subcategory": new_subcategory, "created_at": _now(),
        },
        session=session,
    )


def _move_name_rows(
    db: Database, session: ClientSession, category: str, subcategory: str | None, new_category: str,
    new_subcategory: str | None,
) -> None:
    """Rewrite a name in ledger rows, cash edits, rules, rulings and plan lines (plan lines get a new id)."""
    pair = subcategory is not None
    ledger = {"category": category, **({"subcategory": subcategory} if pair else {})}
    rule_q = {"result.category": category, **({"result.subcategory": subcategory} if pair else {})}
    ruling_q = {"payload.category": category, **({"payload.subcategory": subcategory} if pair else {})}
    set_ledger = {"category": new_category, **({"subcategory": new_subcategory} if pair else {})}
    set_rule = {"result.category": new_category, **({"result.subcategory": new_subcategory} if pair else {})}
    set_ruling = {"payload.category": new_category, **({"payload.subcategory": new_subcategory} if pair else {})}
    db.ledger_entries.update_many(ledger, {"$set": set_ledger}, session=session)
    _move_name_cells(db, session, ledger, set_ledger)
    db.cash_edits.update_many(ledger, {"$set": set_ledger}, session=session)
    db.rules.update_many(rule_q, {"$set": set_rule}, session=session)
    db.rulings.update_many(ruling_q, {"$set": set_ruling}, session=session)
    for old in list(db.plan_lines.find(ledger, session=session, batch_size=_ONE_PAGE)):
        category = new_category
        sub = new_subcategory if pair else old["subcategory"]
        new_id = f"{old['budget_month']}|{category}|{sub}|{old['currency']}"
        db.plan_lines.insert_one({**old, "_id": new_id, "id": new_id, "category": category, "subcategory": sub}, session=session)
        db.plan_lines.delete_one({"_id": old["_id"]}, session=session)


def _move_name_cells(db: Database, session: ClientSession, match: dict, renamed: dict) -> None:
    """Rewrite a name in the month totals and sort their cells again, as a rebuild would store them.

    A month without the name is not written.
    """
    for month in list(db.month_totals.find({"cells": {"$elemMatch": match}}, session=session, batch_size=_ONE_PAGE)):
        cells = [cell | renamed if match.items() <= cell.items() else cell for cell in month["cells"]]
        cells.sort(key=lambda c: cell_order(c["category"], c["subcategory"] or None, c["currency"]))
        db.month_totals.update_one({"_id": month["_id"]}, {"$set": {"cells": cells}}, session=session)


def _is_investment_name(db: Database, session: ClientSession, category: str, name: str) -> bool:
    return category == investment.CATEGORY and _count(db, session, "accounts", {"kind": "investment", "name": name}) > 0


def _refuse_investment_name(db: Database, session: ClientSession, category: str, name: str) -> None:
    if _is_investment_name(db, session, category, name):
        raise NamedInCode(f"{name} is an investment account, its name can't change here")


def add_category(store: MongoStore, name: str) -> None:

    def body(session: ClientSession) -> None:
        if _count(store.db, session, "categories", {"_id": name}):
            raise NameTaken("already exists")
        store.db.categories.insert_one(
            {"_id": name, "name": name, "colour": None, "created_by": "operator"}, session=session
        )
        store.db.name_changes.delete_many(
            {"category": name, "subcategory": None, "new_category": None}, session=session
        )
        _record(store, session, "category.add", name, None, name)

    _write_input(store, body)


def rename_category(store: MongoStore, old: str, new: str) -> None:
    db = store.db

    def body(session: ClientSession) -> None:
        doc = _need_category(db, session, old)
        if old in FIXED_CATEGORIES:
            raise NamedInCode("named in code")
        if _count(db, session, "categories", {"_id": new}):
            raise NameTaken("already exists")
        db.categories.insert_one({**doc, "_id": new, "name": new}, session=session)
        db.categories.delete_one({"_id": old}, session=session)
        for sub in list(db.subcategories.find({"category": old}, session=session, batch_size=_ONE_PAGE)):
            db.subcategories.insert_one(
                {**sub, "_id": f"{new}|{sub['name']}", "category": new}, session=session
            )
            db.subcategories.delete_one({"_id": sub["_id"]}, session=session)
        _move_name_rows(db, session, old, None, new, None)
        _append_change(db, session, old, None, new, None)
        _record(store, session, "category.rename", old, old, new)

    _write_input(store, body)


def remove_category(store: MongoStore, name: str) -> None:
    db = store.db

    def body(session: ClientSession) -> None:
        _need_category(db, session, name)
        if name in FIXED_CATEGORIES:
            raise NamedInCode("named in code")
        _refuse_if_used(_uses(db, session, name))
        db.categories.delete_one({"_id": name}, session=session)
        _append_change(db, session, name, None, None, None)
        _record(store, session, "category.remove", name, name, None)

    _write_input(store, body)


def add_subcategory(store: MongoStore, category: str, name: str) -> None:
    db = store.db

    def body(session: ClientSession) -> None:
        _need_category(db, session, category)
        if category == debt.CATEGORY:
            raise NamedInCode(_DEBT_PEOPLE)
        if _pair_exists(db, session, category, name):
            raise NameTaken("already exists")
        db.subcategories.insert_one(
            {"_id": f"{category}|{name}", "category": category, "name": name, "created_at": _now()}, session=session
        )
        _record(store, session, "subcategory.add", f"{category}|{name}", None, name)

    _write_input(store, body)


def rename_subcategory(store: MongoStore, category: str, old: str, new: str) -> None:
    db = store.db

    def body(session: ClientSession) -> None:
        _need_category(db, session, category)
        if not _pair_exists(db, session, category, old):
            raise NoSuchName("subcategory")
        if category == debt.CATEGORY:
            raise NamedInCode(_DEBT_PEOPLE)
        _refuse_investment_name(db, session, category, old)
        if _pair_exists(db, session, category, new) or _is_investment_name(db, session, category, new):
            raise NameTaken("already exists")
        declared = db.subcategories.find_one({"_id": f"{category}|{old}"}, session=session)
        if declared is not None:
            db.subcategories.insert_one({**declared, "_id": f"{category}|{new}", "name": new}, session=session)
            db.subcategories.delete_one({"_id": declared["_id"]}, session=session)
        _move_name_rows(db, session, category, old, category, new)
        _append_change(db, session, category, old, category, new)
        _record(store, session, "subcategory.rename", f"{category}|{old}", old, new)

    _write_input(store, body)


def remove_subcategory(store: MongoStore, category: str, name: str) -> None:
    db = store.db

    def body(session: ClientSession) -> None:
        _need_category(db, session, category)
        if not _pair_exists(db, session, category, name):
            raise NoSuchName("subcategory")
        if category == debt.CATEGORY:
            raise NamedInCode(_DEBT_PEOPLE)
        _refuse_investment_name(db, session, category, name)
        _refuse_if_used(_uses(db, session, category, name))
        db.subcategories.delete_one({"_id": f"{category}|{name}"}, session=session)
        _record(store, session, "subcategory.remove", f"{category}|{name}", name, None)

    _write_input(store, body)


def load_subcategories(store: MongoStore) -> tuple[tuple[str, str, datetime], ...]:
    """Declared subcategories, sorted by (category, name); `created_at` is naive UTC."""
    docs = store.db.subcategories.find()
    return tuple(sorted(((d["category"], d["name"], d["created_at"]) for d in docs), key=lambda t: t[:2]))


_IMPORTED_OVERRIDES = {"created_by": "import", "_id": {"$regex": "^override:"}}


def imported_override_count(store: MongoStore) -> int:
    return store.db.rulings.count_documents(_IMPORTED_OVERRIDES)


def adopt_imported_overrides(store: MongoStore) -> int:

    def body(session: ClientSession) -> int:
        result = store.db.rulings.update_many(_IMPORTED_OVERRIDES, {"$set": {"created_by": "operator"}}, session=session)
        return result.modified_count

    return _write_input(store, body)


def _plain(d: dict) -> dict:
    d.pop("_id", None)
    return {k: (str(v.to_decimal()) if isinstance(v, Decimal128) else v) for k, v in d.items()}


def check_stored_inputs(store: MongoStore, session: ClientSession) -> None:
    """Raise StoreRefused when the input collections, as this session sees them, break a constraint."""
    _check_stored(store, INPUT_COLLECTIONS, session)


def _check_stored(store: MongoStore, collections: Iterable[str], session: ClientSession) -> None:
    check_inputs({
        c: [_from_document(c, d) | {"_id": d["_id"]} for d in store.db[c].find({}, session=session, batch_size=_ONE_PAGE)]
        for c in collections
    })


def ledger_entry_docs(store: MongoStore) -> list[dict]:
    """Every ledger_entries document without _id, money values as str(Decimal)."""
    return [_plain(d) for d in store.db.ledger_entries.find({})]


def stored_accounts(store: MongoStore) -> tuple[Account, ...]:
    """The stored accounts, sorted by id, read in one transaction."""
    with store.client.start_session() as session, session.start_transaction():
        return _accounts(store, session)


def _accounts(store: MongoStore, session: ClientSession) -> tuple[Account, ...]:
    rows = _read_rows(store, "accounts", session)
    return tuple(_account(r) for r in _sorted_by(rows, "id"))


def month_summary_docs(store: MongoStore) -> list[dict]:
    return [_plain(d) for d in store.db.month_summaries.find({})]


def _refuse_unknown_transaction(db: Database, session: ClientSession, transaction_id: str) -> None:
    if not _count(db, session, "transactions", {"_id": transaction_id}):
        raise NoSuchTransaction(transaction_id)


def _category_rulings(db: Database, session: ClientSession, transaction_id: str) -> list[dict]:
    return list(db.rulings.find({"transaction_id": transaction_id, "kind": "category"}, session=session, batch_size=_ONE_PAGE))


def _refuse_uncategorizable(db: Database, session: ClientSession, transaction_id: str) -> None:
    """ImportedRuling when an import ruling owns the category; NotCategorizable when the row cannot take one."""
    owners = {r["created_by"] for r in _category_rulings(db, session, transaction_id)}
    if "import" in owners:
        raise ImportedRuling(transaction_id)
    entries = list(db.ledger_entries.find({"transaction_id": transaction_id}, session=session, batch_size=_ONE_PAGE))
    whole_row = len(entries) == 1 and entries[0]["part"] == 0
    status, decided_by = (entries[0]["status"], entries[0]["decided_by"]) if entries else ("", None)
    owner = "operator" if owners else None
    if not category_flags(whole_row, status, decided_by, owner)[0]:
        raise NotCategorizable(transaction_id)


def _refuse_unknown_names(db: Database, session: ClientSession, category: str, subcategory: str | None) -> None:
    if not _count(db, session, "categories", {"_id": category}):
        raise NoSuchName("category")
    if subcategory is None:
        return
    if not _pair_exists(db, session, category, subcategory):
        raise NoSuchName("subcategory")


def refuse_category_edit(store: MongoStore, transaction_id: str) -> None:
    """NoSuchTransaction, ImportedRuling or NotCategorizable when the transaction cannot take a category edit."""
    with store.client.start_session() as session, session.start_transaction():
        _refuse_unknown_transaction(store.db, session, transaction_id)
        _refuse_uncategorizable(store.db, session, transaction_id)


def refuse_unknown_names(store: MongoStore, category: str, subcategory: str | None) -> None:
    with store.client.start_session() as session, session.start_transaction():
        _refuse_unknown_names(store.db, session, category, subcategory)


class LoadLost(Exception):
    """The run isn't the one that is going any more, so it may write nothing."""

    def __init__(self) -> None:
        super().__init__("another run took over this load")


class BankLoadGoing(Exception):
    def __init__(self) -> None:
        super().__init__("a load is going")


class NotHeld(Exception):
    def __init__(self) -> None:
        super().__init__("not held")


@dataclass(frozen=True)
class BankLoad:
    """The document `bank_load` of build_state: the lock, the progress, the marks and the rows held aside."""

    run: str
    state: str  # starting, going, done, failed
    by: str  # button, schedule
    started_at: datetime | None = None
    ended_at: datetime | None = None
    alive_until: datetime | None = None
    doing: str | None = None  # statement, balances, save
    step: int | None = None
    steps: int | None = None
    share: float | None = None
    grew: bool = False
    left: int | None = None  # requests left on the token that has the most of them
    error: str | None = None
    error_token: str | None = None  # the setting's name of a refused token
    added: int | None = None
    changed: int | None = None
    balances_ok: bool | None = None
    differences: int | None = None
    last_ok_at: datetime | None = None
    marks: Mapping[str, datetime] = field(default_factory=dict)  # by account id
    held: tuple[tuple[Transaction, str], ...] = ()  # (row, reason)


_LOAD = "bank_load"  # the _id of the document
LOAD_LEASE = timedelta(minutes=5)  # how long a run is alive after its last word
START_LEASE = timedelta(minutes=3)  # how long a started job has to take over
_LOAD_TIMES = ("started_at", "ended_at", "alive_until", "last_ok_at")
_LOAD_CLEARED = (  # what a new run starts without
    "ended_at", "doing", "step", "steps", "share", "left", "error", "error_token", "added", "changed", "balances_ok",
    "differences",
)


def _utc(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=UTC)


def _load_fields(changed: Mapping[str, object]) -> dict:
    """The fields as they are stored: times without a zone, marks and held rows as lists, no id as a field name."""
    found = {name: _instant(value) if name in _LOAD_TIMES else value for name, value in changed.items()}
    if "marks" in found:
        found["marks"] = [{"account_id": i, "at": _instant(at)} for i, at in found["marks"].items()]
    if "held" in found:
        found["held"] = [
            {"row": _to_document("transactions", asdict(row)), "reason": reason} for row, reason in found["held"]
        ]
    return found


def _bank_load(doc: dict) -> BankLoad:
    values = {name: value for name, value in doc.items() if name != "_id"}
    values.update({name: _utc(values.get(name)) for name in _LOAD_TIMES})
    values["marks"] = {mark["account_id"]: _utc(mark["at"]) for mark in doc.get("marks", ())}
    values["held"] = tuple(
        (_transaction(_from_document("transactions", one["row"])), one["reason"]) for one in doc.get("held", ())
    )
    return BankLoad(**values)


def load_bank_load(store: MongoStore) -> BankLoad | None:
    """The document of the load, None before the first one; times come back in UTC."""
    doc = store.db.build_state.find_one({"_id": _LOAD})
    return None if doc is None else _bank_load(doc)


def _alive(old: dict, now: datetime) -> bool:
    """Whether the document is of a run that still holds the lock."""
    return old.get("state") in ("starting", "going") and old["alive_until"] > _instant(now)


def _new_run(old: dict, now: datetime, *, run: str, by: str, state: str, lease: timedelta) -> dict:
    """The document of a new run, made from the old one."""
    kept = {name: old[name] for name in ("marks", "held", "last_ok_at") if name in old}
    return {
        "_id": _LOAD, "marks": [], "held": [], "last_ok_at": None, **kept, **dict.fromkeys(_LOAD_CLEARED),
        **_load_fields({"started_at": now, "alive_until": now + lease}),
        "run": run, "state": state, "by": by, "grew": False,
    }


def _taken(old: dict, run: str, now: datetime) -> dict | None:
    """The document of the job's run; None while another run is going and alive."""
    alive = _alive(old, now)
    if alive and old["state"] == "going":
        return None
    return _new_run(
        old, now, run=old["run"] if alive else run, by=old["by"] if alive else "schedule",
        state="going", lease=LOAD_LEASE)


def take_bank_load(store: MongoStore, *, run: str, now: datetime) -> BankLoad | None:
    """Take the lock for `run`, or for the run that is starting; None while another run is going and alive."""

    def body(session: ClientSession) -> dict | None:
        doc = _taken(store.db.build_state.find_one({"_id": _LOAD}, session=session) or {}, run, now)
        if doc is not None:
            store.db.build_state.replace_one({"_id": _LOAD}, doc, upsert=True, session=session)
        return doc

    taken = _in_transaction(store, body)  # a write conflict reads again
    return None if taken is None else _bank_load(taken)


def start_bank_load(store: MongoStore, *, run: str, now: datetime) -> BankLoad | None:
    """The button's lock; None while a run is starting or going and alive."""

    def body(session: ClientSession) -> dict | None:
        old = store.db.build_state.find_one({"_id": _LOAD}, session=session) or {}
        if _alive(old, now):
            return None
        doc = _new_run(old, now, run=run, by="button", state="starting", lease=START_LEASE)
        store.db.build_state.replace_one({"_id": _LOAD}, doc, upsert=True, session=session)
        _record(store, session, "bank.load", run, None, None)
        return doc

    started = _in_transaction(store, body)
    return None if started is None else _bank_load(started)


def refuse_bank_start(store: MongoStore, run: str, *, now: datetime) -> None:
    """Write `not_started` on the run that is still starting."""
    fields = _load_fields({"state": "failed", "error": "not_started", "ended_at": now})
    _in_transaction(store, lambda session: store.db.build_state.update_one(
        {"_id": _LOAD, "run": run, "state": "starting"}, {"$set": fields}, session=session))


def load_token_person(store: MongoStore, token_env: str) -> str | None:
    """The display name of the owner of an account with this token setting."""
    account = store.db.accounts.find_one({"token_env": token_env}, {"owner": 1})
    person = account and store.db.owners.find_one({"_id": account["owner"]}, {"display": 1})
    return person["display"] if person else None


def step_bank_load(
    store: MongoStore, run: str, fields: Mapping[str, object], *, session: ClientSession | None = None
) -> None:
    """Update the document of `run` while it is going, or raise LoadLost."""
    found = store.db.build_state.update_one(
        {"_id": _LOAD, "run": run, "state": "going"}, {"$set": _load_fields(fields)}, session=session
    )
    if not found.matched_count:
        raise LoadLost


def _held_row(doc: dict, transaction_id: str, now: datetime) -> dict:
    """The stored row a person may answer for in the document of the load."""
    if _alive(doc, now):
        raise BankLoadGoing
    for one in doc.get("held", ()):
        if one["row"]["_id"] == transaction_id and one["reason"] == "no_second_side":
            return one["row"]
    raise NotHeld


def find_held(store: MongoStore, transaction_id: str, *, now: datetime) -> Transaction:
    """The held row with no second side; BankLoadGoing while a run holds the lock, else NotHeld."""
    doc = store.db.build_state.find_one({"_id": _LOAD}) or {}
    return _transaction(_from_document("transactions", _held_row(doc, transaction_id, now)))


def take_from_held(
    store: MongoStore, transaction_id: str, new: object, *, now: datetime, session: ClientSession
) -> None:
    """Take the row out of `held` and record it, with the checks of `find_held` in the caller's transaction."""
    doc = store.db.build_state.find_one({"_id": _LOAD}, session=session) or {}
    _held_row(doc, transaction_id, now)
    store.db.build_state.update_one({"_id": _LOAD}, {"$pull": {"held": {"row._id": transaction_id}}}, session=session)
    _record(store, session, "bank.held", transaction_id, None, new)


def now_ms() -> datetime:
    now = _now()
    return now.replace(microsecond=now.microsecond // 1000 * 1000)  # Mongo keeps milliseconds


def _next_seq(collection, session: ClientSession) -> int:
    # The number is picked after the version moved, so two changes can't take the same one.
    top = collection.find_one({}, sort=[("_id", -1)], session=session)
    return (top["_id"] if top else 0) + 1


def _ledger_values(db: Database, session: ClientSession, transaction_id: str) -> dict:
    entry = db.ledger_entries.find_one({"transaction_id": transaction_id}, sort=[("part", ASCENDING)], session=session)
    if entry is None:
        return {"category": None, "subcategory": None, "decided_by": None}
    return {"category": entry["category"], "subcategory": entry["subcategory"] or None, "decided_by": entry["decided_by"]}


def _append_ruling_change(
    store: MongoStore, session: ClientSession, transaction_id: str, old: dict | None, new: dict | None
) -> RulingChange:
    db = store.db
    seq = _next_seq(db.ruling_changes, session)
    created_at = now_ms()
    doc = {
        "_id": seq, "seq": seq, "transaction_id": transaction_id, "old": old, "new": new, "source": "app",
        "created_at": created_at, "who": store.who,
    }
    check_ruling_change(doc)
    db.ruling_changes.insert_one(doc, session=session)
    return RulingChange(seq, transaction_id, old, new, "app", created_at, store.who)


def _category_of(values: dict) -> dict | None:
    """The category and subcategory of ledger values as a `changes` document holds them, None without a category."""
    if values["category"] is None:
        return None
    return {"category": values["category"], "subcategory": values["subcategory"]}


def set_category_ruling(
    store: MongoStore, transaction_id: str, category: str, subcategory: str | None, *, session: ClientSession
) -> RulingChange:
    """Replace the transaction's category rulings with an operator one and log the change, in the caller's transaction."""
    db = store.db
    _refuse_unknown_transaction(db, session, transaction_id)
    _refuse_uncategorizable(db, session, transaction_id)
    _refuse_unknown_names(db, session, category, subcategory)
    old = _ledger_values(db, session, transaction_id)
    ruled_already = any(
        r["created_by"] == "operator" and r["payload"]["category"] == category
        and r["payload"].get("subcategory") == subcategory
        for r in _category_rulings(db, session, transaction_id)
    )
    db.rulings.delete_many({"transaction_id": transaction_id, "kind": "category"}, session=session)
    db.rulings.insert_one(
        _to_document("rulings", {
            "id": f"category:{transaction_id}", "transaction_id": transaction_id, "kind": "category",
            "payload": {"category": category, "subcategory": subcategory, "note": None},
            "created_by": "operator", "created_at": _now(),
        }),
        session=session,
    )
    new = {"category": category, "subcategory": subcategory}
    if not ruled_already:
        _record(store, session, "transaction.category", transaction_id, _category_of(old), new)
    return _append_ruling_change(store, session, transaction_id, old, new)


def clear_category_ruling(store: MongoStore, transaction_id: str, *, session: ClientSession) -> RulingChange:
    """Delete the transaction's operator category ruling and log it with new null; NoRuling when there is none."""
    db = store.db
    _refuse_unknown_transaction(db, session, transaction_id)
    _refuse_uncategorizable(db, session, transaction_id)
    if not _category_rulings(db, session, transaction_id):
        raise NoRuling(transaction_id)
    old = _ledger_values(db, session, transaction_id)
    db.rulings.delete_many({"transaction_id": transaction_id, "kind": "category"}, session=session)
    _record(store, session, "transaction.category", transaction_id, _category_of(old), None)
    return _append_ruling_change(store, session, transaction_id, old, None)


def load_transaction_rows(store: MongoStore, transaction_id: str) -> tuple[StoredRow, ...]:
    query = {"transaction_id": transaction_id}
    return tuple(_stored_row(d) for d in store.db.ledger_entries.find(query, {"time": 0}))


def load_waiting_rows(store: MongoStore) -> tuple[StoredRow, ...]:
    """The rows of the salaries no month is given to yet."""
    return tuple(_stored_row(d) for d in store.db.ledger_entries.find({"status": "waiting"}, {"time": 0}))


def load_income_account_ids(store: MongoStore) -> frozenset[str]:
    return frozenset(d["_id"] for d in store.db.accounts.find({"role": "income"}, {"_id": 1}))


def _answer_rulings(transaction_id: str) -> dict:
    """The filter for the month of a salary and the day of its whole row."""
    whole_day = {"kind": "counted_on", "payload.part": None}
    return {"transaction_id": transaction_id, "$or": [{"kind": "attribute"}, whole_day]}


def load_salary_answer(
    store: MongoStore, transaction_id: str, *, session: ClientSession | None = None
) -> tuple[str, date | None] | None:
    """(budget month, the day it counts from when that is stored), None for a salary with no month."""
    found = {r["kind"]: r["payload"] for r in store.db.rulings.find(_answer_rulings(transaction_id), session=session)}
    if "attribute" not in found:
        return None
    return found["attribute"]["budget_month"], parse_day(found.get("counted_on", {}).get("date"))


def _salary_history(
    store: MongoStore, session: ClientSession, transaction_id: str
) -> tuple[date, dict | None]:
    """The salary's own day and its answer as the histories hold it."""
    own = _date(store.db.transactions.find_one({"_id": transaction_id}, session=session)["date"])
    answer = load_salary_answer(store, transaction_id, session=session)
    if answer is None:
        return own, None
    return own, {"budget_month": answer[0], "start": (answer[1] or own).isoformat()}


def set_salary_month(
    store: MongoStore, transaction_id: str, month: str, start: date | None, *, session: ClientSession
) -> RulingChange | None:
    """Store the operator's month and day and log the change; None when that answer is stored already."""
    own, old = _salary_history(store, session, transaction_id)
    new = {"budget_month": month, "start": (start or own).isoformat()}
    if old == new:
        return None
    rulings = [("attribute", {"budget_month": month})]
    if start is not None:
        rulings.append(("counted_on", {"date": start.isoformat(), "part": None}))
    store.db.rulings.delete_many(_answer_rulings(transaction_id), session=session)
    for kind, payload in rulings:
        store.db.rulings.insert_one(
            _to_document("rulings", {
                "id": f"{kind}:{transaction_id}", "transaction_id": transaction_id, "kind": kind, "payload": payload,
                "created_by": "operator", "created_at": _now(),
            }),
            session=session,
        )
    _record(store, session, "transaction.month", transaction_id, old, new)
    return _append_ruling_change(store, session, transaction_id, old, new)


def clear_salary_month(store: MongoStore, transaction_id: str, *, session: ClientSession) -> RulingChange:
    """Delete the month and the day of a salary and log it with new null, in the caller's transaction."""
    _, old = _salary_history(store, session, transaction_id)
    store.db.rulings.delete_many(_answer_rulings(transaction_id), session=session)
    _record(store, session, "transaction.month", transaction_id, old, None)
    return _append_ruling_change(store, session, transaction_id, old, None)


_CANNOT_LEAVE_OUT = "this transaction can't be left out"
# the rulings that have to be removed before a mark, in the order they are looked up
_ENTRY_KINDS = ("split", "reimbursement", "debt", "white_card", "counted_on")


def _has_rows(db: Database, session: ClientSession, transaction_id: str) -> bool:
    """Is there a ledger entry; a transfer or cash edit row has one and no transaction."""
    return bool(_count(db, session, "ledger_entries", {"transaction_id": transaction_id}))


def _mark(db: Database, session: ClientSession, transaction_id: str) -> dict | None:
    return db.rulings.find_one({"_id": f"{OPERATOR_MARK}{transaction_id}"}, session=session)


def _refuse_excluded(db: Database, session: ClientSession, transaction_id: str) -> None:
    entries = list(db.ledger_entries.find({"transaction_id": transaction_id}, session=session, batch_size=_ONE_PAGE))
    if entries and all(e["status"] == "excluded" for e in entries):
        raise CannotLeaveOut(f"this transaction is already not counted: {entries[0]['reason']}")


def _refuse_ruled(db: Database, session: ClientSession, transaction_id: str) -> None:
    found = {r["kind"]: r for r in db.rulings.find({"transaction_id": transaction_id}, session=session, batch_size=_ONE_PAGE)}
    for kind in _ENTRY_KINDS:
        if kind in found:
            raise CannotLeaveOut(f"this transaction has a {kind.replace('_', '-')} entry, remove that first")
    if "attribute" in found:
        month = found["attribute"]["payload"]["budget_month"]
        raise CannotLeaveOut(f"this income is set as the income of {month}, it can't be left out")


def _refuse_not_counted(db: Database, session: ClientSession, transaction_id: str) -> None:
    fact = db.transactions.find_one({"_id": transaction_id}, session=session)
    if fact is None:
        if _has_rows(db, session, transaction_id):
            raise CannotLeaveOut(_CANNOT_LEAVE_OUT)
        raise NoSuchTransaction(transaction_id)
    if _mark(db, session, transaction_id):
        raise CannotLeaveOut("already not counted")
    _refuse_excluded(db, session, transaction_id)
    _refuse_ruled(db, session, transaction_id)
    if fact["source"] == "manual":
        raise CannotLeaveOut(_CANNOT_LEAVE_OUT)
    try:
        _refuse_uncategorizable(db, session, transaction_id)
    except NotCategorizable as exc:
        raise CannotLeaveOut(_CANNOT_LEAVE_OUT) from exc


def _need_mark(db: Database, session: ClientSession, transaction_id: str) -> dict:
    """The operator's mark; NoSuchTransaction or Counted when there is none."""
    mark = _mark(db, session, transaction_id)
    if mark is not None:
        return mark
    if not _has_rows(db, session, transaction_id):
        _refuse_unknown_transaction(db, session, transaction_id)
    raise Counted(transaction_id)


def refuse_not_counted(store: MongoStore, transaction_id: str) -> None:
    """NoSuchTransaction or CannotLeaveOut when the transaction cannot be marked as not counted."""
    with store.client.start_session() as session, session.start_transaction():
        _refuse_not_counted(store.db, session, transaction_id)


def refuse_counted_again(store: MongoStore, transaction_id: str) -> None:
    """NoSuchTransaction or Counted when there is no operator mark to undo."""
    with store.client.start_session() as session, session.start_transaction():
        _need_mark(store.db, session, transaction_id)


def set_not_counted(store: MongoStore, transaction_id: str, note: str, *, session: ClientSession) -> RulingChange:
    """Store the operator's mark and log the change, in the caller's transaction."""
    db = store.db
    _refuse_not_counted(db, session, transaction_id)
    old = _ledger_values(db, session, transaction_id)
    db.rulings.insert_one(
        _to_document("rulings", {
            "id": f"{OPERATOR_MARK}{transaction_id}", "transaction_id": transaction_id, "kind": "exclude",
            "payload": {"reason": NOT_COUNTED, "note": note},
            "created_by": "operator", "created_at": _now(),
        }),
        session=session,
    )
    _record(store, session, "transaction.not_counted", transaction_id, None, note)
    return _append_ruling_change(store, session, transaction_id, old, {"not_counted": True, "note": note})


def clear_not_counted(store: MongoStore, transaction_id: str, *, session: ClientSession) -> RulingChange:
    """Delete the operator's mark and log it with new null, in the caller's transaction."""
    db = store.db
    mark = _need_mark(db, session, transaction_id)
    db.rulings.delete_one({"_id": mark["_id"]}, session=session)
    old = {"not_counted": True, "note": mark["payload"]["note"]}
    _record(store, session, "transaction.not_counted", transaction_id, old["note"], None)
    return _append_ruling_change(store, session, transaction_id, old, None)


def load_marked_rows(store: MongoStore) -> tuple[MarkedRow, ...]:
    """The ledger entries of the marked transactions; only their marks and category rulings are read."""
    marks = {
        r["transaction_id"]: r["payload"]["note"]
        for r in store.db.rulings.find({"_id": {"$gte": OPERATOR_MARK, "$lt": OPERATOR_MARK[:-1] + ";"}, "kind": "exclude"})
    }
    if not marks:
        return ()
    of_marked = {"transaction_id": {"$in": list(marks)}}
    categories = {
        r["transaction_id"]: r["payload"]["category"]
        for r in store.db.rulings.find({**of_marked, "kind": "category"})
    }
    return tuple(
        MarkedRow(
            entry=row.entry, description=row.description, comment=row.comment,
            note=marks[row.entry.transaction_id], category=categories.get(row.entry.transaction_id),
        )
        for row in map(_stored_row, store.db.ledger_entries.find(of_marked, {"time": 0}))
    )


def insert_transfer(store: MongoStore, transfer: Transfer, *, session: ClientSession) -> None:
    """Store one transfer in the caller's transaction; it is checked with the owners, accounts, categories and other
    transfers, and a refusal aborts that transaction."""
    doc = _to_document("transfers", {
        "id": transfer.id, "date": transfer.date, "time": transfer.time, "from_account": transfer.from_account,
        "to_account": transfer.to_account, "amount": transfer.amount, "currency": transfer.currency,
        "note": transfer.note, "created_by": "operator", "created_at": transfer.created_at,
    })
    _insert_input(store, "transfers", doc, "transfer.add", session)


def _insert_input(store: MongoStore, collection: str, doc: dict, action: str, session: ClientSession) -> None:
    store.db[collection].insert_one(doc, session=session)
    # The stored rows were checked when written: the new row needs only itself and what it can point to.
    _check_stored(store, ("owners", "accounts", "categories", collection), session)
    _record(store, session, action, doc["_id"], None, doc)


def _delete_input(store: MongoStore, collection: str, doc_id: str, action: str, session: ClientSession) -> None:
    doc = store.db[collection].find_one_and_delete({"_id": doc_id}, session=session)
    if doc is not None:
        _record(store, session, action, doc_id, doc, None)


def delete_transfer(store: MongoStore, transfer_id: str, *, session: ClientSession) -> None:
    _delete_input(store, "transfers", transfer_id, "transfer.remove", session)


def insert_cash_edit(store: MongoStore, edit: CashEdit, *, session: ClientSession) -> None:
    """Store one cash edit; checked and refused as `insert_transfer` is."""
    doc = _to_document("cash_edits", asdict(edit) | {"created_by": "operator"})
    _insert_input(store, "cash_edits", doc, "cash_edit.add", session)


def delete_cash_edit(store: MongoStore, edit_id: str, *, session: ClientSession) -> None:
    """Remove one cash edit."""
    _delete_input(store, "cash_edits", edit_id, "cash_edit.remove", session)


def transaction_exists(store: MongoStore, transaction_id: str) -> bool:
    return bool(store.db.transactions.count_documents({"_id": transaction_id}, limit=1))


def load_ruling_changes(store: MongoStore, transaction_id: str) -> tuple[RulingChange, ...]:
    return tuple(
        RulingChange(d["_id"], d["transaction_id"], d["old"], d["new"], d["source"], d["created_at"], d.get("who"))
        for d in store.db.ruling_changes.find({"transaction_id": transaction_id}).sort("_id", ASCENDING)
    )


def load_name_changes(store: MongoStore) -> tuple[NameChange, ...]:
    return tuple(
        NameChange(d["_id"], d["category"], d["subcategory"], d["new_category"], d["new_subcategory"])
        for d in store.db.name_changes.find().sort("_id", ASCENDING)
    )


def to_document(collection: str, row: dict) -> StoredDocument:
    """The input row as it is stored."""
    return StoredDocument(collection, _to_document(collection, row))


def stored_documents(
    store: MongoStore, wanted: Iterable[tuple[str, dict]], *, session: ClientSession | None = None
) -> tuple[StoredDocument, ...]:
    """The documents that match any (collection, equality filter), _id included, sorted by collection and _id."""
    found = {
        (collection, d["_id"]): d
        for collection, query in wanted
        for d in store.db[collection].find(query, session=session, batch_size=_ONE_PAGE)
    }
    return tuple(StoredDocument(key[0], found[key]) for key in sorted(found))


def replace_documents(
    store: MongoStore, before: Iterable[StoredDocument], after: Iterable[StoredDocument], *, session: ClientSession
) -> None:
    """Delete `before`, insert `after` and check every input collection, in the caller's transaction."""
    for d in before:
        store.db[d.collection].delete_one({"_id": d.document["_id"]}, session=session)
    for d in after:
        store.db[d.collection].insert_one(dict(d.document), session=session)
    check_stored_inputs(store, session)


def _sides(documents: Iterable[StoredDocument]) -> list[dict]:
    return [{"collection": d.collection, "document": d.document} for d in documents]


def _entry_change(doc: dict) -> EntryChange:
    before, after = (tuple(StoredDocument(d["collection"], d["document"]) for d in doc[s]) for s in ("before", "after"))
    return EntryChange(doc["seq"], doc["kind"], doc["key"], before, after, doc["created_at"])


def append_entry_change(
    store: MongoStore, *, kind: str, key: str, before: Iterable[StoredDocument], after: Iterable[StoredDocument],
    session: ClientSession,
) -> EntryChange:
    """Log one change of an entry under the next number, in the caller's transaction."""
    seq = _next_seq(store.db.entry_changes, session)
    doc = {
        "_id": seq, "seq": seq, "kind": kind, "key": key, "before": _sides(before), "after": _sides(after),
        "source": "command", "created_at": now_ms(),
    }
    check_entry_change(doc)
    store.db.entry_changes.insert_one(doc, session=session)
    return _entry_change(doc)


def load_entry_changes(store: MongoStore) -> list[EntryChange]:
    """Every change of an entry, newest first."""
    return [_entry_change(d) for d in store.db.entry_changes.find().sort("_id", -1)]
