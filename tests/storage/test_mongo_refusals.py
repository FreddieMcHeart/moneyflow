"""check_inputs refuses what the Postgres schema refuses on the nine input tables, by constraint name. Pure: no database."""

import copy
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.model import PlanLine
from moneyflow.storage import mongo, mongo_checks, store
from moneyflow.storage.mongo_checks import StoreRefused, check_inputs
from tests.core._builders import account, fx_rate, owner, rule, ruling, tx

NOW = datetime(2026, 1, 1, 12, 0)
REQUIRED_INPUT = {
    "owners": ["id", "display", "counterparty_strings", "budget"],
    "accounts": ["id", "name", "currency", "owner", "role", "include", "fx_income_floor_step", "kind"],
    "transactions": ["id", "account_id", "date", "time", "amount", "currency", "direction", "description", "comment", "source"],
    "rules": ["id", "kind", "priority", "ordinal", "match", "result", "active", "created_by", "created_at"],
    "rulings": ["id", "transaction_id", "kind", "payload", "created_by", "created_at"],
    "categories": ["name", "created_by"],
    "fx_rates": ["id", "date", "rate", "kind", "method"],
    "plan_lines": ["id", "budget_month", "category", "subcategory", "currency", "amount", "handed_over"],
    "cash_edits": ["id", "date", "time", "kind", "difference", "counted", "created_by", "created_at"],
}


def good() -> dict[str, list[dict]]:
    """One valid document per input collection, linked by their keys."""
    return {
        "owners": [{"_id": "o1", "id": "o1", "display": "Owner", "counterparty_strings": ["x"], "budget": True}],
        "accounts": [
            {
                "_id": "a1", "id": "a1", "name": "Card", "currency": "UAH", "owner": "o1", "role": "spending",
                "include": True, "cash_from": None, "fx_income_floor_step": Decimal("5.00"), "cash_opening": None,
                "kind": "bank", "opening_balance": None,
            }
        ],
        "transactions": [
            {
                "_id": "t1", "id": "t1", "account_id": "a1", "date": date(2026, 1, 1), "time": NOW,
                "amount": Decimal("10.00"), "currency": "UAH", "direction": "expense", "mcc": None,
                "description": "d", "comment": "", "source": "bank",
            }
        ],
        "rules": [
            {
                "_id": "r1", "id": "r1", "kind": "categorize", "priority": 1, "ordinal": 1, "match": {}, "result": {},
                "active": True, "created_by": "import", "created_at": NOW,
            }
        ],
        "rulings": [
            {
                "_id": "g1", "id": "g1", "transaction_id": "t1", "kind": "category", "payload": {},
                "created_by": "import", "created_at": NOW,
            }
        ],
        "categories": [{"_id": "Food", "name": "Food", "created_by": "import"}],
        "fx_rates": [
            {"_id": "f1", "id": "f1", "date": date(2026, 1, 1), "rate": Decimal("41.5"), "kind": "sell", "method": "m"}
        ],
        "plan_lines": [
            {
                "_id": "l1", "id": "l1", "budget_month": "2026-01", "category": "Food", "subcategory": "",
                "currency": "UAH", "amount": Decimal("1.00"), "source": None, "handed_over": False,
            }
        ],
        "transfers": [
            {
                "_id": "x1", "id": "x1", "date": date(2026, 1, 1), "time": NOW, "from_account": "a1", "to_account": "a1",
                "amount": Decimal("1.00"), "currency": "UAH", "note": "", "created_by": "operator", "created_at": NOW,
            }
        ],
        "cash_edits": [
            {
                "_id": "c1", "id": "c1", "date": date(2026, 1, 1), "time": NOW, "kind": "spending",
                "difference": Decimal("-1.00"), "counted": Decimal("0.00"), "category": "Food", "subcategory": None,
                "created_by": "operator", "created_at": NOW,
            }
        ],
    }


def refused(docs: dict, constraint: str) -> None:
    with pytest.raises(StoreRefused) as refusal:
        check_inputs(docs)
    assert refusal.value.constraint == constraint
    assert str(refusal.value) == constraint


def test_the_good_documents_pass():
    check_inputs(good())


