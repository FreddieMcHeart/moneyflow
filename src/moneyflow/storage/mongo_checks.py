"""Constraint checks for the MongoDB store: the CHECK, NOT NULL, FK and primary-key rules, in Python.

Pure: stdlib and `moneyflow.core` only. A refusal names the constraint and never carries a value. SQL semantics are
followed on purpose: a NULL passes a CHECK and an FK (only NOT NULL refuses it).
"""

import re
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal

REQUIRED = {
    "ledger_entries": (
        "transaction_id", "part", "date", "account_id", "subcategory", "amount", "currency", "status", "direction",
        "description", "comment", "time", "whole_row",
    ),
    "month_summaries": ("budget_month", "currency", "income", "total_actual", "cycle_start"),
}

REQUIRED_INPUTS = {
    "owners": ("id", "display", "counterparty_strings", "budget"),
    "accounts": ("id", "name", "currency", "owner", "role", "include", "fx_income_floor_step", "kind"),
    "transactions": (
        "id", "account_id", "date", "time", "amount", "currency", "direction", "description", "comment", "source",
    ),
    "rules": ("id", "kind", "priority", "ordinal", "match", "result", "active", "created_by", "created_at"),
    "rulings": ("id", "transaction_id", "kind", "payload", "created_by", "created_at"),
    "categories": ("name", "created_by"),
    "fx_rates": ("id", "date", "rate", "kind", "method"),
    "plan_lines": ("id", "budget_month", "category", "subcategory", "currency", "amount", "handed_over"),
    "transfers": (
        "id", "date", "time", "from_account", "to_account", "amount", "currency", "created_by", "created_at",
    ),
    "cash_edits": ("id", "date", "time", "kind", "difference", "counted", "created_by", "created_at"),
}
_NOT_NULL = REQUIRED | REQUIRED_INPUTS

LEDGER_ENTRIES_STATUS_CHECK = frozenset({"kept", "excluded", "unresolved", "outside_cycle", "waiting"})
LEDGER_ENTRIES_DIRECTION_CHECK = frozenset({"income", "expense", "reimbursement"})
LEDGER_ENTRIES_SIGN_CHECK = LEDGER_ENTRIES_DIRECTION_CHECK  # the constraint names the same three directions
LEDGER_ENTRIES_RATE_KIND_CHECK = frozenset({"sell", "official"})
CURRENCY_PATTERN = "^[A-Z]{3}$"
BUDGET_MONTH_PATTERN = "^[0-9]{4}-(0[1-9]|1[0-2])$"
CATEGORY_COLOUR_PATTERN = "^#[0-9a-f]{6}$"

ACCOUNTS_KIND_CHECK = frozenset({"bank", "cash", "debt", "investment"})
ACCOUNTS_PULL_CHECK = frozenset({"always", "on-demand", "never"})
TRANSACTIONS_DIRECTION_CHECK = frozenset({"income", "expense"})
TRANSACTIONS_SOURCE_CHECK = frozenset({"bank", "manual"})
CREATED_BY_CHECK = frozenset({"import", "operator", "agent"})
RULES_CREATED_BY_CHECK = CREATED_BY_CHECK
RULINGS_CREATED_BY_CHECK = CREATED_BY_CHECK
CATEGORIES_CREATED_BY_CHECK = CREATED_BY_CHECK
RULES_KIND_CHECK = frozenset(
    {"categorize", "exclude", "credit_repayment", "cancellation", "person_return", "investment_withdrawal"}
)
RULINGS_KIND_CHECK = frozenset({"category", "exclude", "white_card", "split", "reimbursement", "debt", "attribute", "counted_on"})
FX_RATES_KIND_CHECK = frozenset({"sell", "official", "effective", "midpoint"})
TRANSFERS_CURRENCY_CHECK = frozenset({"UAH"})  # debts are UAH only (A19)
TRANSFERS_CREATED_BY_CHECK = frozenset({"operator"})
CASH_EDITS_KIND_CHECK = frozenset({"spending", "income", "correction"})
CASH_EDITS_CREATED_BY_CHECK = TRANSFERS_CREATED_BY_CHECK
INPUT_COLLECTIONS = (
    "owners", "accounts", "transactions", "rules", "rulings", "categories", "fx_rates", "plan_lines", "transfers",
    "cash_edits",
)
BARE_CHECKS = frozenset({"transactions_amount_check", "fx_rates_rate_check"})
FOREIGN_KEYS = frozenset({
    "accounts_owner_fkey", "transactions_account_id_fkey", "rulings_transaction_id_fkey", "plan_lines_category_fkey",
    "ledger_entries_transaction_id_fkey", "ledger_entries_account_id_fkey", "ledger_entries_category_fkey",
    "transfers_from_account_fkey", "transfers_to_account_fkey", "cash_edits_category_fkey",
})
UNIQUE_KEYS = frozenset({"plan_lines_key", "owners_one_budget"})

