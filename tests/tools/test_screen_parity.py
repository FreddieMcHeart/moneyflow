"""tools/screen_parity (MF-10/T1, spec 5.1). Mock data only.

Conventions the tests pin, beyond the spec text:
- check names: card checks start with "card." (card.plan_vs_actual, card.where_money_went, card.this_cycle_rows,
  card.transactions_rows, card.to_review, card.plan_ahead, card.overview.income, card.overview.plan,
  card.overview.spent_balance), the tool's own SQL checks start with "sql." (sql.spent, sql.balance,
  sql.categories, sql.coming_up);
- every printed line is "<check> <month> <view>: N compared, M differ", month never empty (a check with no
  month uses "all"); an info line ends with " (info)".
"""

import dataclasses
import re
from datetime import date
from decimal import Decimal as D

import pytest

from moneyflow.core.model import LedgerEntry, PlanLine
from moneyflow.storage import db, store
from tests.core._builders import account, attribute_ruling, fx_rate, owner, tx
from tools.screen_parity import __main__ as parity
from tools.screen_parity import sql

TODAY = date(2026, 2, 10)
LINE = re.compile(r"(\S+) (\S+) (UAH|USD|ALL): (\d+) compared, (\d+) differ( \(info\))?")


def test_bind_turns_a_tag_into_a_named_psycopg_parameter():
    text, params = sql.bind("select 1 where month = {{budget_month}}", {"budget_month": "2026-02"})
    assert text == "select 1 where month = %(budget_month)s"
    assert params == {"budget_month": "2026-02"}


def test_bind_keeps_an_optional_block_whose_tag_is_bound():
    text, params = sql.bind("select 1 where a = 1 [[and category = {{category}}]]", {"category": "Food"})
    assert text.split() == "select 1 where a = 1 and category = %(category)s".split()
    assert params == {"category": "Food"}


def test_bind_drops_an_optional_block_whose_tag_is_not_bound():
    text, params = sql.bind("select 1 where a = 1 [[and category = {{category}}]]", {})
    assert text.split() == "select 1 where a = 1".split()
    assert params == {}


def test_bind_judges_each_optional_block_by_its_own_tag():
    template = "select 1 where a = 1 [[and m = {{budget_month}}]] [[and c = {{category}}]]"
    text, params = sql.bind(template, {"category": "Rent"})
    assert text.split() == "select 1 where a = 1 and c = %(category)s".split()
    assert params == {"category": "Rent"}


def test_load_cards_takes_only_sql_cards_and_not_pivots():
    cards = sql.load_cards()
    assert {"Plan vs Actual", "Where the money went", "This cycle (rows)", "Overview", "History by month (rows)",
            "Plan ahead", "Transactions (rows)", "To review"} <= set(cards)
    assert not {"By category", "History by month", "Transactions by category"} & set(cards)
    assert all(text.lstrip().lower().startswith(("select", "with")) for text in cards.values())


def test_load_cards_reads_the_given_directory(tmp_path):
    (tmp_path / "one.json").write_text(
        '{"name": "One", "parameters": [], "cards": ['
        '{"name": "Rows", "sql": "select 1", "display": "table"},'
        '{"name": "Pivot", "pivot": {"source": "Rows"}, "display": "pivot"}]}')
    assert sql.load_cards(tmp_path) == {"Rows": "select 1"}


# ---------------------------------------------------------------- seeded database


def _e(tid, category, subcategory, amount, day, month=2, *, currency="UAH", status="kept", direction="expense",
       account_id="acc1", uah=None):
    amount_uah = D(amount) if currency == "UAH" else (None if uah is None else D(uah))
    return LedgerEntry(tid, 0, date(2026, month, day), account_id, category, subcategory, D(amount), currency,
                       status, None, "rule:r", direction, None, f"2026-{month:02d}", amount_uah, None, None)


def _p(pid, month, category, subcategory, amount, currency="UAH"):
    return PlanLine(pid, month, category, subcategory, currency, D(amount), None, False)