def test_required_lists_every_not_null_column_of_the_nine_tables():
    assert {c: list(mongo_checks.REQUIRED_INPUTS.get(c, ())) for c in REQUIRED_INPUT} == REQUIRED_INPUT


@pytest.mark.parametrize(
    ("collection", "field"), [(c, f) for c, fields in REQUIRED_INPUT.items() for f in fields]
)
def test_not_null(collection, field):
    docs = good()
    docs[collection][0][field] = None
    refused(docs, f"{collection}_{field}_not_null")


_BAD = {
    "accounts_kind_check": ("accounts", {"kind": "savings"}),
    "accounts_cash_from_check": ("accounts", {"kind": "cash"}),
    "accounts_opening_balance_check": ("accounts", {"kind": "debt"}),
    "accounts_pull_check": ("accounts", {"pull": "sometimes"}),
    "accounts_token_env_check": ("accounts", {"token_env": "  "}),
    "transactions_amount_check": ("transactions", {"amount": Decimal("-0.01")}),
    "transactions_direction_check": ("transactions", {"direction": "transfer"}),
    "transactions_source_check": ("transactions", {"source": "scraped"}),
    "rules_created_by_check": ("rules", {"created_by": "robot"}),
    "rules_kind_check": ("rules", {"kind": "magic"}),
    "rulings_created_by_check": ("rulings", {"created_by": "robot"}),
    "rulings_kind_check": ("rulings", {"kind": "magic"}),
    "categories_created_by_check": ("categories", {"created_by": "robot"}),
    "categories_colour_check": ("categories", {"colour": "red"}),
    "fx_rates_kind_check": ("fx_rates", {"kind": "mid"}),
    "fx_rates_rate_check": ("fx_rates", {"rate": Decimal("0")}),
    "plan_lines_currency_check": ("plan_lines", {"currency": "uah"}),
    "plan_lines_budget_month_check": ("plan_lines", {"budget_month": "2026-13"}),
    "plan_lines_due_day_check": ("plan_lines", {"due_day": 0}),
    "plan_lines_closed_check": ("plan_lines", {"closed": 1}),
    "plan_lines_due_prev_month_check": ("plan_lines", {"due_prev_month": 1}),
    "transfers_amount_check": ("transfers", {"amount": Decimal("0.00")}),
    "transfers_currency_check": ("transfers", {"currency": "USD"}),
    "transfers_created_by_check": ("transfers", {"created_by": "robot"}),
    "cash_edits_kind_check": ("cash_edits", {"kind": "gift"}),
    "cash_edits_difference_check": ("cash_edits", {"difference": Decimal("0.00")}),
    "cash_edits_counted_check": ("cash_edits", {"counted": Decimal("-0.01")}),
    "cash_edits_created_by_check": ("cash_edits", {"created_by": "agent"}),
    "cash_edits_category_check": ("cash_edits", {"category": None}),
}


@pytest.mark.parametrize("constraint", sorted(_BAD))
def test_check_constraint(constraint):
    collection, change = _BAD[constraint]
    docs = good()
    docs[collection][0].update(change)
    refused(docs, constraint)


@pytest.mark.parametrize("day", [32, "5", 31.0, True])
def test_plan_line_due_day_refused(day):
    docs = good()
    docs["plan_lines"][0]["due_day"] = day
    refused(docs, "plan_lines_due_day_check")


@pytest.mark.parametrize("change", [{"due_day": 1}, {"due_day": 31}, {"due_day": None}, {}],
                         ids=["1", "31", "null", "missing"])
def test_plan_line_due_day_taken(change):
    docs = good()
    docs["plan_lines"][0].update(change)
    check_inputs(docs)


@pytest.mark.parametrize("mark", ["true", None], ids=["string", "null"])
def test_plan_line_closed_refused(mark):
    docs = good()
    docs["plan_lines"][0]["closed"] = mark
    refused(docs, "plan_lines_closed_check")


@pytest.mark.parametrize("change", [{"closed": True}, {"closed": False}, {}], ids=["true", "false", "missing"])
def test_plan_line_closed_taken(change):
    docs = good()
    docs["plan_lines"][0].update(change)
    check_inputs(docs)