CHECK_VALUES = {
    "accounts_kind_check": ACCOUNTS_KIND_CHECK,
    "accounts_pull_check": ACCOUNTS_PULL_CHECK,
    "ledger_entries_status_check": LEDGER_ENTRIES_STATUS_CHECK,
    "ledger_entries_direction_check": LEDGER_ENTRIES_DIRECTION_CHECK,
    "ledger_entries_sign_check": LEDGER_ENTRIES_SIGN_CHECK,
    "ledger_entries_rate_kind_check": LEDGER_ENTRIES_RATE_KIND_CHECK,
    "transactions_direction_check": TRANSACTIONS_DIRECTION_CHECK,
    "transactions_source_check": TRANSACTIONS_SOURCE_CHECK,
    "rules_created_by_check": RULES_CREATED_BY_CHECK,
    "rules_kind_check": RULES_KIND_CHECK,
    "rulings_created_by_check": RULINGS_CREATED_BY_CHECK,
    "rulings_kind_check": RULINGS_KIND_CHECK,
    "categories_created_by_check": CATEGORIES_CREATED_BY_CHECK,
    "fx_rates_kind_check": FX_RATES_KIND_CHECK,
    "transfers_currency_check": TRANSFERS_CURRENCY_CHECK,
    "transfers_created_by_check": TRANSFERS_CREATED_BY_CHECK,
    "cash_edits_kind_check": CASH_EDITS_KIND_CHECK,
    "cash_edits_created_by_check": CASH_EDITS_CREATED_BY_CHECK,
}
CHECK_PATTERNS = {
    "categories_colour_check": CATEGORY_COLOUR_PATTERN,
    "ledger_entries_currency_check": CURRENCY_PATTERN,
    "ledger_entries_budget_month_check": BUDGET_MONTH_PATTERN,
    "month_summaries_currency_check": CURRENCY_PATTERN,
    "month_summaries_budget_month_check": BUDGET_MONTH_PATTERN,
    "plan_lines_currency_check": CURRENCY_PATTERN,
    "plan_lines_budget_month_check": BUDGET_MONTH_PATTERN,
}

_Document = Mapping[str, object]


class StoreRefused(ValueError):
    """A write the store refuses; the message is the constraint name only, never a value."""

    def __init__(self, constraint: str) -> None:
        super().__init__(constraint)
        self.constraint = constraint


def _matches(pattern: str) -> Callable[[object], bool]:
    # A regex `$` must not match before a trailing newline (Python's does), and the pattern is searched, not anchored.
    compiled = re.compile(pattern.replace("$", r"\Z"))
    return lambda value: value is None or compiled.search(str(value)) is not None


def _one_of(allowed: frozenset[str]) -> Callable[[object], bool]:
    return lambda value: value is None or value in allowed


def _positive(value: object) -> bool:
    return value is None or isinstance(value, Decimal) and value > 0


def _non_negative(value: object) -> bool:
    return value is None or isinstance(value, Decimal) and value >= 0


def _sign_ok(entry: _Document) -> bool:
    amount = entry["amount"]
    assert isinstance(amount, Decimal)
    if entry["direction"] == "expense":
        return amount <= 0
    return entry["direction"] not in LEDGER_ENTRIES_SIGN_CHECK or amount >= 0


def _due_day_ok(line: _Document) -> bool:
    """`due_day` is missing, null, or an int from 1 to 31; a bool is not an int here."""
    day = line.get("due_day")
    return day is None or (isinstance(day, int) and not isinstance(day, bool) and 1 <= day <= 31)


def _closed_ok(line: _Document) -> bool:
    """`closed` is missing, true or false."""
    return isinstance(line.get("closed", False), bool)


