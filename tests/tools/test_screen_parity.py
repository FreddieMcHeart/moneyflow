"""Synthetic rows only; no real data."""

from dataclasses import replace
from datetime import date

import pytest

from moneyflow.core.cycles import build_cycles
from moneyflow.core.reports import month_summaries
from moneyflow.storage import db
from moneyflow.core.model import FxRate, PlanLine
from tests.core._builders import account, attribute_ruling, owner, tx
from tests.services.test_screens import D, TODAY, _entry, _seed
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


def test_the_overview_card_income_is_the_all_currency_income(conn):
    _seed(conn)
    ledger = db.load_ledger(conn) + (
        _entry("t6", "Salary", None, "100.00", "USD", day=4, direction="income", account_id="acc_usd_inc", uah="4000"),)
    db.replace_imported(
        conn, owners=(owner(),), accounts=(account(), account("acc_usd", "USD"), account("acc_inc", role="income"),
                                           account("acc_usd_inc", "USD", role="income")),
        transactions=(tx("t1", description="Latte Shop", day=2), tx("t2", description="bus", day=3),
                      tx("t3", account_id="acc_inc", amount="1000.00", direction="income", description="Salary", day=1),
                      tx("t4", account_id="acc_usd", amount="2.00", currency="USD", description="app", day=5),
                      tx("t5", description="mystery", day=6),
                      tx("t6", account_id="acc_usd_inc", amount="100.00", currency="USD", direction="income",
                         description="Fee", day=4)),
        rules=(), rulings=(attribute_ruling("t3", "2026-01"), attribute_ruling("t6", "2026-01")),
        categories=("Cafe", "Transport", "Salary"), people=(),
        fx_rates=(FxRate("f1", date(2026, 1, 1), D("40"), "official", "test"),),
        plan_lines=(PlanLine("p1", "2026-01", "Cafe", "Coffee", "UAH", D("20.00"), None, False),
                    PlanLine("p2", "2026-01", "Transport", "", "UAH", D("100.00"), None, False)))
    inputs = db.load_inputs(conn, today=TODAY)
    db.save_ledger(conn, ledger, summaries=month_summaries(ledger, build_cycles(list(ledger), inputs), inputs),
                   built_for=TODAY)
    lines = parity.run(conn, TODAY)
    overview = [line for line in lines if line.check == "card.overview"]
    assert overview and [(line.compared, line.differ) for line in overview] == [(1, 0)]