@pytest.mark.parametrize("flag", [1, 0, "yes", "", None], ids=["1", "0", "yes", "empty", "null"])
def test_plan_line_due_prev_month_refused(flag):
    docs = good()
    docs["plan_lines"][0]["due_prev_month"] = flag
    refused(docs, "plan_lines_due_prev_month_check")


@pytest.mark.parametrize("change", [{"due_prev_month": True}, {"due_prev_month": False}, {}],
                         ids=["true", "false", "missing"])
def test_plan_line_due_prev_month_taken(change):
    docs = good()
    docs["plan_lines"][0].update(change)
    check_inputs(docs)


def test_every_new_check_has_a_test():
    assert set(_BAD) == {n for n in mongo_checks.CHECKS if not n.startswith(("ledger_entries", "month_summaries"))}


def test_zero_amount_and_a_negative_rate_edge():
    docs = good()
    docs["transactions"][0]["amount"] = Decimal("0.00")
    check_inputs(docs)
    docs["fx_rates"][0]["rate"] = Decimal("-1")
    refused(docs, "fx_rates_rate_check")


def test_budget_month_check_refuses_a_trailing_newline():
    docs = good()
    docs["plan_lines"][0]["budget_month"] = "2026-01\n"
    refused(docs, "plan_lines_budget_month_check")


def test_foreign_keys():
    for collection, field, constraint in (
        ("accounts", "owner", "accounts_owner_fkey"),
        ("transactions", "account_id", "transactions_account_id_fkey"),
        ("rulings", "transaction_id", "rulings_transaction_id_fkey"),
        ("plan_lines", "category", "plan_lines_category_fkey"),
        ("cash_edits", "category", "cash_edits_category_fkey"),
    ):
        docs = good()
        docs[collection][0][field] = "ghost"
        refused(docs, constraint)


def test_duplicate_keys():
    for collection in REQUIRED_INPUT:
        docs = good()
        docs[collection].append(copy.deepcopy(docs[collection][0]))
        if collection == "owners":
            docs[collection][1]["budget"] = False
        if collection == "plan_lines":
            docs[collection][1]["id"] = docs[collection][0]["id"]
        refused(docs, f"{collection}_pkey")


def test_plan_lines_natural_key_is_unique():
    docs = good()
    twin = copy.deepcopy(docs["plan_lines"][0])
    twin["_id"] = twin["id"] = "l2"
    docs["plan_lines"].append(twin)
    refused(docs, "plan_lines_key")


def test_plan_lines_key_differs_by_any_part():
    docs = good()
    twin = copy.deepcopy(docs["plan_lines"][0])
    twin["_id"] = twin["id"] = "l2"
    twin["subcategory"] = "other"
    docs["plan_lines"].append(twin)
    check_inputs(docs)


def test_two_budget_owners_are_refused():
    docs = good()
    docs["owners"].append({**docs["owners"][0], "_id": "o2", "id": "o2"})
    refused(docs, "owners_one_budget")


def test_one_budget_owner_and_none_pass():
    docs = good()
    docs["owners"].append({**docs["owners"][0], "_id": "o2", "id": "o2", "budget": False})
    check_inputs(docs)
    docs["owners"][0]["budget"] = False
    check_inputs(docs)


@pytest.mark.parametrize(
    ("collection", "field"),
    [("accounts", "cash_from"), ("accounts", "cash_opening"), ("transactions", "mcc"), ("plan_lines", "source")],
)
def test_null_passes_a_nullable_column(collection, field):
    docs = good()
    docs[collection][0][field] = None
    check_inputs(docs)
    del docs[collection][0][field]
    check_inputs(docs)


def test_the_order_is_not_null_then_checks_then_foreign_keys_then_keys():
    docs = good()
    docs["transactions"][0]["account_id"] = "ghost"  # fk
    docs["transactions"][0]["direction"] = "transfer"  # check
    refused(copy.deepcopy(docs), "transactions_direction_check")
    docs["transactions"][0]["comment"] = None  # not null
    refused(docs, "transactions_comment_not_null")


def test_a_refusal_never_carries_a_value():
    docs = good()
    docs["accounts"][0]["owner"] = "secret-owner-id"
    with pytest.raises(StoreRefused) as refusal:
        check_inputs(docs)
    assert "secret" not in str(refusal.value)