def _due_prev_month_ok(line: _Document) -> bool:
    """`due_prev_month` is missing, true or false."""
    return isinstance(line.get("due_prev_month", False), bool)


def _cash_edit_category_ok(doc: _Document) -> bool:
    """A correction has no category and no subcategory; spending and income have a category."""
    if doc["kind"] == "correction":
        return doc["category"] is None and doc["subcategory"] is None
    return doc["category"] is not None


def _field(name: str, test: Callable[[object], bool]) -> Callable[[_Document], bool]:
    return lambda doc: test(doc[name])


def _cash_from_ok(doc: _Document) -> bool:
    """`cash_from` is set if and only if the account is cash."""
    return (doc.get("cash_from") is not None) == (doc.get("kind") == "cash")


def _opening_balance_ok(doc: _Document) -> bool:
    """`opening_balance` is set if and only if the account is a debt or investment account, and is not negative."""
    opening = doc.get("opening_balance")
    return (opening is not None) == (doc.get("kind") in ("debt", "investment")) and _non_negative(opening)


def _token_env_ok(doc: _Document) -> bool:
    """`token_env` is missing, null or a non-blank text; an account that is pulled needs one."""
    token_env = doc.get("token_env")
    if token_env is None:
        return doc.get("pull") not in ("always", "on-demand")
    return isinstance(token_env, str) and bool(token_env.strip())


_LEDGER_RULES = (
    ("ledger_entries_status_check", _field("status", _one_of(LEDGER_ENTRIES_STATUS_CHECK))),
    ("ledger_entries_direction_check", _field("direction", _one_of(LEDGER_ENTRIES_DIRECTION_CHECK))),
    ("ledger_entries_sign_check", _sign_ok),
    ("ledger_entries_rate_check", _field("rate", _positive)),
    ("ledger_entries_rate_kind_check", _field("rate_kind", _one_of(LEDGER_ENTRIES_RATE_KIND_CHECK))),
    ("ledger_entries_currency_check", _field("currency", _matches(CURRENCY_PATTERN))),
    ("ledger_entries_budget_month_check", _field("budget_month", _matches(BUDGET_MONTH_PATTERN))),
)
_SUMMARY_RULES = (
    ("month_summaries_currency_check", _field("currency", _matches(CURRENCY_PATTERN))),
    ("month_summaries_budget_month_check", _field("budget_month", _matches(BUDGET_MONTH_PATTERN))),
)
_COLOUR_MATCHES = _matches(CATEGORY_COLOUR_PATTERN)
_INPUT_RULES = {
    "accounts": (
        ("accounts_kind_check", _field("kind", _one_of(ACCOUNTS_KIND_CHECK))),
        ("accounts_cash_from_check", _cash_from_ok),
        ("accounts_opening_balance_check", _opening_balance_ok),
        # doc.get: an account written before the move has neither key
        ("accounts_pull_check", lambda doc: _one_of(ACCOUNTS_PULL_CHECK)(doc.get("pull"))),
        ("accounts_token_env_check", _token_env_ok),
    ),
    "transactions": (
        ("transactions_amount_check", _field("amount", _non_negative)),
        ("transactions_direction_check", _field("direction", _one_of(TRANSACTIONS_DIRECTION_CHECK))),
        ("transactions_source_check", _field("source", _one_of(TRANSACTIONS_SOURCE_CHECK))),
    ),
    "rules": (
        ("rules_created_by_check", _field("created_by", _one_of(RULES_CREATED_BY_CHECK))),
        ("rules_kind_check", _field("kind", _one_of(RULES_KIND_CHECK))),
    ),
    "rulings": (
        ("rulings_created_by_check", _field("created_by", _one_of(RULINGS_CREATED_BY_CHECK))),
        ("rulings_kind_check", _field("kind", _one_of(RULINGS_KIND_CHECK))),
    ),
    "categories": (
        ("categories_created_by_check", _field("created_by", _one_of(CATEGORIES_CREATED_BY_CHECK))),
        # doc.get, not _field: a category written before 0009 has no colour key, and a missing colour is allowed
        ("categories_colour_check", lambda doc: _COLOUR_MATCHES(doc.get("colour"))),
    ),
    "fx_rates": (
        ("fx_rates_kind_check", _field("kind", _one_of(FX_RATES_KIND_CHECK))),
        ("fx_rates_rate_check", _field("rate", _positive)),
    ),
    "plan_lines": (
        ("plan_lines_currency_check", _field("currency", _matches(CURRENCY_PATTERN))),
        ("plan_lines_budget_month_check", _field("budget_month", _matches(BUDGET_MONTH_PATTERN))),
        ("plan_lines_due_day_check", _due_day_ok),
        ("plan_lines_closed_check", _closed_ok),
        ("plan_lines_due_prev_month_check", _due_prev_month_ok),
    ),
    "transfers": (
        ("transfers_amount_check", _field("amount", _positive)),
        ("transfers_currency_check", _field("currency", _one_of(TRANSFERS_CURRENCY_CHECK))),
        ("transfers_created_by_check", _field("created_by", _one_of(TRANSFERS_CREATED_BY_CHECK))),
    ),
    "cash_edits": (
        ("cash_edits_kind_check", _field("kind", _one_of(CASH_EDITS_KIND_CHECK))),
        ("cash_edits_difference_check", _field("difference", lambda v: v is None or v != 0)),
        ("cash_edits_counted_check", _field("counted", _non_negative)),
        ("cash_edits_created_by_check", _field("created_by", _one_of(CASH_EDITS_CREATED_BY_CHECK))),
        ("cash_edits_category_check", _cash_edit_category_ok),
    ),
}
# (constraint, child collection, child field, parent collection, parent field)
_FOREIGN_RULES = (
    ("accounts_owner_fkey", "accounts", "owner", "owners", "id"),
    ("transactions_account_id_fkey", "transactions", "account_id", "accounts", "id"),
    ("rulings_transaction_id_fkey", "rulings", "transaction_id", "transactions", "id"),
    ("plan_lines_category_fkey", "plan_lines", "category", "categories", "name"),
    ("transfers_from_account_fkey", "transfers", "from_account", "accounts", "id"),
    ("transfers_to_account_fkey", "transfers", "to_account", "accounts", "id"),
    ("cash_edits_category_fkey", "cash_edits", "category", "categories", "name"),
)
_PRIMARY_KEY = {c: "name" if c == "categories" else "id" for c in INPUT_COLLECTIONS}
CHECKS = frozenset(
    name for name, _ in (*_LEDGER_RULES, *_SUMMARY_RULES, *(r for rules in _INPUT_RULES.values() for r in rules))
)