def _facts():
    return (
        tx("pay1", account_id="inc", amount="1000.00", direction="income", description="Salary Jan", day=1),
        tx("pay2", account_id="inc", amount="2000.00", direction="income", description="Salary Feb", day=1, month=2),
        tx("usdpay", account_id="inc_usd", amount="100.00", currency="USD", direction="income",
           description="Contract USD", day=3, month=2),
        tx("k1", amount="30.00", description="Grocery Alpha", day=6, month=1),
        tx("j1", amount="120.50", description="Grocery Beta", day=5, month=2),
        tx("j2", amount="500.00", description="Rent Feb", day=2, month=2),
        tx("j3", account_id="acc_usd", amount="10.00", currency="USD", description="Online", day=7, month=2),
        tx("u1", amount="15.00", description="Mystery", day=8, month=2),
    )


def _ledger():
    return (
        _e("pay1", "Income", None, "1000.00", 1, 1, account_id="inc", direction="income"),
        _e("pay2", "Income", None, "2000.00", 1, account_id="inc", direction="income"),
        _e("usdpay", "Income", None, "100.00", 3, currency="USD", account_id="inc_usd", direction="income",
           uah="4200.00"),
        _e("k1", "Food", "Groceries", "-30.00", 6, 1),
        _e("j1", "Food", "Groceries", "-120.50", 5),
        _e("j2", "Rent", "Housing", "-500.00", 2),
        _e("j3", "Food", "Groceries", "-10.00", 7, currency="USD", account_id="acc_usd", uah="-420.00"),
        _e("u1", None, None, "-15.00", 8, status="unresolved"),
    )


def _plan():
    return (
        _p("p1", "2026-01", "Food", "Groceries", "40.00"),
        _p("p2", "2026-02", "Food", "Groceries", "300.00"), _p("p3", "2026-02", "Rent", "Housing", "500.00"),
        _p("p4", "2026-02", "Food", "Cafe", "10.00", "USD"), _p("p5", "2026-03", "Food", "Groceries", "310.00"),
    )


def _seed(conn):
    db.replace_imported(
        conn, owners=(owner(),),
        accounts=(dataclasses.replace(account("inc", role="income"), name="Salary"),
                  dataclasses.replace(account("acc1"), name="Card Main"),
                  dataclasses.replace(account("acc_usd", "USD"), name="Card USD"),
                  dataclasses.replace(account("inc_usd", "USD", role="income"), name="Salary USD")),
        transactions=_facts(), rules=(),
        rulings=(attribute_ruling("pay1", "2026-01"), attribute_ruling("pay2", "2026-02"),
                 attribute_ruling("usdpay", "2026-02")),
        categories=("Food", "Income", "Rent"), people=(),
        fx_rates=(fx_rate(1, "40"), fx_rate(1, "42", month=2), fx_rate(1, "45", month=3)), plan_lines=_plan(), category_colours={})
    db.save_ledger(conn, _ledger(), summaries=(), built_for=TODAY)


def _named(lines, check):
    return [line for line in lines if line.check == check]


def test_a_clean_run_compares_every_check_for_every_month_and_view_and_nothing_differs(conn):
    _seed(conn)
    lines = parity.run(conn, TODAY)
    assert lines
    assert [line for line in lines if line.differ and not line.info] == []
    assert all(line.compared > 0 for line in lines)
    names = {line.check for line in lines}
    assert {"card.plan_vs_actual", "card.where_money_went", "card.this_cycle_rows", "card.transactions_rows",
            "card.to_review", "card.plan_ahead", "card.overview.income", "card.overview.plan",
            "card.overview.spent_balance", "sql.spent", "sql.balance", "sql.coming_up"} <= names
    assert "sql.categories" not in names  # the Categories page has no money any more (MF-15/T2)
    spent = _named(lines, "sql.spent")
    assert {(line.month, line.view) for line in spent} == {
        (m, v) for m in ("2026-01", "2026-02") for v in ("UAH", "USD", "ALL")}


def test_the_month_option_limits_the_run_to_that_month(conn):
    _seed(conn)
    lines = parity.run(conn, TODAY, month="2026-01")
    months = {line.month for line in lines}
    assert "2026-01" in months and "2026-02" not in months


def test_a_difference_in_one_card_shows_in_that_check_only(conn):
    _seed(conn)
    cards = sql.load_cards()
    cards["Plan ahead"] = (
        'select budget_month as "Month", category as "Category", subcategory as "Subcategory", '
        'currency as "Currency", sum(amount) + 1 as "Plan" from plan_lines where budget_month > \'2026-02\' '
        "group by 1, 2, 3, 4")
    lines = parity.run(conn, TODAY, cards=cards)
    assert sum(line.differ for line in _named(lines, "card.plan_ahead")) > 0
    assert [line.check for line in lines if line.differ and not line.info] == ["card.plan_ahead"] * sum(
        1 for line in lines if line.differ and not line.info)


