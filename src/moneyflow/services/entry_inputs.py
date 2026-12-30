"""The entries that are build inputs themselves: a rule, a person, an account and an owner."""

import re
from datetime import date, datetime
from decimal import Decimal

from moneyflow.core.kinds import debt, investment
from moneyflow.core.model import Inputs, StoredDocument
from moneyflow.core.names import BadName, clean_name
from moneyflow.services.entry_checks import (
    Documents, EntryRefused, Kind, bad, day, fields, money, names, stored_amount,
)
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import ACCOUNTS_PULL_CHECK, CURRENCY_PATTERN, RULES_KIND_CHECK

_USER_ACCOUNTS = ("bank", "cash")  # debt accounts are persons, investment accounts have their own kind
_CASH_FIELDS = ("cash_from", "cash_opening")
_MATCH_TYPES = {
    "description_contains": str, "description_prefix": str, "description_equals": str, "mcc": int,
    "account": str, "direction": str, "amount_lt": str, "amount_gte": str,
}  # the keys of core/match.py
_RESULTS = {
    "categorize": {"category": (str, True), "subcategory": (str, False)},
    "exclude": {"reason": (str, True), "paired": (bool, False)},
    "person_return": {"person": (str, True), "category": (str, True)},
}  # the other kinds have an empty result


def _stored(conn: store.Connection, collection: str, query: dict) -> Documents:
    return store.stored_documents(conn, [(collection, query)])


def _check_match(match: dict, inputs: Inputs) -> None:
    if not match or any(type(value) is not _MATCH_TYPES.get(key) or value == "" for key, value in match.items()):
        raise bad("match")
    for key in ("amount_lt", "amount_gte"):
        if key in match:
            money(match[key], f"match.{key}", zero=True)
    if match.get("direction", "income") not in ("income", "expense"):
        raise bad("match.direction")
    if "account" in match and all(a.id != match["account"] for a in inputs.accounts):
        raise EntryRefused("unknown match.account")


def _result(kind: str, raw: dict, inputs: Inputs, conn: store.Connection) -> dict:
    result = fields(raw, _RESULTS.get(kind, {}), "result ")
    if kind == "person_return" and result["person"] not in debt.debt_accounts(inputs):
        raise EntryRefused("unknown person")
    if "category" in result:
        names(conn, result["category"], result.get("subcategory"), "result ")
    if kind == "exclude" and result["paired"] is None:
        del result["paired"]
    return result


def _ordinal(conn: store.Connection, rule_id: str, priority: int) -> int:
    """The rule's own at the same priority, else one after the last of the priority, inactive rules included."""
    same = [d.document for d in _stored(conn, "rules", {"priority": priority})]
    own = [r["ordinal"] for r in same if r["_id"] == rule_id]
    return own[0] if own else max((r["ordinal"] for r in same), default=-1) + 1


def _rule(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {
        "id": (str, True), "kind": (str, True), "priority": (int, True), "ordinal": (int, False),
        "match": (dict, True), "result": (dict, True), "active": (bool, True), "note": (str, False),
    })
    if entry["kind"] not in RULES_KIND_CHECK:
        raise bad("kind")
    _check_match(entry["match"], inputs)
    entry["result"] = _result(entry["kind"], entry["result"], inputs, conn)
    if entry["ordinal"] is None:
        entry["ordinal"] = _ordinal(conn, entry["id"], entry["priority"])
    row = entry | {"created_by": "operator", "created_at": now}
    return entry["id"], (store.to_document("rules", row),)


def _rules_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [("rules", {} if key is None else {"_id": key})]


def _rules(documents: Documents) -> dict[str, dict]:
    shown = ("kind", "priority", "ordinal", "match", "result", "active")
    return {
        r["_id"]: {"id": r["_id"], **{name: r[name] for name in shown}, "note": r.get("note"),
                   "created_by": r["created_by"]}
        for r in (d.document for d in documents)
    }


def _account_document(conn: store.Connection, row: dict, kinds: tuple[str, ...], field: str,
                      kept: tuple[str, ...]) -> StoredDocument:
    """The account to store; the fields `set` does not take stay as they are on a stored one.

    An id that another sort of account holds is refused.
    """
    new = store.to_document("accounts", row)
    for old in (d.document for d in _stored(conn, "accounts", {"_id": row["id"]})):
        if old["kind"] not in kinds:
            raise EntryRefused(f"bad value of field: {field}, another sort of account has it")
        return StoredDocument("accounts", new.document | {name: old[name] for name in kept if name in old})
    return new