def _refuse_missing(collection: str, docs: Iterable[_Document]) -> None:
    for doc in docs:
        for field in _NOT_NULL[collection]:
            if doc.get(field) is None:
                raise StoreRefused(f"{collection}_{field}_not_null")


def _refuse_failed(rules: Iterable[tuple[str, Callable[[_Document], bool]]], docs: Iterable[_Document]) -> None:
    for doc in docs:
        for name, holds in rules:
            if not holds(doc):
                raise StoreRefused(name)


def _refuse_unknown(constraint: str, values: Iterable[object], known: Iterable[object]) -> None:
    known = set(known)
    for value in values:
        if value is not None and value not in known:
            raise StoreRefused(constraint)


def _refuse_repeated(collection: str, keys: Iterable[tuple], constraint: str | None = None) -> None:
    seen: set[tuple] = set()
    for key in keys:
        if key in seen:
            raise StoreRefused(constraint or f"{collection}_pkey")
        seen.add(key)


def check_ledger(
    entries: list[_Document],
    summaries: list[_Document],
    *,
    transaction_ids: Iterable[str],
    account_ids: Iterable[str],
    categories: Iterable[str],
) -> None:
    """Raise StoreRefused at the first refusal: the transaction foreign key, NOT NULL, checks, the other foreign keys,
    repeated keys. An entry of an unknown transaction has no text or time either, so its key is checked first.

    `entries` and `summaries` are the documents about to be written, with Decimal and date values not yet encoded.
    """
    _refuse_unknown("ledger_entries_transaction_id_fkey", (e["transaction_id"] for e in entries), transaction_ids)
    _refuse_missing("ledger_entries", entries)
    _refuse_missing("month_summaries", summaries)
    _refuse_failed(_LEDGER_RULES, entries)
    _refuse_failed(_SUMMARY_RULES, summaries)
    _refuse_unknown("ledger_entries_account_id_fkey", (e["account_id"] for e in entries), account_ids)
    _refuse_unknown("ledger_entries_category_fkey", (e["category"] for e in entries), categories)
    _refuse_repeated("ledger_entries", ((e["transaction_id"], e["part"]) for e in entries))
    _refuse_repeated("month_summaries", ((s["budget_month"], s["currency"]) for s in summaries))


