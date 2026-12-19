"""tools.month_totals: dump the stored month summaries, compare a later store against the dump."""

from datetime import date
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.storage import mongo
from tools.month_totals.__main__ import compare, dump


def _summary(month: str, currency: str, income: str = "100.00", actual: str = "40.00", cash: str = "5.00") -> dict:
    return mongo._encode_summary({
        "_id": f"{month}|{currency}", "budget_month": month, "currency": currency, "income": Decimal(income),
        "total_actual": Decimal(actual), "cycle_start": date(2026, 1, 1), "cycle_end": date(2026, 1, 31),
        "cycle_open": False, "days_total": 31, "days_left": 0, "cash_in_hand": Decimal(cash),
        "built_for": date(2026, 2, 1),
    })


def _seed(conn, *docs: dict) -> None:
    conn.db.month_summaries.delete_many({})
    conn.db.month_summaries.insert_many(list(docs))


def test_month_totals_round_trip_is_zero(store_conn, tmp_path):
    _seed(store_conn, _summary("2026-01", "UAH"), _summary("2026-01", "USD", income="7.50"))
    path = tmp_path / "totals.txt"
    assert dump(store_conn, path) == 2
    assert compare(store_conn, path) == []


def test_month_totals_reports_a_changed_amount(store_conn, tmp_path):
    _seed(store_conn, _summary("2026-01", "UAH"), _summary("2026-02", "UAH"))
    path = tmp_path / "totals.txt"
    dump(store_conn, path)
    store_conn.db.month_summaries.update_one({"_id": "2026-02|UAH"}, {"$set": {"income": Decimal128("100.01")}})
    lines = compare(store_conn, path)
    assert len(lines) == 1
    assert "2026-02" in lines[0] and "100.00" in lines[0] and "100.01" in lines[0]


def test_month_totals_reports_a_missing_key_both_ways(store_conn, tmp_path):
    _seed(store_conn, _summary("2026-01", "UAH"), _summary("2026-02", "UAH"))
    path = tmp_path / "totals.txt"
    dump(store_conn, path)
    store_conn.db.month_summaries.delete_one({"_id": "2026-02|UAH"})
    store_conn.db.month_summaries.insert_one(_summary("2026-03", "UAH"))
    lines = compare(store_conn, path)
    assert len(lines) == 2
    assert sum("2026-02" in line for line in lines) == 1
    assert sum("2026-03" in line for line in lines) == 1


def test_month_totals_file_is_sorted(store_conn, tmp_path):
    _seed(store_conn, _summary("2026-03", "UAH"), _summary("2026-01", "UAH"), _summary("2026-02", "UAH"))
    path = tmp_path / "totals.txt"
    dump(store_conn, path)
    text = path.read_text()
    assert text.index("2026-01") < text.index("2026-02") < text.index("2026-03")


def test_month_totals_ignores_built_for_and_days_left(store_conn, tmp_path):
    _seed(store_conn, _summary("2026-01", "UAH"), _summary("2026-02", "UAH"))
    path = tmp_path / "totals.txt"
    dump(store_conn, path)
    store_conn.db.month_summaries.update_many(
        {}, {"$set": {"built_for": mongo._day(date(2026, 3, 9)), "days_left": 17}}
    )
    assert compare(store_conn, path) == []


def test_month_totals_reports_a_changed_cycle_end(store_conn, tmp_path):
    _seed(store_conn, _summary("2026-01", "UAH"), _summary("2026-02", "UAH"))
    path = tmp_path / "totals.txt"
    dump(store_conn, path)
    store_conn.db.month_summaries.update_one(
        {"_id": "2026-02|UAH"}, {"$set": {"cycle_end": mongo._day(date(2026, 1, 30))}}
    )
    lines = compare(store_conn, path)
    assert len(lines) == 1
    assert lines[0].startswith("changed: 2026-02|UAH")


# MF-36/T1: dump and compare also cover the ledger

def _seed_ledger(conn, *entries) -> None:
    from tests.storage.test_mongo_ledger import entry

    conn.db.ledger_entries.delete_many({})
    conn.db.ledger_entries.insert_many([mongo._encode_entry(mongo._entry_doc(entry(*e))) for e in entries])


def test_t1_month_totals_dumps_the_ledger_entries(store_conn, tmp_path):
    _seed_ledger(store_conn, ("t1",), ("t2", 0, "-5.50"))
    path = tmp_path / "totals.txt"
    dump(store_conn, path)
    text = path.read_text()
    assert "t1" in text and "t2" in text and "-5.50" in text


@pytest.mark.parametrize("field, value", [
    ("amount", Decimal128("-11.00")), ("category", "misc"), ("status", "excluded"), ("budget_month", "2026-02"),
    ("account_id", "acc2"),
])
def test_t1_month_totals_reports_a_changed_ledger_entry(store_conn, tmp_path, field, value):
    _seed_ledger(store_conn, ("t1",), ("t2",))
    path = tmp_path / "totals.txt"
    dump(store_conn, path)
    assert compare(store_conn, path) == []
    store_conn.db.ledger_entries.update_one({"transaction_id": "t2"}, {"$set": {field: value}})
    lines = compare(store_conn, path)
    assert len(lines) == 1 and "t2" in lines[0]