def _person(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"name": (str, True), "opening_balance": (str, True), "note": (str, False)})
    name = entry["name"]
    row = {
        "id": name, "name": name, "currency": inputs.settings.base_currency,
        "owner": next((o.id for o in inputs.owners if o.budget), None), "role": "debt", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal("1"), "cash_opening": None, "kind": "debt",
        "opening_balance": Decimal(money(entry["opening_balance"], "opening_balance", zero=True)),
        "note": entry["note"], "pull": "never", "token_env": None,
    }
    kept = ("currency", "owner", "role", "include", "fx_income_floor_step", "pull", "token_env")
    return name, (_account_document(conn, row, ("debt",), "name", kept),)


def _persons_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [("accounts", ({} if key is None else {"_id": key}) | {"kind": "debt"})]


def _persons(documents: Documents) -> dict[str, dict]:
    return {
        a["_id"]: {"name": a["_id"], "opening_balance": stored_amount(a["opening_balance"]), "note": a.get("note")}
        for a in (d.document for d in documents)
    }


def _cash(entry: dict) -> tuple[date | None, Decimal | None]:
    """A cash account needs both cash fields, a bank account takes neither."""
    if entry["kind"] == "bank":
        for name in _CASH_FIELDS:
            if entry[name] is not None:
                raise bad(name)
        return None, None
    for name in _CASH_FIELDS:
        if entry[name] is None:
            raise EntryRefused(f"missing field: {name}")
    return (
        date.fromisoformat(day(entry["cash_from"], "cash_from")),
        Decimal(money(entry["cash_opening"], "cash_opening", zero=True)),
    )