RULING_CHANGES_REQUIRED = ("seq", "transaction_id", "new", "source", "created_at")  # `new` may be None: a clear
ENTRY_CHANGES_REQUIRED = ("seq", "kind", "key", "before", "after", "source", "created_at")
RULING_CHANGES_SOURCE_CHECK = frozenset({"app"})
CHANGES_REQUIRED = ("at", "who", "action", "target")


def check_ruling_change(doc: _Document) -> None:
    """Raise StoreRefused for a `ruling_changes` document missing a required key or with a source other than app."""
    for field in RULING_CHANGES_REQUIRED:
        if field not in doc or (field != "new" and doc[field] is None):
            raise StoreRefused(f"ruling_changes_{field}_not_null")
    if doc["source"] not in RULING_CHANGES_SOURCE_CHECK:
        raise StoreRefused("ruling_changes_source_check")


def check_change(doc: _Document) -> None:
    """Raise StoreRefused for a `changes` document missing a required key; `old` and `new` may be None."""
    for field in CHANGES_REQUIRED:
        if doc.get(field) is None or (field == "who" and not doc[field]):
            raise StoreRefused(f"changes_{field}_not_null")
    for field in ("old", "new"):
        if field not in doc:
            raise StoreRefused(f"changes_{field}_not_null")


def check_entry_change(doc: _Document) -> None:
    """Raise StoreRefused for an `entry_changes` document missing a required key or with a source other than command."""
    for field in ENTRY_CHANGES_REQUIRED:
        if doc.get(field) is None:
            raise StoreRefused(f"entry_changes_{field}_not_null")
    if doc["source"] != "command":
        raise StoreRefused("entry_changes_source_check")


REQUIRED_BALANCES = {
    "balances": ("amount", "currency", "read_at"),
    "balance_rates": ("rate", "date"),
}


def check_balances(balances: list[_Document], rates: list[_Document]) -> None:
    """Raise StoreRefused for a balance or rate document the store must not hold: a missing field, a rate or limit <= 0."""
    for collection, docs in (("balances", balances), ("balance_rates", rates)):
        for doc in docs:
            for field in REQUIRED_BALANCES[collection]:
                if doc.get(field) is None:
                    raise StoreRefused(f"{collection}_{field}_not_null")
    _refuse_failed((("balances_credit_limit_check", _field("credit_limit", _positive)),), balances)
    _refuse_failed((("balance_rates_rate_check", _field("rate", _positive)),), rates)


def check_inputs(docs: Mapping[str, list[_Document]]) -> None:
    """Raise StoreRefused at the first refusal over the final state of the input collections.

    Order: NOT NULL, checks, foreign keys, repeated keys, `owners_one_budget`. `docs` maps a collection name to its
    documents, Decimal and date values not yet encoded. A NULL passes a CHECK and a foreign key.
    """
    for collection in INPUT_COLLECTIONS:
        _refuse_missing(collection, docs.get(collection, ()))
    for collection, rules in _INPUT_RULES.items():
        _refuse_failed(rules, docs.get(collection, ()))
    for constraint, child, field, parent, parent_field in _FOREIGN_RULES:
        _refuse_unknown(
            constraint, (d[field] for d in docs.get(child, ())), (p[parent_field] for p in docs.get(parent, ()))
        )
    for collection in INPUT_COLLECTIONS:
        _refuse_repeated(collection, ((d[_PRIMARY_KEY[collection]],) for d in docs.get(collection, ())))
    _refuse_repeated(
        "plan_lines",
        ((d["budget_month"], d["category"], d["subcategory"], d["currency"]) for d in docs.get("plan_lines", ())),
        "plan_lines_key",
    )
    if sum(1 for d in docs.get("owners", ()) if d["budget"] is True) > 1:
        raise StoreRefused("owners_one_budget")