def test_the_overview_card_income_is_compared_with_the_all_view_not_the_uah_view(conn):
    _seed(conn)  # February income: 2000.00 hryvnia plus 100.00 USD worth 4200.00 hryvnia
    lines = _named(parity.run(conn, TODAY), "card.overview.income")
    february = [line for line in lines if line.month == "2026-02"]
    assert {line.view for line in lines} == {"ALL"}
    assert len(february) == 1 and february[0].compared > 0 and february[0].differ == 0


def test_the_overview_card_spent_and_balance_are_information_not_a_failure(conn):
    _seed(conn)  # the card spent counts the unresolved 15.00 row, the screens spent does not
    lines = _named(parity.run(conn, TODAY), "card.overview.spent_balance")
    assert lines and all(line.info for line in lines)
    assert any(line.differ > 0 for line in lines)


def test_main_exits_0_on_a_clean_database_and_prints_counts_only(conn, db_url, capsys):
    _seed(conn)
    assert parity.main(["--database-url", db_url]) == 0
    out = capsys.readouterr().out
    printed = [row for row in out.splitlines() if row.strip()]
    assert printed and all(LINE.fullmatch(row) for row in printed)
    assert [row for row in printed if "card.overview.spent_balance" in row and row.endswith("(info)")]
    for forbidden in ("Food", "Rent", "Groceries", "120.50", "pay1", "j1"):
        assert forbidden not in out


def test_main_exits_1_when_a_non_info_check_differs(conn, db_url, monkeypatch, capsys):
    _seed(conn)
    cards = sql.load_cards()
    assert "Plan ahead" in cards
    cards["Plan ahead"] = cards["Plan ahead"].replace('sum(amount) as "Plan"', 'sum(amount) + 1 as "Plan"')
    assert cards["Plan ahead"] != sql.load_cards()["Plan ahead"]
    monkeypatch.setattr(sql, "load_cards", lambda *args, **kwargs: cards)
    monkeypatch.setattr(parity, "load_cards", lambda *args, **kwargs: cards, raising=False)
    assert parity.main(["--database-url", db_url]) == 1
    differing = [row for row in capsys.readouterr().out.splitlines()
                 if (m := LINE.fullmatch(row)) and m[5] != "0" and not m[6]]
    assert differing and all(row.startswith("card.plan_ahead ") for row in differing)


# ---------------------------------------------------------------- --compare-url (MF-10/T5)


def _seed_via_store(target):
    store.replace_imported(
        target, owners=(owner(),),
        accounts=(dataclasses.replace(account("inc", role="income"), name="Salary"),
                  dataclasses.replace(account("acc1"), name="Card Main"),
                  dataclasses.replace(account("acc_usd", "USD"), name="Card USD"),
                  dataclasses.replace(account("inc_usd", "USD", role="income"), name="Salary USD")),
        transactions=_facts(), rules=(),
        rulings=(attribute_ruling("pay1", "2026-01"), attribute_ruling("pay2", "2026-02"),
                 attribute_ruling("usdpay", "2026-02")),
        categories=("Food", "Income", "Rent"), people=(),
        fx_rates=(fx_rate(1, "40"), fx_rate(1, "42", month=2), fx_rate(1, "45", month=3)), plan_lines=_plan(), category_colours={})


def _changed_ledger():
    return tuple(dataclasses.replace(e, amount=D("-121.50"), amount_uah=D("-121.50")) if e.transaction_id == "j1" else e
                 for e in _ledger())


def test_compare_url_on_the_same_seed_in_both_stores_exits_0_and_prints_counts_only(
        conn, mongo_conn, db_url, mongo_db_url, capsys):
    for target in (conn, mongo_conn):
        _seed_via_store(target)
        store.save_ledger(target, _ledger(), summaries=(), built_for=TODAY)
    assert parity.main(["--database-url", db_url, "--compare-url", mongo_db_url]) == 0
    out = capsys.readouterr().out
    assert [row for row in out.splitlines() if "differ 0" in row]
    assert not [row for row in out.splitlines() if re.search(r"differ [1-9]", row)]
    for forbidden in ("Food", "Rent", "Groceries", "120.50", "pay1", "j1", "Salary", "Card Main"):
        assert forbidden not in out