def _account(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    text = ("id", "name", "currency", "owner", "role", "pull", "kind", "fx_income_floor_step")
    entry = fields(raw, {
        **{name: (str, True) for name in text}, "include": (bool, True), "token_env": (str, False),
        **{name: (str, False) for name in _CASH_FIELDS},
    })
    if entry["kind"] not in _USER_ACCOUNTS:
        raise bad("kind")
    if entry["pull"] not in ACCOUNTS_PULL_CHECK:
        raise bad("pull")
    if not re.fullmatch(CURRENCY_PATTERN, entry["currency"]):
        raise bad("currency")
    counted = inputs.settings.currencies
    if entry["include"] and entry["currency"] not in counted:
        raise EntryRefused(
            f"{bad('currency')}, {entry['currency']} can't be counted here, only {' and '.join(counted)}")
    if all(o.id != entry["owner"] for o in inputs.owners):
        raise EntryRefused("unknown owner")
    cash_from, cash_opening = _cash(entry)
    row = entry | {
        "cash_from": cash_from, "cash_opening": cash_opening, "opening_balance": None, "note": None,
        "fx_income_floor_step": Decimal(money(entry["fx_income_floor_step"], "fx_income_floor_step")),
    }
    return entry["id"], (_account_document(conn, row, _USER_ACCOUNTS, "id", ("note",)),)


def _accounts_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [("accounts", ({} if key is None else {"_id": key}) | {"kind": {"$in": list(_USER_ACCOUNTS)}})]


def _accounts(documents: Documents) -> dict[str, dict]:
    shown = ("name", "currency", "owner", "role", "include", "kind")
    return {
        a["_id"]: {
            "id": a["_id"], **{name: a[name] for name in shown},
            "pull": a.get("pull") or "never", "token_env": a.get("token_env"),
            "fx_income_floor_step": stored_amount(a["fx_income_floor_step"]),
            "cash_from": None if a["cash_from"] is None else a["cash_from"].date().isoformat(),
            "cash_opening": stored_amount(a["cash_opening"]),
        }
        for a in (d.document for d in documents)
    }


def _new_subcategory(conn: store.Connection, name: str, now: datetime) -> Documents:
    """The subcategory of a new investment account, when nothing has it yet."""
    key = f"{investment.CATEGORY}|{name}"
    pair = {"category": investment.CATEGORY, "subcategory": name}
    if _stored(conn, "subcategories", {"_id": key}) or _stored(conn, "ledger_entries", pair):
        return ()
    row = {"_id": key, "category": investment.CATEGORY, "name": name, "created_at": now}
    return (StoredDocument("subcategories", row),)


def _check_budget_owner(inputs: Inputs) -> None:
    budget = sum(o.budget for o in inputs.owners)
    if budget != 1:
        raise EntryRefused(f"expected exactly one budget owner, found {budget}")


def _investment(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {"id": (str, True), "name": (str, True), "opening": (str, True), "note": (str, False)})
    key, note = entry["id"], entry["note"]
    try:
        name = clean_name(entry["name"])
    except BadName as refusal:
        raise EntryRefused(f"{bad('name')}, {refusal}") from refusal
    row = {
        "id": key, "name": name, "currency": inputs.settings.base_currency,
        "owner": next((o.id for o in inputs.owners if o.budget), None), "role": "investment", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal("1"), "cash_opening": None, "kind": "investment",
        "opening_balance": Decimal(money(entry["opening"], "opening", zero=True)),
        "note": note, "pull": "never", "token_env": None,
    }
    kept = ("currency", "owner", "role", "include", "fx_income_floor_step", "pull", "token_env")
    account = _account_document(conn, row, ("investment",), "id", kept + (("note",) if note is None else ()))
    stored = next((a for a in inputs.accounts if a.id == key), None)
    if stored is None:
        _check_budget_owner(inputs)
        return key, (account, *_new_subcategory(conn, name, now))
    if stored.name != name:
        raise EntryRefused(f"the stored account {key} is named {stored.name}")
    return key, (account,)


def _investments_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [("accounts", ({} if key is None else {"_id": key}) | {"kind": "investment"})]


def _investments(documents: Documents) -> dict[str, dict]:
    return {
        a["_id"]: {
            "id": a["_id"], "name": a["name"], "opening": stored_amount(a["opening_balance"]), "note": a.get("note"),
        }
        for a in (d.document for d in documents)
    }


def _guard_named(before: Documents, after: Documents, inputs: Inputs, conn: store.Connection) -> None:
    """A person or an account that a rule names stays, inactive rules included."""
    for gone in {d.document["_id"] for d in before} - {d.document["_id"] for d in after}:
        rules = store.stored_documents(conn, [("rules", {"match.account": gone}), ("rules", {"result.person": gone})])
        if rules:
            raise EntryRefused(f"the rule {rules[0].document['_id']} names it, change or remove the rule first")


def _guard_account(before: Documents, after: Documents, inputs: Inputs, conn: store.Connection) -> None:
    """An account with transactions stays, with its currency and owner; so does one a rule names."""
    kept = {d.document["_id"]: d.document for d in after}
    used = {t.account_id for t in inputs.transactions}
    for old in (d.document for d in before if d.document["_id"] in used):
        new = kept.get(old["_id"])
        if new is None:
            raise EntryRefused("the account has transactions, it can't be removed")
        for name in ("currency", "owner"):
            if new[name] != old[name]:
                raise EntryRefused(f"the {name} of an account with transactions can't change")
    _guard_named(before, after, inputs, conn)


def _guard_investment(before: Documents, after: Documents, inputs: Inputs, conn: store.Connection) -> None:
    """As an account; also no two investment accounts with one name, whichever change brings it back."""
    _guard_account(before, after, inputs, conn)
    for new in (d.document for d in after if d.collection == "accounts"):
        if any(a.kind == "investment" and a.name == new["name"] and a.id != new["_id"] for a in inputs.accounts):
            raise EntryRefused(f"another investment account is named {new['name']}")


def _owner(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    entry = fields(raw, {
        "id": (str, True), "display": (str, True), "counterparty_strings": (list, True), "budget": (bool, True),
    })
    if any(type(text) is not str or not text for text in entry["counterparty_strings"]):
        raise bad("counterparty_strings")
    return entry["id"], (store.to_document("owners", entry),)


def _owners_wanted(key: str | None) -> list[tuple[str, dict]]:
    return [("owners", {} if key is None else {"_id": key})]


def _owners(documents: Documents) -> dict[str, dict]:
    shown = ("display", "counterparty_strings", "budget")
    return {o["_id"]: {"id": o["_id"], **{name: o[name] for name in shown}} for o in (d.document for d in documents)}


INPUT_KINDS = {
    "rule": Kind(_rule, _rules_wanted, _rules),
    "person": Kind(_person, _persons_wanted, _persons, _guard_named),
    "account": Kind(_account, _accounts_wanted, _accounts, _guard_account),
    "owner": Kind(_owner, _owners_wanted, _owners),
    "investment": Kind(_investment, _investments_wanted, _investments, _guard_investment),
}