def _incoming(**changes) -> dict:
    """A valid import of every collection, linked by their keys; `changes` replace whole collections."""
    base = {
        "owners": (owner(),), "accounts": (account(),), "transactions": (tx("t1"),),
        "rules": (replace(rule("r1", 10, 0, "food"), created_by="import"),),
        "rulings": (replace(ruling("g1", "t1", "food"), created_by="import"),), "categories": ("food",),
        "fx_rates": (fx_rate(1, "41.5"),),
        "category_colours": {},
        "plan_lines": (PlanLine("l1", "2026-01", "food", "", "UAH", Decimal("1.00"), None, False),),
    }
    return base | changes


_END_TO_END = {
    "plan_lines_due_day_check": {
        "plan_lines": (PlanLine("l1", "2026-01", "food", "", "UAH", Decimal("1.00"), None, False, 32),)
    },
    "plan_lines_due_prev_month_check": {
        "plan_lines": (PlanLine("l1", "2026-01", "food", "", "UAH", Decimal("1.00"), None, False, due_prev_month=1),)
    },
    "owners_one_budget": {"owners": (owner("o1"), owner("o2"))},
    "accounts_owner_fkey": {"accounts": (replace(account(), owner="ghost"),)},
    "transactions_amount_check": {"transactions": (tx("t1", amount="-1.00"),)},
    "rules_kind_check": {"rules": (replace(rule("r1", 10, 0, "food"), created_by="import", kind="magic"),)},
    "rulings_transaction_id_fkey": {"rulings": (replace(ruling("g1", "ghost", "food"), created_by="import"),)},
    "accounts_kind_not_null": {"accounts": (account(kind=None),)},
    "fx_rates_rate_check": {"fx_rates": (fx_rate(1, "0"),)},
    "categories_colour_check": {"category_colours": {"food": "red"}},
    "plan_lines_category_fkey": {
        "plan_lines": (PlanLine("l1", "2026-01", "ghost", "", "UAH", Decimal("1.00"), None, False),)
    },
}


@pytest.mark.parametrize("constraint", sorted(_END_TO_END))
def test_store_refuses_by_name_and_writes_nothing(mongo_conn, constraint):
    store.replace_imported(mongo_conn, **_incoming())
    before = store.counts(mongo_conn)
    with pytest.raises(StoreRefused) as refusal:
        store.replace_imported(mongo_conn, **_incoming(**_END_TO_END[constraint]))
    assert refusal.value.constraint == constraint
    assert store.counts(mongo_conn) == before


def test_import_collision_leaves_the_operator_ruling_and_every_fact_unchanged(mongo_conn):
    store.replace_imported(mongo_conn, **_incoming())
    mongo_conn.db.rulings.insert_one(
        {"_id": "op1", "id": "op1", "transaction_id": "t1", "kind": "category", "payload": {"category": "food"},
         "created_by": "operator", "created_at": datetime(2026, 1, 1)}
    )
    before = store.counts(mongo_conn)
    clash = replace(ruling("op1", "t1", "food"), created_by="import")
    with pytest.raises(store.ImportCollision) as refusal:
        store.replace_imported(
            mongo_conn, **_incoming(transactions=(tx("t1", amount="99.00"), tx("t2")), rulings=(clash,))
        )
    assert refusal.value.ruling_id == "op1"
    assert store.counts(mongo_conn) == before
    assert mongo_conn.db.rulings.find_one({"_id": "op1"})["created_by"] == "operator"
    assert mongo._from_document("transactions", mongo_conn.db.transactions.find_one({"_id": "t1"}))["amount"] == Decimal("10.00")


def test_numeric_overflow_on_an_incoming_amount_writes_nothing(mongo_conn):
    store.replace_imported(mongo_conn, **_incoming())
    before = store.counts(mongo_conn)
    with pytest.raises(StoreRefused) as refusal:
        store.replace_imported(mongo_conn, **_incoming(transactions=(tx("t1"), tx("t2", amount="1000000000000.00"))))
    assert refusal.value.constraint == "numeric_overflow"
    assert store.counts(mongo_conn) == before
