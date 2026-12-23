"""Entries with no screen: set, remove, undo, list and log them.

An entry is a set of stored documents. A kind gives its parser, the filters that find the documents of a key and the
way back to JSON; everything else is the same for all kinds.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from moneyflow.core.model import EntryChange, Inputs, StoredDocument
from moneyflow.services.change import Proposed, no_check
from moneyflow.storage import store

_Propose = Callable[[Inputs], Proposed[EntryChange]]
_Documents = tuple[StoredDocument, ...]


class EntryRefused(ValueError):
    """An entry or a change of it that is not accepted."""


@dataclass(frozen=True)
class _Kind:
    parse: Callable[[object, datetime, Inputs], tuple[str, _Documents]]  # raw JSON -> key and new documents
    wanted: Callable[[str | None], Sequence[tuple[str, dict]]]  # filters for one key, or for all with None
    entries: Callable[[_Documents], dict[str, dict]]  # stored documents -> entry as JSON, by key


def _fields(raw: object, fields: dict[str, tuple[type, bool]]) -> dict:
    """Every field of `fields` (name -> type, required), None for an absent optional one."""
    if not isinstance(raw, dict):
        raise EntryRefused("the entry is not a JSON object")
    unknown = sorted(set(raw) - set(fields))
    if unknown:
        raise EntryRefused(f"unknown field: {', '.join(unknown)}")
    for name, (expected, required) in fields.items():
        value = raw.get(name)
        if value is None and required:
            raise EntryRefused(f"missing field: {name}")
        if value is not None and type(value) is not expected:
            raise EntryRefused(f"wrong type of field: {name}")
    return {name: raw.get(name) for name in fields}


def _ruling(ruling_id: str, transaction_id: str, kind: str, payload: dict, now: datetime) -> StoredDocument:
    return store.to_document("rulings", {
        "id": ruling_id, "transaction_id": transaction_id, "kind": kind, "payload": payload,
        "created_by": "operator", "created_at": now,
    })


def _white_card(raw: object, now: datetime, inputs: Inputs) -> tuple[str, _Documents]:
    entry = _fields(raw, {"transaction": (str, True), "category": (str, False), "subcategory": (str, False)})
    key, category, subcategory = entry["transaction"], entry["category"], entry["subcategory"]
    if all(t.id != key for t in inputs.transactions):
        raise EntryRefused(f"unknown transaction: {key}")
    if category is None and subcategory is not None:
        raise EntryRefused("missing field: category")
    if category is not None and category not in inputs.categories:
        raise EntryRefused("unknown category")
    documents = [_ruling(f"white_card:{key}", key, "white_card", {}, now)]
    if category is not None:
        payload = {"category": category, "subcategory": subcategory, "note": None}
        documents.append(_ruling(f"category:{key}", key, "category", payload, now))
    return key, tuple(documents)


def _white_card_wanted(key: str | None) -> list[tuple[str, dict]]:
    one = {} if key is None else {"transaction_id": key}
    return [("rulings", one | {"kind": kind}) for kind in ("white_card", "category")]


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


def _stub_parse(raw: object, now: datetime, inputs: Inputs) -> tuple[str, _Documents]:
    return "stub", ()


_STUB = _Kind(_stub_parse, lambda key: [], lambda documents: {})


_KINDS = {
    "white-card": _Kind(_white_card, _white_card_wanted, _white_cards),
    **dict.fromkeys(("split", "debt", "reimbursement", "month", "counted-on", "exclude"), _STUB),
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
        key, after = table.parse(raw, store.now_ms(), inputs)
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
    return [found[key] for key in sorted(found)]


def log(conn: store.Connection) -> list[EntryChange]:
    """Every change, newest first."""
    return store.load_entry_changes(conn)
