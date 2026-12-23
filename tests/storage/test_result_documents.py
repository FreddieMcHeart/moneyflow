"""The documents a build is stored as, field by field and encoded. No database: the inputs are built by hand."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest
from bson.decimal128 import Decimal128

from moneyflow.core.model import CashEdit, LedgerEntry, Ruling, Transfer
from moneyflow.core.reports import MonthSummary
from moneyflow.storage import store
from tests.core._builders import account, debt_account, inputs, investment_account, tx

_KYIV_WINTER = timezone(timedelta(hours=2))


def _money(value: str) -> Decimal128:
    return Decimal128(value)


def _entry(
    tid: str, day: int, amount: str, category: str | None, *, part: int = 0, subcategory: str | None = None,
    account_id: str = "acc1", status: str = "kept", direction: str = "expense", month: str | None = "2026-01",
    reason: str | None = None,
) -> LedgerEntry:
    return LedgerEntry(
        tid, part, date(2026, 1, day), account_id, category, subcategory, D(amount), "UAH",
        status, reason, None, direction, None, month, D(amount), None, None,  # type: ignore[arg-type]
    )


_LEDGER = (
    _entry("t1", 5, "-10.005", "Food"),
    _entry("t2", 6, "-10.005", "Food"),
    _entry("t2", 6, "-4.00", "Food", part=1, subcategory="cafe"),
    _entry("t3", 7, "7.00", "Income", direction="income", month=None),
    _entry("fund-row", 8, "-30.00", "Investments", subcategory="Fund"),
    _entry("transfer:tr1", 12, "-200.00", None, account_id="cash", status="excluded", reason="debt"),
    _entry("cash-edit:c1", 12, "-25.00", "Transport", account_id="cash"),
    _entry("m1", 14, "-10.005", "misc", account_id="cash"),
    _entry("m2", 14, "-10.005", "misc", account_id="cash", part=1),
)


def _category(ruling_id: str, transaction_id: str, created_by: str) -> Ruling:
    return Ruling(ruling_id, transaction_id, "category", {"category": "Food", "subcategory": None}, created_by)


def _inputs():
    base = inputs(
        transactions=(
            replace(tx("t1", description="cafe", comment="lunch", day=5), mcc=5812),
            tx("t2", description="market", day=6),
            tx("t3", description="pay", direction="income", day=7),
            tx("fund-row", description="fund", day=8),
            tx("m1", account_id="cash", description="bread", day=14, source="manual"),
            tx("m2", account_id="cash", description="milk", day=14, source="manual"),
        ),
        rulings=(
            _category("r1", "t1", "import"),
            _category("r2", "t1", "operator"),
            _category("r3", "t2", "operator"),
            _category("r4", "t3", "operator"),
            _category("r5", "t3", "import"),
            Ruling("r6", "m1", "attribute", {"budget_month": "2026-01"}, "operator"),
        ),
        accounts=(
            account(),
            replace(account("cash", kind="cash", cash_from=date(2026, 1, 10)), cash_opening=D("1000.00")),
            debt_account(),
            investment_account(),
        ),
        categories=frozenset({"Food", "Income", "Investments", "Transport", "misc"}),
    )
    transfer = Transfer(
        "tr1", date(2026, 1, 12), datetime(2026, 1, 12, 15, 30, 45, 123456, tzinfo=_KYIV_WINTER), "cash", "alice",
        D("200.00"), "UAH", "loan", datetime(2026, 1, 12, 16, 0),
    )
    spending = CashEdit(
        "c1", date(2026, 1, 12), datetime(2026, 1, 12, 9, 15, 0, 7), "spending", D("-25.00"), D("775.00"),
        "Transport", None, datetime(2026, 1, 12, 9, 15),
    )
    correction = CashEdit(
        "c2", date(2026, 1, 13), datetime(2026, 1, 13, 9, 0), "correction", D("5.00"), D("780.00"),
        None, None, datetime(2026, 1, 13, 9, 0),
    )
    return replace(base, transfers=(transfer,), cash_edits=(spending, correction))


_SUMMARY = MonthSummary(
    "2026-01", date(2026, 1, 1), date(2026, 1, 31), False, 31, 0,
    {"UAH": D("100.00")}, {"UAH": D("-10.005")}, D("90.00"),
)


@pytest.fixture(scope="module")
def results():
    return store.result_documents(_LEDGER, summaries=(_SUMMARY,), inputs=_inputs())


def _by_id(docs: list[dict]) -> dict[str, dict]:
    return {d["_id"]: d for d in docs}


def test_entry_documents_carry_what_the_transactions_page_needs(results):
    docs = _by_id(results["ledger_entries"])
    assert len(results["ledger_entries"]) == len(docs) == len(_LEDGER)
    assert docs["t1|0"] == {
        "_id": "t1|0", "transaction_id": "t1", "part": 0, "date": datetime(2026, 1, 5), "account_id": "acc1",
        "category": "Food", "subcategory": "", "amount": _money("-10.01"), "currency": "UAH", "status": "kept",
        "reason": None, "decided_by": None, "direction": "expense", "via": None, "budget_month": "2026-01",
        "amount_uah": _money("-10.01"), "rate": None, "rate_kind": None, "description": "cafe", "comment": "lunch",
        "time": datetime(2026, 1, 5, 12, 0), "mcc": 5812, "whole_row": True, "ruling_owner": "import",
    }


def test_minted_rows_take_their_text_and_time_from_the_expanded_inputs(results):
    docs = _by_id(results["ledger_entries"])
    fields = ("description", "comment", "time", "mcc", "whole_row", "ruling_owner")
    got = {i: {f: docs[i].get(f, "no field") for f in fields} for i in ("transfer:tr1|0", "cash-edit:c1|0")}
    assert got == {
        "transfer:tr1|0": {
            "description": "Alice", "comment": "loan", "time": datetime(2026, 1, 12, 13, 30, 45, 123456),
            "mcc": None, "whole_row": True, "ruling_owner": None,
        },
        "cash-edit:c1|0": {
            "description": "Cash edit", "comment": "", "time": datetime(2026, 1, 12, 9, 15, 0, 7), "mcc": None,
            "whole_row": True, "ruling_owner": None,
        },
    }


def test_whole_row_is_the_only_entry_of_its_transaction_and_part_0(results):
    got = {d["_id"]: d.get("whole_row") for d in results["ledger_entries"]}
    assert {i: got[i] for i in ("t1|0", "t2|0", "t2|1", "m1|0", "m2|1")} == {
        "t1|0": True, "t2|0": False, "t2|1": False, "m1|0": True, "m2|1": False,
    }


def test_ruling_owner_is_the_category_ruling_and_import_wins(results):
    got = {d["_id"]: d.get("ruling_owner", "no field") for d in results["ledger_entries"]}
    assert {i: got[i] for i in ("t1|0", "t2|0", "t2|1", "t3|0", "m1|0", "m2|1")} == {
        "t1|0": "import", "t2|0": "operator", "t2|1": "operator", "t3|0": "import", "m1|0": None, "m2|1": None,
    }


def test_summary_documents_hold_nothing_that_depends_on_the_day(results):
    assert results["month_summaries"] == [{
        "_id": "2026-01|UAH", "budget_month": "2026-01", "currency": "UAH", "income": _money("100.00"),
        "total_actual": _money("-10.01"), "cycle_start": datetime(2026, 1, 1), "cycle_end": datetime(2026, 1, 31),
    }]


def _cell(category: str, subcategory: str, spent: str, count: int, day: int) -> dict:
    return {
        "category": category, "subcategory": subcategory, "currency": "UAH", "spent": _money(spent),
        "spent_uah": _money(spent), "spent_count": count, "income": _money("0.00"), "income_uah": _money("0.00"),
        "income_count": 0, "last_kept": datetime(2026, 1, day),
    }


def test_month_total_documents(results):
    income = {
        "category": "Income", "subcategory": "", "currency": "UAH", "spent": _money("0.00"),
        "spent_uah": _money("0.00"), "spent_count": 0, "income": _money("7.00"), "income_uah": _money("7.00"),
        "income_count": 1, "last_kept": datetime(2026, 1, 7),
    }
    assert _by_id(results["month_totals"]) == {
        "2026-01": {"_id": "2026-01", "cells": [
            _cell("Food", "", "-20.02", 2, 6),
            _cell("Food", "cafe", "-4.00", 1, 6),
            _cell("Investments", "Fund", "-30.00", 1, 8),
            _cell("Transport", "", "-25.00", 1, 12),
            _cell("misc", "", "-20.02", 2, 14),
        ]},
        "none": {"_id": "none", "cells": [income]},
    }


def test_totals_add_up_the_rounded_rows(results):
    """Two rows of 10.005 are 20.02 as stored; rounding their sum would give 20.01."""
    got = {
        (c["category"], c["subcategory"]): c["spent_uah"]
        for d in results["month_totals"] for c in d["cells"] if c["category"] in ("Food", "misc")
    }
    assert got == {("Food", ""): _money("-20.02"), ("Food", "cafe"): _money("-4.00"), ("misc", ""): _money("-20.02")}


def test_account_total_documents_have_only_the_fields_of_their_kind(results):
    assert _by_id(results["account_totals"]) == {
        "alice": {"_id": "alice", "moved": _money("200.00")},
        "cash": {"_id": "cash", "days": [
            {"date": datetime(2026, 1, 12), "amount": _money("-25.00")},
            {"date": datetime(2026, 1, 13), "amount": _money("5.00")},
            {"date": datetime(2026, 1, 14), "amount": _money("-20.02")},
        ]},
        "fund": {"_id": "fund", "contributed": _money("30.00"), "withdrawn": _money("0.00")},
    }
