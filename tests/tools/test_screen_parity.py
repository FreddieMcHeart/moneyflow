"""Synthetic rows only; no real data."""

from dataclasses import replace
from datetime import date

import pytest

from moneyflow.core.cycles import build_cycles
from moneyflow.core.reports import month_summaries
from moneyflow.storage import db
from tests.services.test_screens import TODAY, _seed
from tools.screen_parity import __main__ as parity
from tools.screen_parity import sql


def test_bind_makes_parameters_and_drops_unbound_optional_clauses():
    text = "select 1 where a = {{month}} [[ and b = {{category}} ]] and c like 'x%'"
    assert sql.bind(text, {"month": "2026-01"}) == ("select 1 where a = %(month)s  and c like 'x%%'", {"month": "2026-01"})
    kept, used = sql.bind(text, {"month": "2026-01", "category": "Food"})
    assert "b = %(category)s" in kept and used == {"month": "2026-01", "category": "Food"}
    assert "category" not in sql.bind(text, {"month": "2026-01", "category": None})[0]


def test_bind_without_tags_leaves_percent_signs_alone():
    assert sql.bind("select 'a%'", {}) == ("select 'a%'", {})


def test_bind_refuses_a_required_tag_with_no_value():
    with pytest.raises(KeyError):
        sql.bind("select {{month}}", {})


def test_the_cards_with_sql_are_loaded_from_the_repo():
    cards = sql.load_cards()
    assert len(cards) == 8 and {"Plan vs Actual", "Overview", "To review", "Plan ahead"} <= set(cards)


def _with_summaries(conn):
    _seed(conn)
    inputs = db.load_inputs(conn, today=TODAY)
    ledger = db.load_ledger(conn)
    summaries = month_summaries(ledger, build_cycles(list(ledger), inputs), inputs)
    db.save_ledger(conn, ledger, summaries=summaries, built_for=TODAY)


def test_every_check_agrees_on_a_seeded_database(conn):
    _with_summaries(conn)
    lines = parity.run(conn, TODAY)
    assert {line.check for line in lines if line.month == "2026-01"} >= {
        "cycle.stats", "cycle.categories", "categories", "transactions.groups", "transactions.rows",
        "transactions.to_review", "months.overview"}
    assert [str(line) for line in lines if line.differ and not line.info] == []
    assert all(line.compared > 0 for line in lines if line.check == "cycle.stats")
    cards = {line.check: line.compared for line in lines if line.check.startswith("card.") and line.view != "USD"}
    assert cards["card.plan_vs_actual"] == 2 and cards["card.transactions"] == 4 and cards["card.to_review"] == 1
    assert cards["card.overview"] == 1 and cards["card.plan_ahead"] == 1 and cards["card.this_cycle_rows"] == 2


def test_a_number_changed_on_one_side_is_reported_and_exits_nonzero(conn, db_url, monkeypatch, capsys):
    _with_summaries(conn)
    real = parity.screens.cycle

    def wrong(conn, **kw):
        out = real(conn, **kw)
        return replace(out, stats=replace(out.stats, spent=out.stats.spent + 1))

    monkeypatch.setattr(parity.screens, "cycle", wrong)
    assert parity.main(["--database-url", db_url]) == 1
    printed = capsys.readouterr().out
    assert "cycle.stats 2026-01 UAH: 5 compared, 1 differ" in printed
    assert "50.00" not in printed and "Latte" not in printed


def test_a_difference_marked_info_does_not_fail_the_run(db_url, monkeypatch, capsys):
    monkeypatch.setattr(parity, "run", lambda conn, today, month=None: [parity.Line("x", "m", "UAH", 2, 1, info=True)])
    assert parity.main(["--database-url", db_url]) == 0
    assert "1 checks, 0 differ" in capsys.readouterr().out


def test_a_fractional_rate_is_floored_the_same_way_by_core_and_sql(conn):
    _with_summaries(conn)
    conn.execute("update fx_rates set rate = 40.1267")
    lines = parity.run(conn, TODAY)
    assert [str(line) for line in lines if line.differ and not line.info] == []
    assert any(line.check == "cycle.stats" and line.view == "ALL" for line in lines)


def test_compare_url_is_not_implemented(capsys):
    assert parity.main(["--compare-url", "x://y"]) == 2
    assert "not implemented until MF-10/T5" in capsys.readouterr().out


def test_month_filter_runs_one_month(conn, monkeypatch):
    _with_summaries(conn)
    real = parity.screens.meta
    monkeypatch.setattr(parity.screens, "meta", lambda c, today: replace(real(c, today=today), months=("2026-01", "2025-12")))
    assert {line.month for line in parity.run(conn, TODAY, month="2026-01") if line.check != "refused"} == {"2026-01"}
