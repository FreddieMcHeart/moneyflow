"""Every Postgres constraint on ledger_entries and month_summaries, refused by the MongoDB store by name."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.storage import mongo, mongo_checks
from moneyflow.storage.mongo_checks import StoreRefused
from tests.storage.test_mongo_ledger import entry, save, seed, summary


@pytest.fixture
def kept(mongo_conn):
    """A store holding one good ledger; a refused save must leave exactly this behind."""
    seed(mongo_conn, ["t1", "t2"])
    save(mongo_conn, (entry("t1"),), (summary(),))
    return mongo_conn


def _state(store) -> list[dict]:
    return [list(store.db[c].find()) for c in ("ledger_entries", "month_summaries")]


def _refused(store, constraint: str, ledger, summaries=()) -> None:
    before = _state(store)
    with pytest.raises(StoreRefused) as refusal:
        save(store, ledger, summaries)
    assert refusal.value.constraint == constraint
    assert str(refusal.value) == constraint
    assert _state(store) == before


# NOT NULL: fields a LedgerEntry or MonthSummary can carry as None into a document.
_ENTRY_NONE = ("transaction_id", "part", "date", "account_id", "amount", "currency", "status", "direction")
_SUMMARY_NONE = ("budget_month", "cycle_start")


@pytest.mark.parametrize("field", _ENTRY_NONE)
def test_ledger_entry_not_null(kept, field):
    _refused(kept, f"ledger_entries_{field}_not_null", (replace(entry("t2"), **{field: None}),))


@pytest.mark.parametrize("field", _SUMMARY_NONE)
def test_month_summary_not_null(kept, field):
    _refused(kept, f"month_summaries_{field}_not_null", (entry("t2"),), (replace(summary("2026-02"), **{field: None}),))


def test_month_summary_currency_not_null(kept):
    bad = replace(summary("2026-02"), income={None: Decimal(1)}, total_actual={})
    _refused(kept, "month_summaries_currency_not_null", (entry("t2"),), (bad,))


def _documents() -> tuple[list[dict], list[dict]]:
    """One good ledger entry document and one good month summary document, as check_ledger receives them."""
    entry_doc = {
        "transaction_id": "t", "part": 0, "date": date(2026, 1, 1), "account_id": "a", "category": None,
        "subcategory": "", "amount": Decimal(0), "currency": "UAH", "status": "kept", "direction": "income",
        "budget_month": None, "rate": None, "rate_kind": None, "description": "", "comment": "",
        "time": datetime(2026, 1, 1), "whole_row": True,
    }
    summary_doc = {
        "budget_month": "2026-01", "currency": "UAH", "income": Decimal(0), "total_actual": Decimal(0),
        "cycle_start": date(2026, 1, 1),
    }
    return [entry_doc], [summary_doc]


@pytest.mark.parametrize(
    ("collection", "field"),
    [(c, f) for c, fields in mongo_checks.REQUIRED.items() for f in fields],
)
def test_every_required_field_is_refused_when_missing(collection, field):
    """All REQUIRED fields, including the ones a LedgerEntry or MonthSummary can never carry as None."""
    entries, summaries = _documents()
    (entries if collection == "ledger_entries" else summaries)[0][field] = None
    with pytest.raises(StoreRefused) as refusal:
        mongo_checks.check_ledger(entries, summaries, transaction_ids={"t"}, account_ids={"a"}, categories=set())
    assert refusal.value.constraint == f"{collection}_{field}_not_null"


_BAD_ENTRY = {
    "ledger_entries_status_check": {"status": "pending"},
    "ledger_entries_direction_check": {"direction": "transfer"},
    "ledger_entries_sign_check": {"direction": "expense", "amount": Decimal("5.00")},
    "ledger_entries_rate_check": {"rate": Decimal("0")},
    "ledger_entries_rate_kind_check": {"rate_kind": "mid"},
    "ledger_entries_currency_check": {"currency": "usd"},
    "ledger_entries_budget_month_check": {"budget_month": "2026-13"},
}


@pytest.mark.parametrize("constraint", sorted(_BAD_ENTRY))
def test_ledger_entry_check(kept, constraint):
    _refused(kept, constraint, (entry("t2", **_BAD_ENTRY[constraint]),))


def test_sign_check_refuses_a_negative_income(kept):
    _refused(kept, "ledger_entries_sign_check", (entry("t2", direction="income", amount="-1.00"),))


def test_sign_check_refuses_a_negative_reimbursement(kept):
    _refused(kept, "ledger_entries_sign_check", (entry("t2", direction="reimbursement", amount="-1.00"),))


def test_rate_check_refuses_a_negative_rate(kept):
    _refused(kept, "ledger_entries_rate_check", (entry("t2", rate=Decimal("-1")),))


def test_budget_month_check_refuses_a_trailing_newline(kept):
    _refused(kept, "ledger_entries_budget_month_check", (entry("t2", budget_month="2026-01\n"),))


@pytest.mark.parametrize("constraint", ["month_summaries_currency_check", "month_summaries_budget_month_check"])
def test_month_summary_check(kept, constraint):
    bad = (
        replace(summary("2026-02"), income={"usd": Decimal(1)}, total_actual={})
        if "currency" in constraint
        else summary("2026-00")
    )
    _refused(kept, constraint, (entry("t2"),), (bad,))


def test_foreign_keys(kept):
    _refused(kept, "ledger_entries_transaction_id_fkey", (entry("ghost"),))
    _refused(kept, "ledger_entries_account_id_fkey", (entry("t2", account_id="nobody"),))
    _refused(kept, "ledger_entries_category_fkey", (entry("t2", category="nothing"),))


def test_repeated_keys(kept):
    _refused(kept, "ledger_entries_pkey", (entry("t2"), entry("t2", amount="-2.00")))
    _refused(kept, "month_summaries_pkey", (entry("t2"),), (summary("2026-02"), summary("2026-02")))


def test_null_passes_every_check_and_foreign_key(mongo_conn):
    seed(mongo_conn, ["t1"])
    bare = entry("t1", category=None, budget_month=None, rate=None, rate_kind=None)
    save(mongo_conn, (bare,))
    assert mongo.load_ledger(mongo_conn) == (bare,)


def test_a_refusal_never_carries_a_value(kept):
    with pytest.raises(StoreRefused) as refusal:
        save(kept, (entry("t2", account_id="secret-account-id"),))
    assert "secret" not in str(refusal.value)
