"""Entries with no screen: set, remove, undo, list and log them.

An entry is a set of stored documents. A kind gives its parser, the filters that find the documents of a key and the
way back to JSON; everything else is the same for all kinds.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from moneyflow.core.cycles import parse_day
from moneyflow.core.kinds import debt
from moneyflow.core.model import EntryChange, Inputs, StoredDocument
from moneyflow.core.names import NoSuchName
from moneyflow.services.change import Proposed, no_check
from moneyflow.storage import store

_Propose = Callable[[Inputs], Proposed[EntryChange]]
_Documents = tuple[StoredDocument, ...]
_EXCLUDE_REASONS = ("cross-owner-unpaired", "internal-transfer", "credit-drawdown")  # not the app's own mark
_MONEY = re.compile(r"[0-9]+(\.[0-9]{1,2})?")
_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")


class EntryRefused(ValueError):
    """An entry or a change of it that is not accepted."""


@dataclass(frozen=True)
class _Kind:
    parse: Callable[[object, datetime, Inputs, store.Connection], tuple[str, _Documents]]  # JSON -> key, documents
    wanted: Callable[[str | None], Sequence[tuple[str, dict]]]  # filters for one key, or for all with None
    entries: Callable[[_Documents], dict[str, dict]]  # stored documents -> entry as JSON, by key


def _fields(raw: object, fields: dict[str, tuple[type, bool]], where: str = "") -> dict:
    """Every field of `fields` (name -> type, required), None for an absent optional one.

    `where` goes before each name in a refusal, "parts 2 " for the second part of a split.
    """
    if not isinstance(raw, dict):
        raise EntryRefused(f"{where or 'the entry '}is not a JSON object")
    unknown = sorted(set(raw) - set(fields))
    if unknown:
        raise EntryRefused(f"unknown field: {', '.join(where + name for name in unknown)}")
    for name, (expected, required) in fields.items():
        value = raw.get(name)
        if value is None and required:
            raise EntryRefused(f"missing field: {where}{name}")
        if value is not None and type(value) is not expected:
            raise EntryRefused(f"wrong type of field: {where}{name}")
    return {name: raw.get(name) for name in fields}


def _bad(field: str) -> EntryRefused:
    return EntryRefused(f"bad value of field: {field}")


def _transaction(entry: dict, inputs: Inputs) -> str:
    key = entry["transaction"]
    if all(t.id != key for t in inputs.transactions):
        raise EntryRefused(f"unknown transaction: {key}")
    return key


def _day(value: str, field: str) -> str:
    if parse_day(value) is None:
        raise _bad(field)
    return value


def _money(value: str, field: str) -> str:
    """A positive amount with at most 2 decimals, kept as it was written."""
    if not _MONEY.fullmatch(value) or not Decimal(value):
        raise _bad(field)
    return value


def _names(conn: store.Connection, category: str, subcategory: str | None, where: str = "") -> None:
    """The app's own check of a category and subcategory."""
    try:
        store.refuse_unknown_names(conn, category, subcategory)
    except NoSuchName as missing:
        raise EntryRefused(f"unknown {where}{missing.kind}") from missing


def _ruling(ruling_id: str, transaction_id: str, kind: str, payload: dict, now: datetime) -> StoredDocument:
    return store.to_document("rulings", {
        "id": ruling_id, "transaction_id": transaction_id, "kind": kind, "payload": payload,
        "created_by": "operator", "created_at": now,
    })


def _of_kind(kind: str) -> Callable[[str | None], list[tuple[str, dict]]]:
    """The rulings of one kind, on one transaction or on all."""

    def wanted(key: str | None) -> list[tuple[str, dict]]:
        one = {} if key is None else {"transaction_id": key}
        return [("rulings", one | {"kind": kind})]

    return wanted


def _by_transaction(documents: _Documents) -> dict[str, dict]:
    """Entries of the kinds with one ruling on a transaction, whose payload is the rest of the entry."""
    return {
        r["transaction_id"]: {"transaction": r["transaction_id"], **r["payload"], "created_by": r["created_by"]}
        for r in (d.document for d in documents)
    }


