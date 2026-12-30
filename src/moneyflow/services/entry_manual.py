"""An entry typed by hand: a transaction with source manual and its category, and the rate one in USD needs."""

from collections.abc import Callable
from datetime import date, datetime, time
from decimal import Decimal

from moneyflow.adapters import rates
from moneyflow.core.cycles import parse_day
from moneyflow.core.model import FxRate, Inputs
from moneyflow.services.entry_checks import (
    Documents, EntryRefused, Kind, bad, day, fields, money, month, names, no_rate, operator_ruling, stored_amount,
)
from moneyflow.storage import store


def _manual(raw: object, now: datetime, inputs: Inputs, conn: store.Connection) -> tuple[str, Documents]:
    required = ("key", "date", "account", "amount", "direction", "category", "description", "note")
    optional = ("subcategory", "budget_month")
    entry = fields(raw, {**{name: (str, True) for name in required}, **{name: (str, False) for name in optional}})
    key = entry["key"]
    if any(t.id == key and t.source != "manual" for t in inputs.transactions):
        raise EntryRefused(f"bad value of field: key, {key} is a bank row")
    account = next((a for a in inputs.accounts if a.id == entry["account"]), None)
    if account is None:
        raise EntryRefused("unknown account")
    if entry["direction"] not in ("income", "expense"):
        raise bad("direction")
    on = date.fromisoformat(day(entry["date"], "date"))
    names(conn, entry["category"], entry["subcategory"])
    row = {
        "id": key, "account_id": account.id, "date": on, "time": datetime.combine(on, time(12, 0)),
        "amount": Decimal(money(entry["amount"], "amount")), "currency": account.currency,
        "direction": entry["direction"], "mcc": None, "description": entry["description"], "comment": entry["note"],
        "source": "manual",
    }
    payload = {name: entry[name] for name in ("category", "subcategory", "note")}
    documents = [store.to_document("transactions", row), operator_ruling(f"manual:{key}", key, "category", payload, now)]
    salary = (account.role, entry["direction"]) == ("income", "income")
    return key, (*documents, *_month_ruling(key, entry["budget_month"], salary, now, inputs, conn))


def _month_ruling(
    key: str, budget_month: str | None, salary: bool, now: datetime, inputs: Inputs, conn: store.Connection
) -> Documents:
    """The ruling the kind `month` writes; a stored one is never dropped by leaving the field out, and a salary
    typed by hand needs one. With calendar months no row needs a month."""
    if budget_month is None:
        if inputs.settings.months == "calendar":
            return ()
        if store.stored_documents(conn, [("rulings", {"transaction_id": key, "kind": "attribute"})]):
            raise EntryRefused("missing field: budget_month, one is stored")
        if salary:
            raise EntryRefused("budget_month is needed for income on this account")
        return ()
    payload = {"budget_month": month(budget_month, "budget_month", inputs.settings)}
    return (operator_ruling(f"attribute:{key}", key, "attribute", payload, now),)


def _wanted(key: str | None) -> list[tuple[str, dict]]:
    """The row, its month, and its category: the one set here (manual:) or the one edited in the app (category:)."""
    if key is None:
        return [("transactions", {"source": "manual"}), ("rulings", {"kind": {"$in": ["category", "attribute"]}})]
    return [
        ("transactions", {"_id": key, "source": "manual"}),
        ("rulings", {"_id": {"$in": [f"manual:{key}", f"category:{key}"]}}),
        ("rulings", {"transaction_id": key, "kind": "attribute"}),
    ]


def _entries(documents: Documents) -> dict[str, dict]:
    # a row has one category ruling, the build refuses two
    rulings = [d.document for d in documents if d.collection == "rulings"]
    ruled = {r["transaction_id"]: r for r in rulings if r["kind"] == "category"}
    months = {r["transaction_id"]: r["payload"]["budget_month"] for r in rulings if r["kind"] == "attribute"}
    found = {}
    for t in (d.document for d in documents if d.collection == "transactions"):
        ruling = ruled.get(t["_id"], {})
        payload = ruling.get("payload", {})
        found[t["_id"]] = {
            "key": t["_id"], "date": t["date"].date().isoformat(), "account": t["account_id"],
            "amount": stored_amount(t["amount"]), "direction": t["direction"], "category": payload.get("category"),
            "subcategory": payload.get("subcategory"), "budget_month": months.get(t["_id"]),
            "description": t["description"], "note": t["comment"],
            "created_by": ruling.get("created_by"),
        }
    return found


def _usd_day(raw: object, conn: store.Connection) -> date | None:
    """The date of an entry on a USD account; None for anything else, `_manual` refuses what is wrong."""
    if not isinstance(raw, dict) or not all(isinstance(raw.get(name), str) for name in ("account", "date")):
        return None
    found = store.stored_documents(conn, [("accounts", {"_id": raw["account"], "currency": "USD"})])
    return parse_day(raw["date"]) if found else None


def _official_rate(
    raw: object, conn: store.Connection, fetch: Callable[[str], bytes]
) -> Callable[[Inputs], FxRate | None]:
    """Reads the rate now, before the change; a stored one is never read again and wins over the one read."""
    on = _usd_day(raw, conn)
    if on is None or store.load_settings(conn).base_currency != "UAH":
        return no_rate
    query = {"kind": "official", "date": datetime.combine(on, time())}
    fetched = None if store.stored_documents(conn, [("fx_rates", query)]) else rates.official_usd(on, fetch)

    def to_save(inputs: Inputs) -> FxRate | None:
        if any(r.kind == "official" and r.date == on for r in inputs.fx_rates):
            return None
        if fetched is None:
            raise rates.NoRate(on)
        return fetched

    return to_save


MANUAL = Kind(_manual, _wanted, _entries, rate=_official_rate)
