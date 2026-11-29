"""store_compare: grid building, the comparison loop and the CLI. Mock data only."""

import re
from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.model import LedgerEntry
from moneyflow.storage import store
from tests.core._builders import tx
from tests.services.test_queries import _seed_cycle
from tools.store_compare.__main__ import TOOL_NAMES, Outcome, build_grid, main, run


def _entry(tid, category, month, day_date, account_id="acc1", amount="-5.00"):
    return LedgerEntry(tid, 0, day_date, account_id, category, None, Decimal(amount), "UAH", "kept", None,
                       "rule:r", "expense", None, month, None, None, None)


def _entries():
    return (
        _entry("a", "Cafe", "2026-01", date(2026, 1, 2)),
        _entry("b", "Transport", "2026-01", date(2026, 1, 20)),
        _entry("c", "Cafe", "2026-02", date(2026, 2, 3), account_id="acc2"),
        _entry("d", "Cafe", None, date(2026, 3, 1)),
    )


def test_build_grid_month_category_and_date_range():
    grid = build_grid(_entries(), ())
    assert grid["month_summary"] == [("2026-01",), ("2026-02",)]
    assert grid["category_totals"] == [
        (None, None, "2026-01"), ("2026-01-02", "2026-01-20", None),
        (None, None, "2026-02"), ("2026-02-03", "2026-02-03", None)]
    assert grid["spending"] == [
        ("Cafe", "2026-01-02", "2026-01-20"), ("Transport", "2026-01-02", "2026-01-20"), ("Cafe", "2026-02-03", "2026-02-03")]


def test_build_grid_find_transactions_axes():
    transactions = tuple(tx(f"t{i}", description=d) for i, d in enumerate(("Latte shop", "bus ticket", "Кава bar", "zoo")))
    grid = build_grid(_entries(), transactions)["find_transactions"]
    needles = sorted({"Latte", "bus", "Кава", "zoo"})[:3]
    assert len(grid) == 2 * 4 * 2 * 2
    assert {g[2] for g in grid} == {None, *needles}
    assert {g[3] for g in grid} == {None, "acc1"}
    assert {g[4] for g in grid} == {20, 500}
    assert {(g[0], g[1]) for g in grid} == {("2026-01-02", "2026-01-20"), ("2026-02-03", "2026-02-03")}


def test_build_grid_without_budget_months_is_empty():
    grid = build_grid((_entry("d", "Cafe", None, date(2026, 3, 1)),), ())
    assert set(grid) == set(TOOL_NAMES)
    assert all(v == [] for v in grid.values())


def _tools(fn):
    return {n: (lambda url, *args, _n=n: fn(_n, url, *args)) for n in TOOL_NAMES}


def test_run_counts_equal_calls():
    grid = {"spending": [("Cafe", "a", "b"), ("Bus", "a", "b")], "month_summary": [("2026-01",)]}
    outcome = run("postgresql://a", "mongodb://b", grid, _tools(lambda n, url, *args: {"x": args}))
    assert outcome == Outcome(3, [])


def test_run_reports_tool_and_index_of_a_difference():
    def fn(name, url, *args):
        if name == "spending" and args[0] == "Bus":
            return {"UAH": "1.00"} if url.startswith("postgresql") else {"UAH": "1.0"}
        return {"UAH": "1.00"}

    grid = {"spending": [("Cafe", "a", "b"), ("Bus", "a", "b")]}
    assert run("postgresql://a", "mongodb://b", grid, _tools(fn)).different == [("spending", 1)]


def test_run_error_on_one_side_differs_same_error_is_equal():
    def one_sided(name, url, *args):
        if url.startswith("postgresql"):
            raise ValueError("secret detail")
        return 1

    def both(name, url, *args):
        raise ValueError("a" if url.startswith("postgresql") else "b")

    grid = {"month_summary": [("2026-01",)]}
    assert run("postgresql://a", "mongodb://b", grid, _tools(one_sided)).different == [("month_summary", 0)]
    assert run("postgresql://a", "mongodb://b", grid, _tools(both)).different == []


def test_main_equal_backends_prints_counts_only_and_exits_0(conn, mongo_conn, db_url, mongo_db_url, capsys):
    _seed_cycle(conn)
    _seed_cycle(mongo_conn)
    assert main(["--pg", db_url, "--mongo", mongo_db_url]) == 0
    out = capsys.readouterr().out
    lines = out.strip().splitlines()
    assert lines and all(re.fullmatch(r"(calls|equal|different): \d+", line) for line in lines)
    assert int(lines[0].split()[1]) > 0 and lines[2] == "different: 0"
    for forbidden in ("bus", "1000.00", "40.00", "://"):
        assert forbidden not in out


def test_main_exits_1_with_no_calls(conn, mongo_conn, db_url, mongo_db_url, capsys):
    assert main(["--pg", db_url, "--mongo", mongo_db_url]) == 1
    assert "calls: 0" in capsys.readouterr().out


def test_main_exits_1_and_names_the_difference(conn, mongo_conn, db_url, mongo_db_url, capsys):
    _seed_cycle(conn)
    _seed_cycle(mongo_conn)
    ledger = store.load_ledger(mongo_conn)
    changed = tuple(
        e if e.transaction_id != "t2" else LedgerEntry(**{**e.__dict__, "amount": Decimal("-41.00")}) for e in ledger)
    store.save_ledger(mongo_conn, changed, summaries=(), built_for=date(2026, 1, 1))
    assert main(["--pg", db_url, "--mongo", mongo_db_url]) == 1
    out = capsys.readouterr().out
    assert re.search(r"^different: [1-9]\d*$", out, re.M)
    assert re.search(r"^  (spending|category_totals|month_summary) #\d+$", out, re.M)
    assert "41.00" not in out


def test_main_refuses_swapped_urls():
    with pytest.raises(SystemExit) as raised:
        main(["--pg", "mongodb://x/d", "--mongo", "postgresql://x/d"])
    assert raised.value.code == 2