def test_compare_url_exits_1_when_one_mongo_ledger_row_has_another_amount(
        conn, mongo_conn, db_url, mongo_db_url, capsys):
    for target in (conn, mongo_conn):
        _seed_via_store(target)
    store.save_ledger(conn, _ledger(), summaries=(), built_for=TODAY)
    store.save_ledger(mongo_conn, _changed_ledger(), summaries=(), built_for=TODAY)
    assert parity.main(["--database-url", db_url, "--compare-url", mongo_db_url]) == 1
    out = capsys.readouterr().out
    assert re.search(r"differ [1-9]", out)
    for forbidden in ("Food", "Rent", "Groceries", "120.50", "121.50", "pay1", "j1", "Salary", "Card Main"):
        assert forbidden not in out


# ---------------------------------------------------------------- red tests for the T5 review findings (compare_stores)


@dataclasses.dataclass(frozen=True)
class _Meta:
    months: tuple


def _stub_services(monkeypatch, left, right, left_months, right_months, calls):
    def meta(target, today):
        months = left_months if target is left else right_months
        if months is None:
            raise RuntimeError("down")
        return _Meta(months)

    def recorder(name):
        def fn(target, today, **kw):
            if "month" in kw:
                calls.append((name, kw["month"], target is left))
            return name
        return fn

    monkeypatch.setattr(parity.service, "meta", meta)
    for name in ("months", "plan", "cycle", "transactions", "categories"):
        monkeypatch.setattr(parity.service, name, recorder(name))


def test_compare_stores_counts_a_difference_when_meta_raises_on_both_stores():
    result = parity.compare_stores(object(), object(), date(2026, 1, 15))
    assert sum(differ for _, differ in result.values()) >= 1


def test_compare_stores_compares_a_month_only_the_right_store_has(monkeypatch):
    left, right, calls = object(), object(), []
    _stub_services(monkeypatch, left, right, ("2026-01",), ("2026-01", "2026-02"), calls)
    parity.compare_stores(left, right, date(2026, 2, 15))
    assert ("cycle", "2026-02", True) in calls


def test_compare_stores_uses_the_union_of_both_stores_months(monkeypatch):
    left, right, calls = object(), object(), []
    _stub_services(monkeypatch, left, right, ("2026-01",), ("2026-02",), calls)
    parity.compare_stores(left, right, date(2026, 2, 15))
    assert {m for name, m, _ in calls if name == "cycle"} == {"2026-01", "2026-02"}


def test_outcome_tells_two_errors_of_one_class_apart():
    def boom(message):
        def call():
            raise ValueError(message)
        return call
    assert parity._outcome(boom("a")) != parity._outcome(boom("b"))


def test_differing_error_messages_count_as_a_difference_and_are_never_printed(monkeypatch, capsys):
    left, right = object(), object()

    def months(target, today, view):
        raise ValueError("secret-left" if target is left else "secret-right")

    monkeypatch.setattr(parity.service, "meta", lambda target, today: _Meta(()))
    monkeypatch.setattr(parity.service, "months", months)
    monkeypatch.setattr(parity.service, "plan", lambda target, today, view: "same")
    counts = parity.compare_stores(left, right, date(2026, 2, 15))
    assert parity._compare_report(counts) >= 1
    out = capsys.readouterr().out
    assert "secret" not in out


def test_compare_stores_compares_categories_once_with_no_month_or_view(monkeypatch):
    # MF-15/T2 review: categories() takes no month or view, so a call with them raises on both stores alike
    left, right = object(), object()
    monkeypatch.setattr(parity.service, "meta", lambda target, today: _Meta(("2026-01",)))
    for name in ("months", "plan", "cycle", "transactions"):
        monkeypatch.setattr(parity.service, name, lambda target, today, **kw: "same")
    monkeypatch.setattr(parity.service, "categories", lambda target, today: "left" if target is left else "right")
    counts = parity.compare_stores(left, right, date(2026, 1, 15))
    assert counts["categories"] == [1, 1]
