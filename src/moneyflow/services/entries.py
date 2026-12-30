"""Entries with no screen: set, remove, undo, list and log them.

An entry is a set of stored documents. A kind gives its parser, the filters that find the documents of a key and the
way back to JSON; everything else is the same for all kinds.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime

from moneyflow.adapters import rates
from moneyflow.core.kinds import debt
from moneyflow.core.model import EntryChange, FxRate, Inputs, StoredDocument
from moneyflow.core.names import InUse
from moneyflow.services.change import Proposed, no_check
from moneyflow.services.entry_checks import (
    Documents, EntryRefused, Kind, bad, day, fields, money, month, names, no_rate, operator_ruling,
)
from moneyflow.services.entry_inputs import INPUT_KINDS
from moneyflow.services.entry_manual import MANUAL
from moneyflow.storage import store



@dataclass(frozen=True)
class EntryProposed(Proposed[EntryChange]):
    """A change of one entry that also says which, for a run that saves nothing."""

    kind: str
    key: str


_Propose = Callable[[Inputs], EntryProposed]
EXCLUDE_REASONS = ("cross-owner-unpaired", "internal-transfer", "credit-drawdown")  # not the app's own mark

def _transaction(entry: dict, inputs: Inputs) -> str:
    key = entry["transaction"]
    if all(t.id != key for t in inputs.transactions):
        raise EntryRefused(f"unknown transaction: {key}")
    return key


def _of_kind(kind: str) -> Callable[[str | None], list[tuple[str, dict]]]:
    """The rulings of one kind, on one transaction or on all."""

    def wanted(key: str | None) -> list[tuple[str, dict]]:
        one = {} if key is None else {"transaction_id": key}
        return [("rulings", one | {"kind": kind})]

    return wanted


def _by_transaction(documents: Documents) -> dict[str, dict]:
    """Entries of the kinds with one ruling on a transaction, whose payload is the rest of the entry."""
    return {
        r["transaction_id"]: {"transaction": r["transaction_id"], **r["payload"], "created_by": r["created_by"]}
        for r in (d.document for d in documents)
    }


def _white_card(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"transaction": (str, True), "category": (str, False), "subcategory": (str, False)})
    key, category, subcategory = _transaction(entry, inputs), entry["category"], entry["subcategory"]
    if category is None and subcategory is not None:
        raise EntryRefused("missing field: category")
    if category is None and store.stored_documents(conn, _of_kind("category")(key)):
        raise EntryRefused("missing field: category, one is stored")
    documents = [operator_ruling(f"white_card:{key}", key, "white_card", {}, now)]
    if category is not None:
        names(conn, category, subcategory)
        payload = {"category": category, "subcategory": subcategory, "note": None}
        documents.append(operator_ruling(f"category:{key}", key, "category", payload, now))
    return key, tuple(documents)


def _white_card_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [*_of_kind("white_card")(key), *_of_kind("category")(key)]


def _white_cards(documents: Documents) -> dict[str, dict]:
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
    table = {"amount": (str, True), "category": (str, True), "subcategory": (str, False), "label": (str, False),
              "date": (str, False)}
    part = fields(raw, table, where)
    money(part["amount"], f"{where}amount")
    names(conn, part["category"], part["subcategory"], where)
    if part["date"] is not None:
        day(part["date"], f"{where}date")
    return part


def _split(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"transaction": (str, True), "parts": (list, True)})
    key = _transaction(entry, inputs)
    if not entry["parts"]:
        raise bad("parts")
    return key, tuple(
        operator_ruling(f"split:{key}:{n}", key, "split", _part(part, f"parts {n} ", conn), now)
        for n, part in enumerate(entry["parts"], start=1)
    )


def _part_number(document: StoredDocument) -> int:
    return int(document.document["_id"].rsplit(":", 1)[1])


def _splits(documents: Documents) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for d in sorted(documents, key=_part_number):
        r = d.document
        key = r["transaction_id"]
        entry = found.setdefault(key, {"transaction": key, "parts": [], "created_by": r["created_by"]})
        entry["parts"].append(dict(r["payload"]))
    return found


def _guard_split(before: Documents, after: Documents, inputs: Inputs, conn: store.Connection) -> None:
    """The number of parts stays while a counted_on ruling names one of them."""
    if len(before) == len(after):
        return
    split = {d.document["transaction_id"] for d in (*before, *after)}
    for r in inputs.rulings:
        if r.kind == "counted_on" and r.transaction_id in split and r.payload.get("part") is not None:
            key = f"{r.transaction_id}:{r.payload['part']}"
            raise EntryRefused(f"the counted-on entry {key} names a part of this split, remove it first")


def _debt(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    table = {"transaction": (str, True), "person": (str, True), "kind": (str, True), "note": (str, False)}
    entry = fields(raw, table)
    key = _transaction(entry, inputs)
    if entry["person"] not in debt.debt_accounts(inputs):
        raise EntryRefused("unknown person")
    if entry["kind"] not in debt.WANTED_DIRECTION:
        raise bad("kind")
    payload = {name: entry[name] for name in ("person", "kind", "note")}
    return key, (operator_ruling(f"debt:{key}", key, "debt", payload, now),)


def _reimbursement(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"transaction": (str, True), "category": (str, True)})
    key = _transaction(entry, inputs)
    names(conn, entry["category"], None)
    return key, (operator_ruling(f"reimbursement:{key}", key, "reimbursement", {"category": entry["category"]}, now),)


def _month(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"transaction": (str, True), "budget_month": (str, True)})
    key = _transaction(entry, inputs)
    payload = {"budget_month": month(entry["budget_month"], "budget_month", inputs.settings)}
    return key, (operator_ruling(f"attribute:{key}", key, "attribute", payload, now),)


def _counted_on(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"transaction": (str, True), "part": (int, False), "date": (str, True)})
    transaction, part = _transaction(entry, inputs), entry["part"]
    if part is not None and part < 1:
        raise bad("part")
    key = transaction if part is None else f"{transaction}:{part}"
    payload = {"date": day(entry["date"], "date"), "part": None if part is None else str(part)}
    return key, (operator_ruling(f"counted_on:{key}", transaction, "counted_on", payload, now),)


def _counted_on_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [("rulings", {"kind": "counted_on"} if key is None else {"_id": f"counted_on:{key}"})]


def _counted_ons(documents: Documents) -> dict[str, dict]:
    found = {}
    for r in (d.document for d in documents):
        part = r["payload"]["part"]
        found[r["_id"].removeprefix("counted_on:")] = {
            "transaction": r["transaction_id"], "part": None if part is None else int(part),
            "date": r["payload"]["date"], "created_by": r["created_by"],
        }
    return found


def _exclude(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"transaction": (str, True), "reason": (str, True), "note": (str, True)})
    key, reason = _transaction(entry, inputs), entry["reason"]
    if reason not in EXCLUDE_REASONS:
        raise EntryRefused(f"{bad('reason')}, it is one of: {', '.join(EXCLUDE_REASONS)}")
    payload = {"reason": reason, "note": entry["note"]}
    return key, (operator_ruling(f"exclude:{reason}:{key}", key, "exclude", payload, now),)


def _exclude_wanted(key: str | None) -> list[tuple[str, dict]]:
    """By id or by reason, so a mark made in the app (exclude:operator:TX) is never found."""
    if key is None:
        return [("rulings", {"kind": "exclude", "payload.reason": {"$in": list(EXCLUDE_REASONS)}})]
    return [("rulings", {"_id": {"$in": [f"exclude:{reason}:{key}" for reason in EXCLUDE_REASONS]}})]


_KINDS = {
    **INPUT_KINDS,
    "manual": MANUAL,
    "white-card": Kind(_white_card, _white_card_wanted, _white_cards),
    "split": Kind(_split, _of_kind("split"), _splits, _guard_split),
    "debt": Kind(_debt, _of_kind("debt"), _by_transaction),
    "reimbursement": Kind(_reimbursement, _of_kind("reimbursement"), _by_transaction),
    "month": Kind(_month, _of_kind("attribute"), _by_transaction),
    "counted-on": Kind(_counted_on, _counted_on_wanted, _counted_ons),
    "exclude": Kind(_exclude, _exclude_wanted, _by_transaction),
}
KINDS: tuple[str, ...] = tuple(_KINDS)


def _kind(name: str) -> Kind:
    if name not in _KINDS:
        raise EntryRefused(f"unknown kind: {name}")
    return _KINDS[name]


def _sorted(documents: Documents) -> Documents:
    return tuple(sorted(documents, key=lambda d: (d.collection, d.document["_id"])))


def with_rate(inputs: Inputs, rate: FxRate | None) -> tuple[Inputs, Documents]:
    """The inputs with the rate in them, and the document to insert for it; it is no part of the entry."""
    if rate is None:
        return inputs, ()
    document = store.to_document("fx_rates", asdict(rate) | {"observed_at": store.now_ms()})
    return replace(inputs, fx_rates=tuple(sorted((*inputs.fx_rates, rate), key=lambda r: r.id))), (document,)


def _said(documents: Documents) -> list[tuple[str, dict]]:
    """What the documents say, without the time they were written."""
    return [(d.collection, {k: v for k, v in d.document.items() if k != "created_at"}) for d in documents]


@dataclass(frozen=True)
class Replacement:
    """The documents of one entry: the stored ones and the ones to store instead."""

    kind: str
    key: str
    before: Documents
    after: Documents

    @property
    def same(self) -> bool:
        """The stored entry already says this."""
        return _said(self.before) == _said(self.after)


def _guarded(
    conn: store.Connection, kind: str, key: str, before: Documents, after: Documents, inputs: Inputs
) -> Replacement:
    _kind(kind).guard(before, after, inputs, conn)
    return Replacement(kind, key, before, after)


def replacement(conn: store.Connection, kind: str, raw: object, inputs: Inputs) -> Replacement:
    """One entry from its JSON object, for a change that saves it; refused as `entries set` refuses it."""
    table = _kind(kind)
    key, after = table.parse(raw, store.now_ms(), inputs, conn)
    return _guarded(conn, kind, key, store.stored_documents(conn, table.wanted(key)), _sorted(after), inputs)


def _replacing(
    conn: store.Connection, decide: Callable[[Inputs], Replacement],
    rate: Callable[[Inputs], FxRate | None] = no_rate,
) -> _Propose:
    """The change that replaces documents and logs it; `decide` says which.

    It reads the store inside `propose`, so a second try sees what was saved meanwhile.
    """

    def propose(inputs: Inputs) -> EntryProposed:
        found = decide(inputs)
        kind, key, before, after = found.kind, found.key, found.before, found.after
        rated, added = with_rate(inputs, rate(inputs))

        def write(session) -> EntryChange:
            store.replace_documents(conn, before, (*after, *added), session=session)
            return store.append_entry_change(conn, kind=kind, key=key, before=before, after=after, session=session)

        return EntryProposed(store.with_documents(rated, before, after), write, no_check, kind, key)

    return propose


def to_set(
    conn: store.Connection, kind: str, raw: object, *, fetch: Callable[[str], bytes] = rates.fetch_url
) -> _Propose:
    """A change that adds or replaces one entry from its JSON object.

    A rate the entry needs and the store lacks is read with `fetch` here, before the change.
    """

    needed = _KINDS[kind].rate(raw, conn, fetch) if kind in _KINDS else no_rate
    return _replacing(conn, lambda inputs: replacement(conn, kind, raw, inputs), needed)


def removal(conn: store.Connection, kind: str, key: str, inputs: Inputs) -> Replacement | None:
    """The stored entry of `key` with nothing in its place, for a change that deletes it; None when there is none."""
    table = _kind(kind)
    before = store.stored_documents(conn, table.wanted(key))
    if key not in table.entries(before):
        return None
    return _guarded(conn, kind, key, before, (), inputs)


def to_remove(conn: store.Connection, kind: str, key: str) -> _Propose:
    """A change that deletes one entry."""

    def decide(inputs: Inputs) -> Replacement:
        found = removal(conn, kind, key, inputs)
        if found is None:
            raise EntryRefused(f"no {kind} entry: {key}")
        return found

    return _replacing(conn, decide)


def _check_names(documents: Documents, conn: store.Connection) -> None:
    """Every category and subcategory that rules and rulings hold; the build does not check subcategories."""
    for d in documents:
        held = d.document.get("payload") or d.document.get("result") or {}
        if held.get("category") is not None:
            names(conn, held["category"], held.get("subcategory"))


def _refuse_used_subcategories(conn: store.Connection, made: Documents) -> None:
    """An undo takes away the subcategory its change made only when nothing names it."""
    for pair in (d.document for d in made if d.collection == "subcategories"):
        try:
            store.refuse_used_subcategory(conn, pair["category"], pair["name"])
        except InUse as used:
            raise EntryRefused(f"the subcategory {pair['category']} / {pair['name']} is {used.detail}") from used


def to_undo(conn: store.Connection, number: int) -> _Propose:
    """A change that puts back what was there before the change with this number."""

    def decide(inputs: Inputs) -> Replacement:
        changes = log(conn)
        done = next((c for c in changes if c.seq == number), None)
        if done is None:
            raise EntryRefused(f"no change number {number}")
        ids = [(d.collection, {"_id": d.document["_id"]}) for d in (*done.after, *done.before)]  # `wanted` misses some
        before = store.stored_documents(conn, [*_kind(done.kind).wanted(done.key), *ids])
        if before != done.after:
            later = [c.seq for c in changes if (c.kind, c.key) == (done.kind, done.key) and c.seq > number]
            if later:
                raise EntryRefused(f"{done.kind} {done.key} changed later by {later[0]}, undo that first")
            other = "".join(f", {d.collection} {d.document['_id']}" for d in before if d not in done.after)
            raise EntryRefused(f"{done.kind} {done.key} was changed outside this command{other}")
        _check_names(done.before, conn)
        _refuse_used_subcategories(conn, done.after)
        return _guarded(conn, done.kind, done.key, before, done.before, inputs)

    return _replacing(conn, decide)


def listing(conn: store.Connection, kind: str) -> list[dict]:
    """The stored entries of one kind, each in the shape `to_set` takes, plus `created_by`."""
    table = _kind(kind)
    found = table.entries(store.stored_documents(conn, table.wanted(None)))
    return [found[key] for key in sorted(found, key=lambda k: (found[k].get("transaction", k), found[k].get("part") or 0))]


def log(conn: store.Connection) -> list[EntryChange]:
    """Every change, newest first."""
    return store.load_entry_changes(conn)