def _white_card(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    entry = _fields(raw, {"transaction": (str, True), "category": (str, False), "subcategory": (str, False)})
    key, category, subcategory = _transaction(entry, inputs), entry["category"], entry["subcategory"]
    if category is None and subcategory is not None:
        raise EntryRefused("missing field: category")
    documents = [_ruling(f"white_card:{key}", key, "white_card", {}, now)]
    if category is not None:
        _names(conn, category, subcategory)
        payload = {"category": category, "subcategory": subcategory, "note": None}
        documents.append(_ruling(f"category:{key}", key, "category", payload, now))
    return key, tuple(documents)


def _white_card_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [*_of_kind("white_card")(key), *_of_kind("category")(key)]


def _white_cards(documents: _Documents) -> dict[str, dict]:
    rulings = [d.document for d in documents]
    categories = {r["transaction_id"]: r["payload"] for r in rulings if r["kind"] == "category"}
    return {
        r["transaction_id"]: {
            "transaction": r["transaction_id"],
            "category": categories.get(r["transaction_id"], {}).get("category"),
            "subcategory": categories.get(r["transaction_id"], {}).get("subcategory"),
            "created_by": r["created_by"],
        }
        for r in rulings
        if r["kind"] == "white_card"
    }


def _part(raw: object, where: str, conn: store.Connection) -> dict:
    fields = {"amount": (str, True), "category": (str, True), "subcategory": (str, False), "label": (str, False),
              "date": (str, False)}
    part = _fields(raw, fields, where)
    _money(part["amount"], f"{where}amount")
    _names(conn, part["category"], part["subcategory"], where)
    if part["date"] is not None:
        _day(part["date"], f"{where}date")
    return part


def _split(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    entry = _fields(raw, {"transaction": (str, True), "parts": (list, True)})
    key = _transaction(entry, inputs)
    if not entry["parts"]:
        raise _bad("parts")
    return key, tuple(
        _ruling(f"split:{key}:{n}", key, "split", _part(part, f"parts {n} ", conn), now)
        for n, part in enumerate(entry["parts"], start=1)
    )


def _part_number(document: StoredDocument) -> int:
    return int(document.document["_id"].rsplit(":", 1)[1])


def _splits(documents: _Documents) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for d in sorted(documents, key=_part_number):
        r = d.document
        key = r["transaction_id"]
        entry = found.setdefault(key, {"transaction": key, "parts": [], "created_by": r["created_by"]})
        entry["parts"].append(dict(r["payload"]))
    return found


def _debt(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    fields = {"transaction": (str, True), "person": (str, True), "kind": (str, True), "note": (str, False)}
    entry = _fields(raw, fields)
    key = _transaction(entry, inputs)
    if entry["person"] not in debt.debt_accounts(inputs):
        raise EntryRefused("unknown person")
    if entry["kind"] not in debt.WANTED_DIRECTION:
        raise _bad("kind")
    payload = {name: entry[name] for name in ("person", "kind", "note")}
    return key, (_ruling(f"debt:{key}", key, "debt", payload, now),)


def _reimbursement(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    entry = _fields(raw, {"transaction": (str, True), "category": (str, True)})
    key = _transaction(entry, inputs)
    _names(conn, entry["category"], None)
    return key, (_ruling(f"reimbursement:{key}", key, "reimbursement", {"category": entry["category"]}, now),)


def _month(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    entry = _fields(raw, {"transaction": (str, True), "budget_month": (str, True)})
    key, month = _transaction(entry, inputs), entry["budget_month"]
    if not _MONTH.fullmatch(month):
        raise _bad("budget_month")
    return key, (_ruling(f"attribute:{key}", key, "attribute", {"budget_month": month}, now),)


def _counted_on(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    entry = _fields(raw, {"transaction": (str, True), "part": (int, False), "date": (str, True)})
    transaction, part = _transaction(entry, inputs), entry["part"]
    if part is not None and part < 1:
        raise _bad("part")
    key = transaction if part is None else f"{transaction}:{part}"
    payload = {"date": _day(entry["date"], "date"), "part": None if part is None else str(part)}
    return key, (_ruling(f"counted_on:{key}", transaction, "counted_on", payload, now),)


def _counted_on_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [("rulings", {"kind": "counted_on"} if key is None else {"_id": f"counted_on:{key}"})]


def _counted_ons(documents: _Documents) -> dict[str, dict]:
    found = {}
    for r in (d.document for d in documents):
        part = r["payload"]["part"]
        found[r["_id"].removeprefix("counted_on:")] = {
            "transaction": r["transaction_id"], "part": None if part is None else int(part),
            "date": r["payload"]["date"], "created_by": r["created_by"],
        }
    return found


def _exclude(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    entry = _fields(raw, {"transaction": (str, True), "reason": (str, True), "note": (str, True)})
    key, reason = _transaction(entry, inputs), entry["reason"]
    if reason not in _EXCLUDE_REASONS:
        raise _bad("reason")
    payload = {"reason": reason, "note": entry["note"]}
    return key, (_ruling(f"exclude:{reason}:{key}", key, "exclude", payload, now),)


def _exclude_wanted(key: str | None) -> list[tuple[str, dict]]:
    """By id or by reason, so a mark made in the app (exclude:operator:TX) is never found."""
    if key is None:
        return [("rulings", {"kind": "exclude", "payload.reason": {"$in": list(_EXCLUDE_REASONS)}})]
    return [("rulings", {"_id": {"$in": [f"exclude:{reason}:{key}" for reason in _EXCLUDE_REASONS]}})]


def _not_built(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, _Documents]:
    """Stub of the kinds that are not written yet."""
    return "", ()


_STUB = _Kind(_not_built, lambda key: [], lambda documents: {})


_KINDS = {
    "rule": _STUB,
    "person": _STUB,
    "account": _STUB,
    "owner": _STUB,
    "white-card": _Kind(_white_card, _white_card_wanted, _white_cards),
    "split": _Kind(_split, _of_kind("split"), _splits),
    "debt": _Kind(_debt, _of_kind("debt"), _by_transaction),
    "reimbursement": _Kind(_reimbursement, _of_kind("reimbursement"), _by_transaction),
    "month": _Kind(_month, _of_kind("attribute"), _by_transaction),
    "counted-on": _Kind(_counted_on, _counted_on_wanted, _counted_ons),
    "exclude": _Kind(_exclude, _exclude_wanted, _by_transaction),
}
KINDS: tuple[str, ...] = tuple(_KINDS)


def _kind(name: str) -> _Kind:
    if name not in _KINDS:
        raise EntryRefused(f"unknown kind: {name}")
    return _KINDS[name]


def _sorted(documents: _Documents) -> _Documents:
    return tuple(sorted(documents, key=lambda d: (d.collection, d.document["_id"])))


def _replacing(
    conn: store.Connection, decide: Callable[[Inputs], tuple[str, str, _Documents, _Documents]]
) -> _Propose:
    """The change that replaces documents and logs it; `decide` gives kind, key, the stored and the new documents.

    It reads the store inside `propose`, so a second try sees what was saved meanwhile.
    """

    def propose(inputs: Inputs) -> Proposed[EntryChange]:
        if store.files_moved_at(conn) is None:
            raise EntryRefused("the account fields are not moved yet, run python -m tools.move_files first")
        kind, key, before, after = decide(inputs)

        def write(session) -> EntryChange:
            store.replace_documents(conn, before, after, session=session)
            return store.append_entry_change(conn, kind=kind, key=key, before=before, after=after, session=session)

        return Proposed(store.with_documents(inputs, before, after), write, no_check)

    return propose


def to_set(conn: store.Connection, kind: str, raw: object) -> _Propose:
    """A change that adds or replaces one entry from its JSON object."""

    def decide(inputs: Inputs) -> tuple[str, str, _Documents, _Documents]:
        table = _kind(kind)
        key, after = table.parse(raw, store.now_ms(), inputs, conn)
        return kind, key, store.stored_documents(conn, table.wanted(key)), _sorted(after)

    return _replacing(conn, decide)


def to_remove(conn: store.Connection, kind: str, key: str) -> _Propose:
    """A change that deletes one entry."""

    def decide(inputs: Inputs) -> tuple[str, str, _Documents, _Documents]:
        table = _kind(kind)
        before = store.stored_documents(conn, table.wanted(key))
        if key not in table.entries(before):
            raise EntryRefused(f"no {kind} entry: {key}")
        return kind, key, before, ()

    return _replacing(conn, decide)


def to_undo(conn: store.Connection, number: int) -> _Propose:
    """A change that puts back what was there before the change with this number."""

    def decide(inputs: Inputs) -> tuple[str, str, _Documents, _Documents]:
        changes = log(conn)
        done = next((c for c in changes if c.seq == number), None)
        if done is None:
            raise EntryRefused(f"no change number {number}")
        before = store.stored_documents(conn, _kind(done.kind).wanted(done.key))
        if before != done.after:
            later = [c.seq for c in changes if (c.kind, c.key) == (done.kind, done.key) and c.seq > number]
            if later:
                raise EntryRefused(f"{done.kind} {done.key} changed later by {later[0]}, undo that first")
            raise EntryRefused(f"{done.kind} {done.key} was changed outside this command")
        return done.kind, done.key, before, done.before

    return _replacing(conn, decide)


def listing(conn: store.Connection, kind: str) -> list[dict]:
    """The stored entries of one kind, each in the shape `to_set` takes, plus `created_by`."""
    table = _kind(kind)
    found = table.entries(store.stored_documents(conn, table.wanted(None)))
    return sorted(found.values(), key=lambda e: (e["transaction"], e.get("part") or 0))


def log(conn: store.Connection) -> list[EntryChange]:
    """Every change, newest first."""
    return store.load_entry_changes(conn)
