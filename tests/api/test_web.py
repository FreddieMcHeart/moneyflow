"""Read-only JSON API (MF-10/T1, spec 3.2): the six GET routes under /api and the error mapping.

The numbers are the ones tests/services/test_screens.py pins on the same seeded database; here they are checked as
JSON: money as strings, dates as ISO strings. Mock data only.
"""

import dataclasses
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneyflow.api import web
from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from moneyflow.core.model import BalanceRate, BankBalance, BuildRefused
from moneyflow.services import screens
from moneyflow.services.change import Busy
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import TODAY as BUILD_TODAY
from tests.core._builders import account, attribute_ruling, debt_account, fx_rate, owner, tx
from tests.services import test_salary
from tests.services.not_counted_seed import plant_ruling
from tests.settings_helpers import by_calendar, in_currency, put_settings
from tests.storage.test_category_rulings import seed_rebuildable
from tests.services.test_screens import CATEGORIES, TODAY, _e, _ledger, _p, _plan, _rates, seed, seed_days, unconvert

MONTH_ROUTES = ("/api/cycle", "/api/transactions")
CURRENCY_ROUTES = ("/api/cycle", "/api/months", "/api/transactions", "/api/plan")
ALL_ROUTES = ("/api/meta", "/api/cycle", "/api/months", "/api/transactions", "/api/plan", "/api/categories")


def _client(url, **kwargs):
    return TestClient(create_app(url, today=lambda: TODAY, gate=Local()), base_url="http://127.0.0.1", **kwargs)


@pytest.fixture
def client(mongo_db_url, mongo_conn):
    seed(mongo_conn)
    return _client(mongo_db_url)


@pytest.fixture
def empty_client(mongo_db_url, mongo_conn):
    return _client(mongo_db_url)


def _build_client(url):
    return TestClient(create_app(url, today=lambda: BUILD_TODAY, gate=Local()), base_url="http://127.0.0.1")


def _get(client, path, **params):
    response = client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _row(tid, date, description, account, category, subcategory, amount, currency, uah, mcc=None):
    return {"transaction_id": tid, "part": 0, "date": date, "description": description, "account": account,
            "category": category, "subcategory": subcategory, "amount": amount, "currency": currency,
            "amount_uah": uah, "mcc": mcc, "editable": True, "ruled": False, "salary": False}


F7 = _row("f7", "2026-02-08", "Mystery USD", "Card USD", None, None, "-3.00", "USD", None)
F4 = _row("f4", "2026-02-05", "Mystery Feb", "Card Main", None, None, "-75.00", "UAH", "-75.00")
F2 = _row("f2", "2026-02-04", "Latte Shop", "Card Main", "Food", "Cafe", "-50.25", "UAH", "-50.25", "5812")


def _ids(rows):
    return [r["transaction_id"] for r in rows]


def _groups(body):
    return [(g["category"], g["subcategory"], g["count"], g["total"], _ids(g["rows"]))
            for g in body["groups"] if g["category"] != "Income"]


# ---------------------------------------------------------------- meta


def test_meta(client):
    assert _get(client, "/api/meta") == {
        "months": ["2026-02", "2026-01"], "open_month": "2026-02", "categories": list(CATEGORIES),
        "category_colours": {}, "to_review_count": 3, "today": "2026-02-10", "waiting_salaries": [],
        "not_live": None, "base_currency": "UAH", "currencies": ["UAH", "USD"], "months_by": "salary",
        "version": version("moneyflow"),
        "me": {"email": "local", "role": "owner", "people": False, "language": None}}


def test_meta_of_an_empty_store(empty_client):
    assert _get(empty_client, "/api/meta") == {
        "months": [], "open_month": None, "categories": [], "category_colours": {}, "to_review_count": 0,
        "today": "2026-02-10", "waiting_salaries": [], "not_live": None, "base_currency": "UAH",
        "currencies": ["UAH", "USD"], "months_by": "salary", "version": version("moneyflow"),
        "me": {"email": "local", "role": "owner", "people": False, "language": None}}


def test_meta_version_is_the_installed_package_version(client, monkeypatch):
    monkeypatch.setattr(web, "version", lambda name: "9.8.7" if name == "moneyflow" else "other", raising=False)
    assert _get(client, "/api/meta").get("version") == "9.8.7"


def test_meta_carries_the_colour_map(mongo_db_url, mongo_conn):
    colours = {"Food": "#e8a87c", "Rent": "#8fb8de"}
    seed(mongo_conn, colours=colours)
    assert _get(_client(mongo_db_url), "/api/meta")["category_colours"] == colours


def test_the_url_comes_from_the_environment_when_none_is_given(mongo_db_url, mongo_conn, monkeypatch):
    seed(mongo_conn)
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", mongo_db_url)
    body = _get(TestClient(create_app(None, today=lambda: TODAY, gate=Local()), base_url="http://127.0.0.1"), "/api/meta")
    assert body["open_month"] == "2026-02"


# ---------------------------------------------------------------- cycle


def test_cycle_defaults_to_the_open_month(client):
    body = _get(client, "/api/cycle", currency="UAH")
    assert body["headline"] == {"month": "2026-02", "start": "2026-02-01", "end": None, "open": True, "day": 10,
                                "days_total": 31, "days_left": 21}
    assert body["stats"] == {"income": "2000.00", "income_count": 1, "plan": "1260.00", "plan_categories": 3,
                             "spent": "1050.25", "spent_pct_of_plan": 83, "left": "209.75", "per_day_left": "9.99"}
    assert set(body) == {"headline", "stats", "categories", "pie", "coming_up", "to_review",
                         "due_left", "due_set", "bank_to"}


def test_cycle_named_closed_month(client):
    body = _get(client, "/api/cycle", month="2026-01", currency="UAH")
    assert body["headline"] == {"month": "2026-01", "start": "2026-01-01", "end": "2026-01-31", "open": False,
                                "day": 31, "days_total": 31, "days_left": 0}
    assert body["stats"]["spent"] == "650.50" and body["stats"]["per_day_left"] is None
    assert _ids(body["to_review"]) == ["g1"]


def test_cycle_categories_by_spent_with_subcategories(client):
    cats = _get(client, "/api/cycle", currency="UAH")["categories"]
    assert [(c["category"], c["plan"], c["spent"], c["left"], c["state"], c["count"]) for c in cats] == [
        ("Rent", "800.00", "800.00", "0.00", "near", 1), ("Food", "400.00", "250.25", "149.75", "ok", 2),
        ("Transport", "60.00", "0.00", "60.00", "ok", 0)]
    assert cats[1]["subcategories"] == [
        {"subcategory": "Groceries", "plan": "300.00", "spent": "200.00", "left": "100.00", "state": "ok", "count": 1,
         "closed": False},
        {"subcategory": "Cafe", "plan": "100.00", "spent": "50.25", "left": "49.75", "state": "ok", "count": 1,
         "closed": False}]


def test_cycle_pie_and_coming_up(client, mongo_conn):
    seed_days(mongo_conn)
    body = _get(client, "/api/cycle", currency="UAH")
    assert body["pie"] == [{"label": "Rent", "spent": "800.00", "share_pct": 76, "rest": False},
                           {"label": "Food", "spent": "250.25", "share_pct": 24, "rest": False}]
    assert body["coming_up"] == [
        {"category": "Transport", "subcategory": "Bus", "plan": "60.00", "spent": "0.00", "left": "60.00",
         "due": "2026-02-05", "days": -5},
        {"category": "Food", "subcategory": "Cafe", "plan": "100.00", "spent": "50.25", "left": "49.75",
         "due": "2026-02-10", "days": 0},
        {"category": "Food", "subcategory": "Groceries", "plan": "300.00", "spent": "200.00", "left": "100.00",
         "due": "2026-02-20", "days": 10}]
    assert (body["due_left"], body["due_set"], body["bank_to"]) == ("209.75", True, "2026-02-09")


def test_cycle_shows_a_row_after_its_due_day_is_stored(client, mongo_conn):
    before = _get(client, "/api/cycle", currency="UAH")
    assert (before["coming_up"], before["due_set"]) == ([], False)
    assert store.set_due_day(mongo_conn, "2026-02", "Transport", "Bus", 15, False) == 1
    after = _get(client, "/api/cycle", currency="UAH")
    assert [(r["category"], r["subcategory"], r["due"], r["days"]) for r in after["coming_up"]] == [
        ("Transport", "Bus", "2026-02-15", 5)]
    assert (after["due_left"], after["due_set"]) == ("60.00", True)


def test_cycle_coming_up_of_a_closed_month_is_empty(client, mongo_conn):
    seed_days(mongo_conn)
    assert store.set_due_day(mongo_conn, "2026-01", "Food", "Groceries", 20, False) == 2
    assert len(_get(client, "/api/cycle", currency="UAH")["coming_up"]) == 3
    closed = _get(client, "/api/cycle", month="2026-01", currency="UAH")
    assert (closed["coming_up"], closed["due_left"]) == ([], "0.00")


def test_cycle_to_review_rows(client):
    assert _get(client, "/api/cycle")["to_review"] == [F7, F4]


def test_cycle_usd_view(client):
    body = _get(client, "/api/cycle", currency="USD")
    assert body["stats"] == {"income": "0.00", "income_count": 0, "plan": "10.00", "plan_categories": 1,
                             "spent": "5.00", "spent_pct_of_plan": 50, "left": "5.00", "per_day_left": "0.24"}
    assert _ids(body["to_review"]) == ["f7", "f4"]


def test_cycle_all_view(client):
    stats = _get(client, "/api/cycle", currency="ALL")["stats"]
    assert (stats["spent"], stats["plan"], stats["left"], stats["income"]) == ("1260.25", "1680.00", "419.75", "2000.00")
    assert (stats["spent_pct_of_plan"], stats["per_day_left"]) == (75, "19.99")


# ---------------------------------------------------------------- months


def test_months(client):
    body = _get(client, "/api/months", currency="UAH")
    assert body["averages"] == {"income": "1000.00", "plan": "700.00", "spent": "650.50", "balance": "349.50",
                                "cycles_counted": 1}
    assert body["overview"] == [
        {"month": "2026-02", "open": True, "income": "2000.00", "plan": "1260.00", "spent": "1050.25",
         "balance": "949.75", "days_left": 21},
        {"month": "2026-01", "open": False, "income": "1000.00", "plan": "700.00", "spent": "650.50",
         "balance": "349.50", "days_left": 0}]
    history = body["history"]
    assert history["months"] == ["2026-01", "2026-02"]
    assert [r["category"] for r in history["rows"]] == ["Food", "Rent", "Transport"]
    assert history["rows"][0]["cells"] == [{"month": "2026-01", "spent": "150.50", "plan": "200.00", "count": 2},
                                           {"month": "2026-02", "spent": "250.25", "plan": "400.00", "count": 2}]
    assert history["rows"][2]["cells"][0] == {"month": "2026-01", "spent": "0.00", "plan": "0.00", "count": 0}


def test_months_all_view(client):
    body = _get(client, "/api/months", currency="ALL")
    assert body["averages"]["spent"] == "1070.50" and body["overview"][0]["plan"] == "1680.00"


# ---------------------------------------------------------------- transactions


def test_transactions_default_month_groups(client):
    body = _get(client, "/api/transactions", currency="UAH")
    assert body["month"] == "2026-02"
    assert _groups(body) == [("Food", "Cafe", 1, "50.25", ["f2"]), ("Food", "Groceries", 1, "200.00", ["f1"]),
                             ("Rent", "Housing", 1, "800.00", ["f3"])]
    assert body["groups"][0]["rows"] == [F2]
    assert _ids(body["to_review"]) == ["f7", "f4"]


def test_transactions_named_month(client):
    body = _get(client, "/api/transactions", month="2026-01", currency="UAH")
    assert (body["month"], _ids(body["to_review"])) == ("2026-01", ["g1"])
    assert _groups(body) == [("Food", "Groceries", 2, "150.50", ["j2", "j1"]), ("Rent", "Housing", 1, "500.00", ["j3"])]


def test_transactions_views(client):
    assert _groups(_get(client, "/api/transactions", currency="USD")) == [("Food", "Cafe", 1, "5.00", ["f6"])]
    assert _groups(_get(client, "/api/transactions", currency="ALL"))[0] == ("Food", "Cafe", 2, "260.25", ["f6", "f2"])


@pytest.mark.parametrize("text, ids", [("coffee", ["f1"]), ("LATTE", ["f2"]), ("shop", ["f2"]), ("nothing like it", [])])
def test_transactions_text_filter(client, text, ids):
    body = _get(client, "/api/transactions", text=text)
    assert [r for g in body["groups"] for r in _ids(g["rows"])] == ids


def test_transactions_category_filter(client):
    assert _groups(_get(client, "/api/transactions", category="Rent")) == [("Rent", "Housing", 1, "800.00", ["f3"])]


# ---------------------------------------------------------------- plan and categories


def _plan_cell(month, amount, currency=None, native=None, change=None):
    return {"month": month, "amount": amount, "currency": currency, "native": native, "change": change}


def _sub_cell(month, amount, currency=None, native=None, due_day=None, change=None):
    return {**_plan_cell(month, amount, currency, native, change), "due_day": due_day}


def test_plan_ahead(client):
    body = _get(client, "/api/plan", currency="UAH")
    assert body["months"] == ["2026-02", "2026-03"]
    assert body["open_month"] == "2026-02"
    assert body["rate"] is None
    assert body["total"] == [_plan_cell("2026-02", "1260.00"), _plan_cell("2026-03", "310.00")]
    food = next(c for c in body["categories"] if c["category"] == "Food")
    assert food["cells"] == [_plan_cell("2026-02", "400.00"), _plan_cell("2026-03", "310.00", change="-90.00")]
    groceries = next(s for s in food["subcategories"] if s["subcategory"] == "Groceries")
    # one UAH line in 2026-02; a UAH and a USD line in 2026-03, so that cell is not editable
    assert groceries["cells"] == [_sub_cell("2026-02", "300.00", "UAH", "300.00"), _sub_cell("2026-03", "310.00", change="10.00")]


def test_plan_ahead_cells_carry_the_change_against_the_month_before(client):
    body = _get(client, "/api/plan", currency="UAH")
    assert body["months"] == ["2026-02", "2026-03"]
    food = next(c for c in body["categories"] if c["category"] == "Food")
    assert [c["change"] for c in food["cells"]] == [None, "-90.00"]  # 400 -> 310
    subs = {s["subcategory"]: [c["change"] for c in s["cells"]] for s in food["subcategories"]}
    assert subs == {"Cafe": [None, "-100.00"], "Groceries": [None, "10.00"]}
    assert [c["change"] for c in body["total"]] == [None, None]


def test_plan_ahead_all_view(client):
    body = _get(client, "/api/plan", currency="ALL")
    assert body["total"] == [_plan_cell("2026-02", "1680.00"), _plan_cell("2026-03", "706.00")]
    assert body["rate"] == {"day": "2026-02-02", "rate": "99.00"}


def test_plan_ahead_all_view_without_a_rate_on_the_first_of_the_month_uses_the_latest_official(mongo_db_url, mongo_conn):
    seed(mongo_conn, rates=tuple(r for r in _rates() if r.date != date(2026, 3, 1)))
    body = _get(_client(mongo_db_url), "/api/plan", currency="ALL")
    assert body["total"][1:] == [_plan_cell("2026-03", "706.00")]  # 310 + 4 x 99
    assert body["rate"] == {"day": "2026-02-02", "rate": "99.00"}


@pytest.fixture
def income_client(mongo_db_url, mongo_conn):
    """The seeded plan plus one made-up income source: 2000.00 in February, 100.00 in March."""
    seed(mongo_conn, plan=(*_plan(), _p("i2", "2026-02", "Income", "Main job", "2000.00"),
                           _p("i3", "2026-03", "Income", "Main job", "100.00")))
    return _client(mongo_db_url)


def test_plan_json_lists_income_sources_with_string_amounts(income_client):
    body = _get(income_client, "/api/plan", currency="UAH")
    assert body["income"] == [{"subcategory": "Main job", "cells": [
        {**_sub_cell("2026-02", "2000.00", "UAH", "2000.00"), "due_prev_month": False, "payout_date": None},
        {**_sub_cell("2026-03", "100.00", "UAH", "100.00", change="-1900.00"), "due_prev_month": False, "payout_date": None}]}]


def test_plan_json_carries_the_income_total_per_month(income_client):
    body = _get(income_client, "/api/plan", currency="UAH")
    assert body["income_total"] == [_plan_cell("2026-02", "2000.00"), _plan_cell("2026-03", "100.00")]


def test_plan_json_carries_what_is_left_per_month(income_client):
    body = _get(income_client, "/api/plan", currency="UAH")
    assert body["left"] == [_plan_cell("2026-02", "740.00"), _plan_cell("2026-03", "-210.00")]


def test_plan_json_categories_leave_income_out(income_client):
    body = _get(income_client, "/api/plan", currency="UAH")
    assert [c["category"] for c in body["categories"]] == ["Food", "Rent", "Transport"]


def test_categories_list_every_category_with_its_subcategories_and_nothing_else(client):
    body = _get(client, "/api/categories")
    assert body == {"categories": [
        {"category": "Food", "subcategories": ["Cafe", "Groceries"]}, {"category": "Income", "subcategories": [None]},
        {"category": "Rent", "subcategories": ["Housing"]}, {"category": "Transport", "subcategories": ["Bus"]}]}


# ---------------------------------------------------------------- default currency


@pytest.mark.parametrize("path", ["/api/cycle", "/api/months", "/api/transactions", "/api/plan"])
def test_no_currency_param_behaves_as_all(client, path):
    assert _get(client, path, currency="ALL") != _get(client, path, currency="UAH")  # positive control
    assert _get(client, path) == _get(client, path, currency="ALL")


# ---------------------------------------------------------------- errors


@pytest.mark.parametrize("path", MONTH_ROUTES)
def test_unknown_month_is_404(client, path):
    assert _get(client, "/api/meta")["open_month"] == "2026-02"
    response = client.get(path, params={"month": "2099-01"})
    assert (response.status_code, response.json()) == (404, {"detail": "no such month", "code": "no_such_month"})


def test_no_open_month_on_an_empty_store_is_404(empty_client):
    response = empty_client.get("/api/cycle")
    assert (response.status_code, response.json()) == (404, {"detail": "no such month", "code": "no_such_month"})


def test_build_refused_from_an_all_view_is_409_with_its_message(mongo_db_url, mongo_conn):
    seed(mongo_conn, ledger=_ledger() + (_e("f8", "Food", "Cafe", "-2.00", 9, 2, currency="USD", account_id="acc_usd", uah="-80.00"),))
    unconvert(mongo_conn, "f8|0")
    response = _client(mongo_db_url).get("/api/transactions", params={"currency": "ALL"})
    assert response.status_code == 409
    assert "not converted to UAH" in response.json()["detail"]


def test_missing_official_rate_is_409(mongo_db_url, mongo_conn):
    seed(mongo_conn, rates=(fx_rate(2, "99", month=2),))
    response = _client(mongo_db_url).get("/api/cycle", params={"currency": "ALL"})
    assert response.status_code == 409
    assert "no official rate" in response.json()["detail"]


OLD_RESULTS = "the stored results are from an older version, run: python -m moneyflow rebuild"


def _old_results(mongo_db_url, mongo_conn):
    seed(mongo_conn)
    assert mongo_conn.db.build_state.update_one({"_id": "ledger"}, {"$set": {"shape": 1}}).modified_count == 1
    return _client(mongo_db_url)


# the code of a detail in the checks below; a detail that is not here is a bad shape of a request
CODE_OF = {
    "no open month": "no_open_month",
    "only the open month and later can be changed": "month_closed",
    "only the open month can be changed": "only_open_month",
    "category is not in the category list": "category_not_listed",
    "subcategory is not in the category's list": "subcategory_not_listed",
    "no plan line for this subcategory": "no_plan_line",
    "name must be 1-60 characters, without / or |": "name_rule",
    "already exists": "name_taken",
    "named in code": "name_fixed",
    "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE":
        "name_debt_person",
    "no such category": "no_such_category",
    "no such subcategory": "no_such_subcategory",
    "used by: 2 ledger rows, 2 plan lines": "name_in_use",
    "cash in hand is now 1000.00": "cash_moved",
    "no difference to save": "cash_no_difference",
    "spending needs less cash than the app shows": "cash_spending_needs_less",
    "income needs more cash than the app shows": "cash_income_needs_more",
    "spending needs a category": "cash_needs_category",
    "Debts can't be used for cash spending": "cash_bad_category",
    "unknown category Nope": "cash_unknown_category",
}
PARAMS_OF = {
    "used by: 2 ledger rows, 2 plan lines": {
        "ledger_rows": 2, "plan_lines": 2, "rules": 0, "rulings": 0, "subcategories": 0, "cash_edits": 0},
    "cash in hand is now 1000.00": {"now": "1000.00"},
    "Debts can't be used for cash spending": {"name": "Debts"},
    "unknown category Nope": {"name": "Nope"},
}


def _refusal_body(detail: str) -> dict:
    params = {"params": PARAMS_OF[detail]} if detail in PARAMS_OF else {}
    return {"detail": detail, "code": CODE_OF.get(detail, "bad_request"), **params}


@pytest.mark.parametrize("path", ALL_ROUTES)
def test_results_of_an_older_version_are_409_with_the_command_to_run(mongo_db_url, mongo_conn, path):
    response = _old_results(mongo_db_url, mongo_conn).get(path)
    assert (response.status_code, response.json()) == (409, {"detail": OLD_RESULTS, "code": "old_results"})


def test_a_plan_amount_on_results_of_an_older_version_is_409_and_writes_nothing(mongo_db_url, mongo_conn):
    client = _old_results(mongo_db_url, mongo_conn)
    lines = store.load_plan_lines(mongo_conn)
    response = client.put("/api/plan", json={
        "month": "2026-02", "category": "Food", "subcategory": "Groceries", "currency": "UAH", "amount": "75.00"})
    assert (response.status_code, response.json()) == (409, {"detail": OLD_RESULTS, "code": "old_results"})
    assert store.load_plan_lines(mongo_conn) == lines


def test_an_empty_database_is_not_taken_for_old_results(empty_client):
    for path in ("/api/meta", "/api/months", "/api/plan", "/api/categories"):
        assert empty_client.get(path).status_code == 200, path
    for path in MONTH_ROUTES:  # no cycle, so no month to open
        response = empty_client.get(path)
        assert (response.status_code, response.json()) == (404, {"detail": "no such month", "code": "no_such_month"}), path


def test_a_subcategory_kept_only_outside_every_cycle_can_be_planned(mongo_db_url, mongo_conn):
    stray = dataclasses.replace(_e("g2", "Food", "Stray", "-1.00", 21), budget_month=None)
    seed(mongo_conn, ledger=_ledger() + (stray,))
    assert mongo_conn.db.month_totals.count_documents({"_id": "none"}) == 1
    body = {"month": "2026-02", "category": "Food", "subcategory": "Stray", "currency": "UAH", "amount": "75.00"}
    response = _client(mongo_db_url).put("/api/plan", json=body)
    assert (response.status_code, response.json()) == (200, body)


def test_a_mongo_url_serves_the_seeded_data(mongo_db_url, mongo_conn):
    seed(mongo_conn)
    body = _get(_client(mongo_db_url), "/api/meta")
    assert (body["open_month"], body["to_review_count"], body["months"]) == ("2026-02", 3, ["2026-02", "2026-01"])


def test_an_unreachable_mongo_url_is_503_without_the_url():
    url = "mongodb://nobody:hunter2@127.0.0.1:1/nowhere?serverSelectionTimeoutMS=200"
    response = _client(url).get("/api/meta")
    assert (response.status_code, response.json()) == (503, {"detail": "store unavailable", "code": "store_unavailable"})
    assert "hunter2" not in response.text and "127.0.0.1" not in response.text and "nowhere" not in response.text


@pytest.mark.parametrize("path", CURRENCY_ROUTES)
@pytest.mark.parametrize("currency", ["EUR", "uah", ""])
def test_bad_currency_is_422(client, path, currency):
    assert _get(client, "/api/meta")["open_month"] == "2026-02"
    assert client.get(path, params={"currency": currency}).status_code == 422


@pytest.mark.parametrize("error", [LookupError("boom"), KeyError("boom"), IndexError("boom")])
def test_only_an_unknown_month_is_404_any_other_lookup_error_is_500(mongo_db_url, mongo_conn, monkeypatch, error):
    seed(mongo_conn)
    healthy = _client(mongo_db_url, raise_server_exceptions=False)
    assert healthy.get("/api/meta").status_code == 200

    def broken(*args, **kwargs):
        raise error

    for name in ("meta", "cycle", "months", "transactions", "plan", "categories"):
        monkeypatch.setattr(screens, name, broken)
    for path in ALL_ROUTES:
        response = healthy.get(path)
        assert response.status_code == 500, path
        assert response.json().get("detail") != "no such month", path


def test_unknown_api_path_is_a_json_404(client):
    assert _get(client, "/api/meta")["open_month"] == "2026-02"
    response = client.get("/api/nope")
    assert response.status_code == 404 and response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Not Found", "code": "not_found"}


# ---------------------------------------------------------------- AC7: nothing changes data


def test_the_write_routes_are_the_category_edits(client):
    app = client.app
    api = [r for r in app.routes if getattr(r, "path", "").startswith("/api")]
    gets = [r for r in api if set(r.methods) & {"GET", "HEAD"}]
    assert sorted(r.path for r in gets) == sorted((*ALL_ROUTES, "/api/transactions/{transaction_id}/history", "/api/accounts", "/api/transfers", "/api/cash-edits",
        "/api/bank-load", "/api/salaries/{transaction_id}", "/api/salaries/{transaction_id}/preview", "/api/people"))
    assert all(set(r.methods) <= {"GET", "HEAD"} for r in gets)
    others = [r for r in api if r not in gets]
    assert sorted((r.path, sorted(r.methods)) for r in others) == sorted([
        ("/api/people/{email}", ["PUT"]), ("/api/me/language", ["PUT"]),
        ("/api/categories/{name}/colour", ["PUT"]), ("/api/plan", ["PUT"]), ("/api/plan/due-day", ["PUT"]),
        ("/api/plan/closed", ["PUT"]),
        ("/api/categories", ["POST"]), ("/api/bank-load", ["POST"]),
        ("/api/bank-load/held/{transaction_id}/spending", ["POST"]),
        ("/api/bank-load/held/{transaction_id}/not-counted", ["POST"]),
        ("/api/bank-load/answers-changed/{transaction_id}/seen", ["POST"]),
        ("/api/categories/{name}", ["PATCH"]), ("/api/categories/{name}", ["DELETE"]),
        ("/api/categories/{name}/subcategories", ["POST"]),
        ("/api/categories/{name}/subcategories/{sub}", ["PATCH"]),
        ("/api/categories/{name}/subcategories/{sub}", ["DELETE"]),
        ("/api/transactions/{transaction_id}/category", ["PUT"]),
        ("/api/transactions/{transaction_id}/category", ["DELETE"]),
        ("/api/transactions/{transaction_id}/not-counted", ["PUT"]),
        ("/api/transactions/{transaction_id}/not-counted", ["DELETE"]),
        ("/api/transfers", ["POST"]), ("/api/transfers/{transfer_id}", ["DELETE"]),
        ("/api/cash-edits", ["POST"]), ("/api/cash-edits/{edit_id}", ["DELETE"]),
        ("/api/salaries/{transaction_id}/month", ["PUT"]), ("/api/salaries/{transaction_id}/month", ["DELETE"])])


@pytest.mark.parametrize("path", [r for r in ALL_ROUTES if r != "/api/categories"])
def test_post_to_an_api_route_is_405(client, path):
    assert _get(client, path)
    assert client.post(path).status_code == 405


# ---------------------------------------------------------------- static UI


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('mock')")
    (tmp_path / "index.html").write_text("<html>mock shell</html>")
    monkeypatch.setenv("MONEYFLOW_WEB_DIST", str(tmp_path))
    return Path(tmp_path)


def test_static_assets_and_index_fallback(mongo_db_url, mongo_conn, dist):
    seed(mongo_conn)
    client = _client(mongo_db_url)
    assert client.get("/assets/app.js").text == "console.log('mock')"
    for path in ("/", "/months", "/transactions/2026-01"):
        response = client.get(path)
        assert (response.status_code, response.text) == (200, "<html>mock shell</html>"), path


def test_unknown_api_path_stays_a_json_404_with_the_ui_mounted(mongo_db_url, mongo_conn, dist):
    seed(mongo_conn)
    client = _client(mongo_db_url)
    assert _get(client, "/api/meta")["open_month"] == "2026-02"
    response = client.get("/api/nope")
    assert response.status_code == 404 and response.headers["content-type"].startswith("application/json")


def test_categories_omit_a_subcategory_last_used_65_days_before_today_and_list_one_used_64_days_before(mongo_db_url, mongo_conn):
    old, fresh = date(2025, 12, 7), date(2025, 12, 8)  # 65 and 64 days before TODAY
    moved = {"j3": dataclasses.replace(_e("j3", "Rent", "Old", "-500.00", 2), date=old),
             "j2": dataclasses.replace(_e("j2", "Rent", "Fresh", "-30.00", 6), date=fresh)}
    seed(mongo_conn, ledger=tuple(moved.get(e.transaction_id, e) for e in _ledger()))
    rent = next(c for c in _get(_client(mongo_db_url), "/api/categories")["categories"] if c["category"] == "Rent")
    assert rent["subcategories"] == ["Fresh", "Housing"]



# ---------------------------------------------------------------- the colour write (MF-17/T1, spec 6.3)

COLOURS = {"Food": "#e8a87c", "Rent": "#8fb8de"}
PUT_FOOD = "/api/categories/Food/colour"


@pytest.fixture
def writer(mongo_db_url, mongo_conn):
    seed(mongo_conn, colours=COLOURS)
    return _client(mongo_db_url)


def _meta_colours(client):
    return _get(client, "/api/meta")["category_colours"]


def _put(client, path=PUT_FOOD, body=None):
    return client.put(path, json={"colour": "#112233"} if body is None else body)


@pytest.mark.parametrize("body", [{"colour": "#GGGGGG"}, {"colour": "red"}, {"colour": "#ABCDEF"}, {"colour": "#abc"},
                                  {"colour": "#abcdef0"}, {"colour": "abcdef"}, {"colour": ""}, {}, {"colour": 1},
                                  {"colour": None}, {"other": "#112233"}, ["#112233"], "#112233", 5])
def test_put_is_400_for_a_bad_colour_or_body(writer, body):
    response = _put(writer, body=body)
    assert (response.status_code, response.json()) == (400, {"detail": "colour must be #rrggbb, lower-case hex", "code": "bad_request"})
    assert _meta_colours(writer) == COLOURS


def test_put_is_400_for_a_body_that_is_not_json(writer):
    response = writer.put(PUT_FOOD, content=b"not json", headers={"content-type": "application/json"})
    assert (response.status_code, response.json()) == (400, {"detail": "colour must be #rrggbb, lower-case hex", "code": "bad_request"})
    empty = writer.put(PUT_FOOD)
    assert (empty.status_code, empty.json()) == (400, {"detail": "colour must be #rrggbb, lower-case hex", "code": "bad_request"})
    assert _meta_colours(writer) == COLOURS


def test_put_is_404_for_an_unknown_category(writer):
    response = _put(writer, path="/api/categories/Ghost/colour")
    assert (response.status_code, response.json()) == (404, {"detail": "no such category", "code": "no_such_category"})
    assert _meta_colours(writer) == COLOURS


def test_put_writes_the_colour_and_meta_carries_it(writer):
    response = _put(writer)
    assert (response.status_code, response.json()) == (200, {"category": "Food", "colour": "#112233"})
    assert _meta_colours(writer) == {"Food": "#112233", "Rent": "#8fb8de"}


def test_put_sets_a_colour_on_a_category_that_had_none(writer):
    response = _put(writer, path="/api/categories/Transport/colour", body={"colour": "#0a0b0c"})
    assert (response.status_code, response.json()) == (200, {"category": "Transport", "colour": "#0a0b0c"})
    assert _meta_colours(writer)["Transport"] == "#0a0b0c"


def test_the_checks_run_in_order_400_then_404(mongo_db_url, mongo_conn):
    seed(mongo_conn, colours=COLOURS)
    client = _client(mongo_db_url)
    assert _put(client, path="/api/categories/Ghost/colour", body={"colour": "red"}).status_code == 400
    assert _put(client, path="/api/categories/Ghost/colour").status_code == 404


# ---------------------------------------------------------------- the plan write (MF-19/T1, spec 6)

PUT_PLAN = "/api/plan"
GOOD_PLAN = {"month": "2026-02", "category": "Food", "subcategory": "Groceries", "currency": "UAH", "amount": "350.50"}
BAD_SHAPE = "body must have month, category, subcategory, currency and amount as strings"
BAD_MONTH = "month must be YYYY-MM"
BAD_CATEGORY = "category must not be empty"
BAD_CURRENCY = "currency must be UAH or USD"
BAD_AMOUNT = "amount must be a number of 0 or more with at most 2 decimals"
TOO_EARLY = "only the open month and later can be changed"
NOT_LISTED = "category is not in the category list"
NOT_KNOWN = "subcategory is not in the category's list"


@pytest.fixture
def plan_writer(mongo_db_url, mongo_conn):
    seed(mongo_conn)
    return _client(mongo_db_url)


_GOOD = object()  # the default body; None means a literal JSON null


def _plan_put(client, body=_GOOD):
    if body is None:
        return client.put(PUT_PLAN, content=b"null", headers={"content-type": "application/json"})
    return client.put(PUT_PLAN, json=GOOD_PLAN if body is _GOOD else body)


def _with(**changes):
    return {**GOOD_PLAN, **changes}


def _screens(client):
    return {path: _get(client, path, currency="UAH") for path in ("/api/plan", "/api/cycle", "/api/months")}


def _groceries_cells(client, currency="UAH"):
    plan = _get(client, "/api/plan", currency=currency)
    food = next(c for c in plan["categories"] if c["category"] == "Food")
    return plan["months"], {s["subcategory"]: s["cells"] for s in food["subcategories"]}


def test_plan_put_writes_the_amount_and_plan_cycle_and_months_carry_it(plan_writer):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer)
    assert (response.status_code, response.json()) == (200, GOOD_PLAN)
    after = _screens(plan_writer)
    months, subs = _groceries_cells(plan_writer)
    assert months[0] == "2026-02"
    assert subs["Groceries"][0] == {
        "month": "2026-02", "amount": "350.50", "currency": "UAH", "native": "350.50", "due_day": None, "change": None}
    assert after["/api/cycle"]["stats"]["plan"] == "1310.50" != before["/api/cycle"]["stats"]["plan"]
    assert after["/api/months"]["overview"][0]["plan"] == "1310.50"


def test_plan_put_creates_a_line_for_a_month_ahead_and_a_new_currency(plan_writer):
    body = _with(month="2026-04", category="Transport", subcategory="Bus", currency="USD", amount="7.5")
    response = _plan_put(plan_writer, body)
    assert (response.status_code, response.json()) == (200, {**body, "amount": "7.50"})
    plan = _get(plan_writer, "/api/plan", currency="USD")
    transport = next(c for c in plan["categories"] if c["category"] == "Transport")
    assert [(s["subcategory"], s["cells"][-1]) for s in transport["subcategories"]] == [
        ("Bus", {"month": "2026-04", "amount": "7.50", "currency": "USD", "native": "7.50", "due_day": None, "change": "7.50"})]


def test_plan_put_accepts_an_empty_subcategory_and_zero(plan_writer):
    body = _with(category="Rent", subcategory="", amount="0")
    response = _plan_put(plan_writer, body)
    assert (response.status_code, response.json()) == (200, {**body, "amount": "0.00"})


@pytest.mark.parametrize("amount", ["0", "0.5", "12", "12.34", "999999999999.99"])
def test_plan_put_accepts_the_edges_of_the_amount_pattern(plan_writer, amount):
    response = _plan_put(plan_writer, _with(amount=amount))
    assert (response.status_code, response.json().get("amount")) == (200, str(Decimal(amount).quantize(Decimal("0.01"))))


def test_plan_put_twice_keeps_one_line_for_the_key(plan_writer):
    _plan_put(plan_writer, _with(amount="1.00"))
    _plan_put(plan_writer, _with(amount="2.00"))
    _, subs = _groceries_cells(plan_writer)
    assert subs["Groceries"][0]["native"] == "2.00"


REFUSALS = [
    ({}, BAD_SHAPE), ([GOOD_PLAN], BAD_SHAPE), ("x", BAD_SHAPE), (5, BAD_SHAPE), (None, BAD_SHAPE),
    (_with(amount=5), BAD_SHAPE), (_with(month=202602), BAD_SHAPE), (_with(category=None), BAD_SHAPE),
    (_with(subcategory=None), BAD_SHAPE), (_with(currency=1), BAD_SHAPE),
    ({k: v for k, v in GOOD_PLAN.items() if k != "subcategory"}, BAD_SHAPE),
    ({k: v for k, v in GOOD_PLAN.items() if k != "amount"}, BAD_SHAPE),
    (_with(month="2026-13"), BAD_MONTH), (_with(month="2026-00"), BAD_MONTH), (_with(month="2026-2"), BAD_MONTH),
    (_with(month="26-02"), BAD_MONTH), (_with(month=" 2026-02"), BAD_MONTH), (_with(month="2026-02-01"), BAD_MONTH),
    (_with(month=""), BAD_MONTH),
    (_with(category=""), BAD_CATEGORY), (_with(category="   "), BAD_CATEGORY),
    (_with(currency="EUR"), BAD_CURRENCY), (_with(currency="uah"), BAD_CURRENCY), (_with(currency=""), BAD_CURRENCY),
    (_with(amount="-1"), BAD_AMOUNT), (_with(amount="abc"), BAD_AMOUNT), (_with(amount="1.234"), BAD_AMOUNT),
    (_with(amount=""), BAD_AMOUNT), (_with(amount="1e3"), BAD_AMOUNT), (_with(amount="1,5"), BAD_AMOUNT),
    (_with(amount="1234567890123"), BAD_AMOUNT), (_with(amount=" 5"), BAD_AMOUNT), (_with(amount="+5"), BAD_AMOUNT),
    (_with(amount=".5"), BAD_AMOUNT), (_with(amount="5."), BAD_AMOUNT), (_with(amount="NaN"), BAD_AMOUNT),
    (_with(month="2026-01"), TOO_EARLY), (_with(month="2025-12"), TOO_EARLY),
    # the order of the checks: the first failing one is the one reported
    (_with(amount=5, month="bad"), BAD_SHAPE), (_with(month="bad", category=""), BAD_MONTH),
    (_with(category="", currency="EUR"), BAD_CATEGORY), (_with(currency="EUR", amount="x"), BAD_CURRENCY),
    (_with(amount="x", month="2026-01"), BAD_AMOUNT),
    (_with(category="NoSuchCat"), NOT_LISTED),
    (_with(category="NoSuchCat", month="2026-01"), TOO_EARLY),  # refusal 6 wins over refusal 7
]


@pytest.mark.parametrize(("body", "detail"), REFUSALS)
def test_plan_put_refuses_with_400_and_writes_nothing(plan_writer, body, detail):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer, body)
    assert (response.status_code, response.json()) == (400, _refusal_body(detail))
    assert _screens(plan_writer) == before


def test_plan_put_with_an_unknown_category_is_400_on_an_open_month_and_writes_nothing(plan_writer):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer, _with(category="NoSuchCat"))
    assert (response.status_code, response.json()) == (400, {"detail": NOT_LISTED, "code": "category_not_listed"})
    assert _screens(plan_writer) == before


def test_plan_put_for_a_known_category_with_a_new_subcategory_is_400(plan_writer):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer, _with(subcategory="BrandNewSub"))
    assert (response.status_code, response.json()) == (400, {"detail": NOT_KNOWN, "code": "subcategory_not_listed"})
    assert _screens(plan_writer) == before


def _writer(mongo_db_url, mongo_conn, **seed_kw):
    seed(mongo_conn, **seed_kw)
    return _client(mongo_db_url)


def _known(mongo_conn, category):
    return screens.known_subcategories(mongo_conn).get(category, set())


def test_plan_put_of_a_known_subcategory_with_no_line_is_readable_on_plan_cycle_and_months(
        mongo_db_url, mongo_conn):
    # Food/Cafe is known from the ledger; the seeded plan lines for it (p4, p7) are dropped
    plan = tuple(p for p in _seeds._plan() if p.subcategory != "Cafe")
    writer = _writer(mongo_db_url, mongo_conn, plan=plan)
    before = _screens(writer)
    body = _with(category="Food", subcategory="Cafe", amount="75.00")
    response = _plan_put(writer, body)
    assert (response.status_code, response.json()) == (200, body)
    assert "Cafe" in _known(mongo_conn, "Food")
    after = _screens(writer)
    food = next(c for c in after["/api/plan"]["categories"] if c["category"] == "Food")
    cafe = next(s for s in food["subcategories"] if s["subcategory"] == "Cafe")
    assert cafe["cells"][0]["native"] == "75.00"
    moved = Decimal(before["/api/cycle"]["stats"]["plan"]) + Decimal("75.00")
    assert Decimal(after["/api/cycle"]["stats"]["plan"]) == moved
    assert Decimal(after["/api/months"]["overview"][0]["plan"]) == Decimal(before["/api/months"]["overview"][0]["plan"]) + Decimal("75.00")


def test_plan_put_with_an_unknown_subcategory_is_400_and_writes_nothing(plan_writer):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer, _with(subcategory="NoSuchSub"))
    assert (response.status_code, response.json()) == (400, {"detail": NOT_KNOWN, "code": "subcategory_not_listed"})
    assert _screens(plan_writer) == before


def test_plan_put_subcategory_match_is_exact(plan_writer):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer, _with(subcategory="groceries"))
    assert (response.status_code, response.json()) == (400, {"detail": NOT_KNOWN, "code": "subcategory_not_listed"})
    assert _screens(plan_writer) == before


def test_plan_put_subcategory_known_only_for_another_category_is_400(plan_writer):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer, _with(category="Rent", subcategory="Groceries"))
    assert (response.status_code, response.json()) == (400, {"detail": NOT_KNOWN, "code": "subcategory_not_listed"})
    assert _screens(plan_writer) == before


def test_plan_put_past_month_is_refused_before_the_subcategory_check(plan_writer):
    response = _plan_put(plan_writer, _with(month="2026-01", subcategory="NoSuchSub"))
    assert (response.status_code, response.json()) == (400, {"detail": TOO_EARLY, "code": "month_closed"})


def test_plan_put_accepts_a_subcategory_known_only_from_the_ledger(mongo_db_url, mongo_conn):
    writer = _writer(mongo_db_url, mongo_conn, plan=())
    response = _plan_put(writer, _with(subcategory="Cafe"))
    assert (response.status_code, response.json()) == (200, _with(subcategory="Cafe"))
    assert "Cafe" in _known(mongo_conn, "Food")


def test_plan_put_accepts_a_subcategory_only_declared_on_categories(mongo_db_url, mongo_conn):
    ledger = tuple(e for e in _seeds._ledger() if e.subcategory != "Cafe")
    writer = _writer(mongo_db_url, mongo_conn, plan=(), ledger=ledger)
    _declare(mongo_conn, "Food", "Pool")
    response = _plan_put(writer, _with(subcategory="Pool"))
    assert (response.status_code, response.json()) == (200, _with(subcategory="Pool"))
    assert "Pool" in _known(mongo_conn, "Food")


def test_plan_put_accepts_a_subcategory_known_only_from_plan_lines(mongo_db_url, mongo_conn):
    writer = _writer(mongo_db_url, mongo_conn)  # Transport/Bus is in a seeded plan line only
    response = _plan_put(writer, _with(category="Transport", subcategory="Bus"))
    assert (response.status_code, response.json()) == (200, _with(category="Transport", subcategory="Bus"))
    assert "Bus" in _known(mongo_conn, "Transport")


def test_plan_put_unknown_category_and_subcategory_answers_the_category_detail(plan_writer):
    before = _screens(plan_writer)
    response = _plan_put(plan_writer, _with(category="NoSuchCat", subcategory="NoSuchSub"))
    assert (response.status_code, response.json()) == (400, {"detail": NOT_LISTED, "code": "category_not_listed"})
    assert _screens(plan_writer) == before


def test_plan_put_with_an_unknown_category_is_400_on_both_backends(store_conn, store_url):
    seed(store_conn)
    client = _client(store_url)
    before = _screens(client)
    response = _plan_put(client, _with(category="NoSuchCat"))
    assert (response.status_code, response.json()) == (400, {"detail": NOT_LISTED, "code": "category_not_listed"})
    assert _screens(client) == before


def test_plan_put_is_409_with_no_open_month_and_writes_nothing(mongo_db_url, mongo_conn):
    client = _client(mongo_db_url)
    response = _plan_put(client)
    assert (response.status_code, response.json()) == (409, {"detail": "no open month", "code": "no_open_month"})
    assert store.load_plan_lines(mongo_conn) == ()


@pytest.mark.parametrize(("body", "detail"), [
    (_with(amount="abc"), BAD_AMOUNT), (_with(amount="-1", month="2026-01"), BAD_AMOUNT),
    (_with(month="bad"), BAD_MONTH), (_with(currency="EUR"), BAD_CURRENCY), (_with(category=""), BAD_CATEGORY),
    ({}, BAD_SHAPE)])
def test_plan_put_with_no_open_month_still_answers_400_for_a_body_that_fails_before_the_open_month_check(
        mongo_db_url, mongo_conn, body, detail):
    response = _plan_put(_client(mongo_db_url), body)
    assert (response.status_code, response.json()) == (400, _refusal_body(detail))
    assert store.load_plan_lines(mongo_conn) == ()


# ---------------------------------------------------------------- category edits (MF-18/T2, spec 7.2)

import tests.services.test_screens as _seeds  # noqa: E402
from datetime import UTC, datetime  # noqa: E402

BAD_NAME = {"detail": "name must be 1-60 characters, without / or |"}
CAT = "/api/categories"
SUB = "/api/categories/Food/subcategories"


@pytest.fixture
def editor(mongo_db_url, mongo_conn, monkeypatch):
    """Seeded Mongo store plus an unused category (Spare) and the two named in code, for the category edits."""
    monkeypatch.setattr(_seeds, "CATEGORIES", CATEGORIES + ("Credit", "Debts", "Income", "Spare"))
    seed(mongo_conn)
    _declare(mongo_conn, "Food", "Pool")
    _declare(mongo_conn, "Debts", "Ann")
    return _client(mongo_db_url)


def _declare(mongo_conn, category, name):
    mongo_conn.db["subcategories"].insert_one(
        {"_id": f"{category}|{name}", "category": category, "name": name,
         "created_at": datetime.now(UTC).replace(tzinfo=None)})


def _state(client):
    return _get(client, CAT), _get(client, "/api/meta")


def _subs_of(client, category):
    return next(c["subcategories"] for c in _get(client, CAT)["categories"] if c["category"] == category)


def _post(client, path, body):
    return client.post(path, json=body)


def _patch(client, path, body):
    return client.patch(path, json=body)


def _delete(client, path):
    return client.delete(path)


def _refused(client, response, status, detail):
    before = _state(client)
    assert (response.status_code, response.json()) == (status, _refusal_body(detail))
    assert _state(client) == before


# --- POST /api/categories


def test_post_category_is_201_and_categories_and_meta_show_it(editor):
    response = _post(editor, CAT, {"name": "  Garden "})
    assert (response.status_code, response.json()) == (201, {"category": "Garden"})
    assert "Garden" in [c["category"] for c in _get(editor, CAT)["categories"]]
    assert "Garden" in _get(editor, "/api/meta")["categories"]


@pytest.mark.parametrize("body", [{"name": ""}, {"name": "   "}, {"name": "a/b"}, {"name": "a|b"}, {"name": "x" * 61},
                                  {"name": "a\nb"}, {}, {"name": 5}, {"name": None}, ["Garden"]])
def test_post_category_is_400_for_a_bad_name_and_changes_nothing(editor, body):
    _refused(editor, _post(editor, CAT, body), 400, BAD_NAME["detail"])


def test_post_category_accepts_60_characters(editor):
    assert _post(editor, CAT, {"name": "x" * 60}).status_code == 201


def test_post_category_is_409_for_an_existing_name_and_changes_nothing(editor):
    _refused(editor, _post(editor, CAT, {"name": "Food"}), 409, "already exists")


# --- PATCH /api/categories/{name}


def test_patch_category_is_200_and_categories_and_meta_show_the_new_name(editor):
    response = _patch(editor, CAT + "/Rent", {"name": "Housing costs"})
    assert (response.status_code, response.json()) == (200, {"category": "Housing costs"})
    names = [c["category"] for c in _get(editor, CAT)["categories"]]
    assert "Housing costs" in names and "Rent" not in names
    meta = _get(editor, "/api/meta")["categories"]
    assert "Housing costs" in meta and "Rent" not in meta


@pytest.mark.parametrize("body", [{"name": ""}, {"name": "a/b"}, {"name": "a|b"}, {}, {"name": 5}])
def test_patch_category_is_400_for_a_bad_name_and_changes_nothing(editor, body):
    _refused(editor, _patch(editor, CAT + "/Rent", body), 400, BAD_NAME["detail"])


def test_patch_category_is_404_for_an_unknown_category(editor):
    _refused(editor, _patch(editor, CAT + "/Ghost", {"name": "Other"}), 404, "no such category")


@pytest.mark.parametrize("new", ["Food", "Rent"])
def test_patch_category_is_409_for_an_existing_name_the_same_one_included(editor, new):
    _refused(editor, _patch(editor, CAT + "/Rent", {"name": new}), 409, "already exists")


@pytest.mark.parametrize("fixed", ["Credit", "Debts", "Income"])
def test_patch_category_is_409_for_a_category_named_in_code(editor, fixed):
    _refused(editor, _patch(editor, f"{CAT}/{fixed}", {"name": "Other"}), 409, "named in code")


# --- DELETE /api/categories/{name}


def test_delete_category_is_200_and_categories_and_meta_drop_it(editor):
    response = _delete(editor, CAT + "/Spare")
    assert (response.status_code, response.json()) == (200, {"removed": "Spare"})
    assert "Spare" not in [c["category"] for c in _get(editor, CAT)["categories"]]
    assert "Spare" not in _get(editor, "/api/meta")["categories"]


def test_delete_category_is_404_for_an_unknown_category(editor):
    _refused(editor, _delete(editor, CAT + "/Ghost"), 404, "no such category")


@pytest.mark.parametrize("fixed", ["Credit", "Debts", "Income"])
def test_delete_category_is_409_for_a_category_named_in_code(editor, fixed):
    _refused(editor, _delete(editor, f"{CAT}/{fixed}"), 409, "named in code")


def test_delete_category_is_409_naming_what_still_uses_it(editor):
    _refused(editor, _delete(editor, CAT + "/Rent"), 409, "used by: 2 ledger rows, 2 plan lines")


# --- POST /api/categories/{name}/subcategories


def test_post_subcategory_is_201_and_the_categories_screen_shows_it_at_once(editor):
    response = _post(editor, SUB, {"name": "Bakery"})
    assert (response.status_code, response.json()) == (201, {"category": "Food", "subcategory": "Bakery"})
    assert "Bakery" in _subs_of(editor, "Food")


@pytest.mark.parametrize("body", [{"name": ""}, {"name": "a/b"}, {"name": "a|b"}, {"name": "x" * 61}, {}, {"name": 5}])
def test_post_subcategory_is_400_for_a_bad_name_and_changes_nothing(editor, body):
    _refused(editor, _post(editor, SUB, body), 400, BAD_NAME["detail"])


def test_post_subcategory_is_404_for_an_unknown_category(editor):
    _refused(editor, _post(editor, CAT + "/Ghost/subcategories", {"name": "Bakery"}), 404, "no such category")


@pytest.mark.parametrize("existing", ["Cafe", "Pool"])
def test_post_subcategory_is_409_for_a_used_or_declared_name(editor, existing):
    _refused(editor, _post(editor, SUB, {"name": existing}), 409, "already exists")


def test_post_subcategory_is_409_under_debts_because_a_subcategory_there_is_a_person(editor):
    _refused(editor, _post(editor, CAT + "/Debts/subcategories", {"name": "Bob"}), 409,
             "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE")


# --- PATCH /api/categories/{name}/subcategories/{sub}


def test_patch_a_source_under_income_is_still_200(editor, mongo_conn):
    _declare(mongo_conn, "Income", "Side job")
    response = _patch(editor, CAT + "/Income/subcategories/Side job", {"name": "Second job"})
    assert response.status_code == 200, response.text
    assert "Second job" in _subs_of(editor, "Income")


def test_patch_subcategory_is_200_and_the_categories_screen_shows_the_new_name(editor):
    response = _patch(editor, SUB + "/Cafe", {"name": "Coffee"})
    assert (response.status_code, response.json()) == (200, {"category": "Food", "subcategory": "Coffee"})
    subs = _subs_of(editor, "Food")
    assert "Coffee" in subs and "Cafe" not in subs


@pytest.mark.parametrize("body", [{"name": ""}, {"name": "a/b"}, {"name": "a|b"}, {}, {"name": 5}])
def test_patch_subcategory_is_400_for_a_bad_name_and_changes_nothing(editor, body):
    _refused(editor, _patch(editor, SUB + "/Cafe", body), 400, BAD_NAME["detail"])


def test_patch_subcategory_is_404_for_an_unknown_subcategory(editor):
    _refused(editor, _patch(editor, SUB + "/Ghost", {"name": "Other"}), 404, "no such subcategory")


@pytest.mark.parametrize("new", ["Groceries", "Cafe", "Pool"])
def test_patch_subcategory_is_409_for_an_existing_name_the_same_one_included(editor, new):
    _refused(editor, _patch(editor, SUB + "/Cafe", {"name": new}), 409, "already exists")


def test_patch_subcategory_is_409_under_debts_because_a_subcategory_there_is_a_person(editor):
    _refused(editor, _patch(editor, CAT + "/Debts/subcategories/Ann", {"name": "Bob"}), 409,
             "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE")


# --- DELETE /api/categories/{name}/subcategories/{sub}


def test_delete_subcategory_is_200_and_the_categories_screen_drops_it(editor):
    assert "Pool" in _subs_of(editor, "Food")
    response = _delete(editor, SUB + "/Pool")
    assert (response.status_code, response.json()) == (200, {"removed": "Pool"})
    assert "Pool" not in _subs_of(editor, "Food")


def test_delete_subcategory_is_404_for_an_unknown_subcategory(editor):
    _refused(editor, _delete(editor, SUB + "/Ghost"), 404, "no such subcategory")


def test_delete_subcategory_is_409_under_debts_because_a_subcategory_there_is_a_person(editor):
    _refused(editor, _delete(editor, CAT + "/Debts/subcategories/Ann"), 409,
             "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE")


def test_delete_subcategory_is_409_naming_what_still_uses_it(editor):
    response = _delete(editor, SUB + "/Groceries")
    before = _state(editor)
    assert response.status_code == 409
    assert response.json()["detail"].startswith("used by: ") and "ledger rows" in response.json()["detail"]
    assert _state(editor) == before



# ---------------------------------------------------------------- transaction category edits (MF-31/T1)

PUT_T2 = "/api/transactions/t2/category"
HISTORY_T2 = "/api/transactions/t2/history"
CHANGE_KEYS = {"seq", "transaction_id", "old", "new", "source", "created_at", "who"}


@pytest.fixture
def tx_editor(mongo_db_url, mongo_conn):
    seed_rebuildable(mongo_conn)
    return _build_client(mongo_db_url)


def _tx_state(conn):
    return (store.load_ledger(conn), sorted((r["id"], r["created_by"], str(r["payload"])) for r in conn.db.rulings.find()),
            list(conn.db.ruling_changes.find()))


def test_put_category_200_returns_the_change(tx_editor, mongo_conn):
    response = tx_editor.put(PUT_T2, json={"category": "misc", "subcategory": None})
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == CHANGE_KEYS and isinstance(body["created_at"], str)
    assert {k: v for k, v in body.items() if k != "created_at"} == {
        "seq": 1, "transaction_id": "t2", "source": "app", "who": "local",
        "old": {"category": "food", "subcategory": "cafe", "decided_by": "rule:r1"},
        "new": {"category": "misc", "subcategory": None}}
    [e] = [e for e in store.load_ledger(mongo_conn) if e.transaction_id == "t2"]
    assert (e.category, e.decided_by) == ("misc", "ruling:category:t2")


@pytest.mark.parametrize("tx, body, status", [
    ("nope", "bad", 400),
    ("nope", {"category": "nope", "subcategory": None}, 404),
    ("t4", {"category": "nope", "subcategory": None}, 409),
    ("t1", {"category": "nope", "subcategory": None}, 400),
    ("t1", {"category": "misc", "subcategory": "cafe"}, 400),
    ("t3", {"category": "nope", "subcategory": None}, 409),
    ("t1", {"category": "food", "subcategory": None}, 409),
], ids=["bad-body-400", "unknown-tx-404", "imported-before-name-409",
        "unknown-category-400", "foreign-subcategory-400", "not-categorizable-before-name-409", "build-refused-409"])
def test_put_refusal_order(mongo_db_url, mongo_conn, monkeypatch, request, tx, body, status):
    seed_rebuildable(mongo_conn)
    if request.node.callspec.id == "build-refused-409":
        def refuse(inputs):
            raise BuildRefused("mock refusal", None)

        monkeypatch.setattr("moneyflow.core.build.build", refuse)
    client = _build_client(mongo_db_url)
    before = _tx_state(mongo_conn)
    if body == "bad":
        response = client.put(f"/api/transactions/{tx}/category", json={"category": 5})
    else:
        response = client.put(f"/api/transactions/{tx}/category", json=body)
    assert response.status_code == status, response.text
    assert _tx_state(mongo_conn) == before


@pytest.mark.parametrize("tx, status", [
    ("nope", 404),
    ("t3", 409),
    ("t5", 409),
], ids=["unknown-tx-404", "not-categorizable-409", "build-refused-409"])
def test_delete_refusal_order(mongo_db_url, mongo_conn, monkeypatch, request, tx, status):
    seed_rebuildable(mongo_conn)
    if request.node.callspec.id == "build-refused-409":
        def refuse(inputs):
            raise BuildRefused("mock refusal", None)

        monkeypatch.setattr("moneyflow.core.build.build", refuse)
    client = _build_client(mongo_db_url)
    before = _tx_state(mongo_conn)
    response = client.delete(f"/api/transactions/{tx}/category")
    assert response.status_code == status, response.text
    assert _tx_state(mongo_conn) == before


def test_put_refuses_an_imported_ruling(tx_editor, mongo_conn):
    before = _tx_state(mongo_conn)
    response = tx_editor.put("/api/transactions/t4/category", json={"category": "misc", "subcategory": None})
    assert response.status_code == 409
    assert _tx_state(mongo_conn) == before


def test_delete_refuses_an_imported_ruling(tx_editor, mongo_conn):
    before = _tx_state(mongo_conn)
    assert tx_editor.delete("/api/transactions/t4/category").status_code == 409
    assert _tx_state(mongo_conn) == before


def test_delete_without_ruling_is_404_and_logs_nothing(tx_editor, mongo_conn):
    before = _tx_state(mongo_conn)
    assert tx_editor.delete("/api/transactions/t1/category").status_code == 404
    assert _tx_state(mongo_conn) == before


def test_delete_returns_the_change_and_rebuilds(tx_editor, mongo_conn):
    response = tx_editor.delete("/api/transactions/t5/category")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == CHANGE_KEYS and body["new"] is None and body["seq"] == 1
    assert body["old"] == {"category": "misc", "subcategory": None, "decided_by": "ruling:category:t5"}
    [e] = [e for e in store.load_ledger(mongo_conn) if e.transaction_id == "t5"]
    assert e.status == "unresolved"


def test_history_is_empty_list_then_oldest_first(tx_editor):
    assert _get(tx_editor, "/api/transactions/t2/history") == []
    tx_editor.put(PUT_T2, json={"category": "misc", "subcategory": None})
    tx_editor.put(PUT_T2, json={"category": "food", "subcategory": "cafe"})
    items = _get(tx_editor, "/api/transactions/t2/history")
    assert [i["seq"] for i in items] == [1, 2]
    assert all(set(i) == CHANGE_KEYS for i in items)
    assert items[1]["old"] == {"category": "misc", "subcategory": None, "decided_by": "ruling:category:t2"}
    assert tx_editor.get("/api/transactions/nope/history").status_code == 404


# ---------------------------------------------------------------- transfers (MF-36/T2, spec section 5, Routes)

from tests.services.test_transfers import seed as _seed_transfers  # noqa: E402

TRANSFERS = "/api/transfers"
T_BODY = {"date": "2026-01-20", "from_account": "alice", "to_account": "cash", "amount": "200.00", "note": "back"}


@pytest.fixture
def tclient(mongo_db_url, mongo_conn):
    """Cash 1000.00 from 2026-01-01, Alice owes 500.00, Bob 0.00; the app's today is 2026-02-10."""
    _seed_transfers(mongo_conn)
    return _client(mongo_db_url)


def _accounts(client):
    return _get(client, "/api/accounts")


def _tpost(client, body=None):
    return client.post(TRANSFERS, json=T_BODY if body is None else body)


def _of_kind(body, kind):
    return [{k: r[k] for k in ("id", "name", "currency", "balance")} for r in body["accounts"] if r["kind"] == kind]


def test_accounts_lists_cash_and_the_debt_accounts_by_name(tclient):
    body = _accounts(tclient)
    assert _of_kind(body, "cash") == [{"id": "cash", "name": "cash", "currency": "UAH", "balance": "1000.00"}]
    assert _of_kind(body, "debt") == [
        {"id": "alice", "name": "Alice", "currency": "UAH", "balance": "500.00"},
        {"id": "bob", "name": "Bob", "currency": "UAH", "balance": "0.00"}]


def test_accounts_has_no_rows_on_an_empty_store(empty_client):
    assert _accounts(empty_client) == {
        "accounts": [],
        "total": {"amount": "0.00", "currency": "UAH", "rates": [], "by_kind": [], "left_out": []}}


def test_transfers_is_empty_before_any_is_recorded(tclient):
    assert _get(tclient, TRANSFERS) == []


def test_post_is_201_with_the_transfer_and_the_three_numbers_move(tclient):
    response = _tpost(tclient)
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["date"], body["from_account"], body["to_account"], body["amount"], body["currency"], body["note"]) == (
        "2026-01-20", "alice", "cash", "200.00", "UAH", "back")
    assert len(body["id"]) == 32
    accounts = _accounts(tclient)
    assert [r["balance"] for r in _of_kind(accounts, "cash")] == ["1200.00"]
    assert [r["balance"] for r in _of_kind(accounts, "debt")] == ["300.00", "0.00"]


def test_get_transfers_is_newest_first_with_names(tclient):
    first = _tpost(tclient, {**T_BODY, "date": "2026-01-10", "amount": "10.00", "note": None}).json()
    second = _tpost(tclient).json()
    rows = _get(tclient, TRANSFERS)
    assert [r["id"] for r in rows] == [second["id"], first["id"]]
    assert set(rows[0]) == {"id", "date", "from_account", "to_account", "from_name", "to_name", "amount", "currency",
                            "note", "created_at", "same_as_bank_row"}
    assert (rows[0]["from_name"], rows[0]["to_name"], rows[0]["amount"], rows[0]["note"]) == ("Alice", "cash", "200.00", "back")
    assert rows[1]["note"] is None


def test_delete_is_204_and_restores_the_numbers(tclient):
    before = _accounts(tclient)
    made = _tpost(tclient).json()
    response = tclient.delete(f"{TRANSFERS}/{made['id']}")
    assert (response.status_code, response.content) == (204, b"")
    assert _accounts(tclient) == before
    assert _get(tclient, TRANSFERS) == []


def test_delete_is_404_for_an_unknown_transfer(tclient):
    response = tclient.delete(f"{TRANSFERS}/nope")
    assert (response.status_code, response.json()) == (404, {"detail": "no such transfer", "code": "no_such_transfer"})


def test_post_over_the_balance_is_409_with_the_build_message_and_writes_nothing(tclient):
    response = _tpost(tclient, {**T_BODY, "amount": "600.00"})
    assert response.status_code == 409
    assert response.json() == {"detail": "repaid 600.00 is more than Alice owes (500.00 before this row)", "code": "debt_over"}
    assert _get(tclient, TRANSFERS) == []


@pytest.mark.parametrize("frm,to", [("acc1", "alice"), ("alice", "acc1"), ("alice", "bob"), ("cash", "acc1")])
def test_post_with_a_pair_other_than_cash_and_debt_is_409_and_writes_nothing(tclient, frm, to):
    response = _tpost(tclient, {**T_BODY, "from_account": frm, "to_account": to})
    assert response.status_code == 409
    assert "only cash <-> debt and cash <-> investment are supported" in response.json()["detail"]
    assert _get(tclient, TRANSFERS) == []


def test_delete_of_a_loan_a_later_repayment_needs_is_409_and_writes_nothing(mongo_db_url, mongo_conn):
    _seed_transfers(mongo_conn, alice="0.00")
    client = _client(mongo_db_url)
    lent = _tpost(client, {**T_BODY, "from_account": "cash", "to_account": "alice", "amount": "100.00", "date": "2026-01-10"}).json()
    _tpost(client, {**T_BODY, "amount": "100.00"})
    before = (_accounts(client), _get(client, TRANSFERS))
    response = client.delete(f"{TRANSFERS}/{lent['id']}")
    assert response.status_code == 409
    assert "repaid 100.00 is more than Alice owes (0.00 before this row)" in response.json()["detail"]
    assert (_accounts(client), _get(client, TRANSFERS)) == before


@pytest.mark.parametrize("override", [
    {"amount": "0"}, {"amount": "-5.00"}, {"amount": "abc"}, {"amount": "1.234"}, {"amount": ""}, {"amount": None},
    {"from_account": "ghost"}, {"to_account": "ghost"},
    {"date": "20-01-2026"}, {"date": "yesterday"}, {"date": None},
    {"date": "2026-02-11"},  # after the app's today, 2026-02-10
])
def test_post_with_a_bad_request_is_400_and_writes_nothing(tclient, override):
    response = _tpost(tclient, {**T_BODY, **override})
    assert response.status_code == 400, response.text
    assert response.json()["detail"]
    assert _get(tclient, TRANSFERS) == []
    assert [r["balance"] for r in _of_kind(_accounts(tclient), "cash")] == ["1000.00"]


# ---------------------------------------------------------------- MF-40/T2: investment transfers

from tests.services.test_transfers import bank as _bank, seed_inv as _seed_inv  # noqa: E402

PUT_IN = {"date": "2026-01-15", "from_account": "cash", "to_account": "fund", "amount": "2500.00", "note": None}


def _inv_client(mongo_db_url, mongo_conn, *rows, **kw):
    _seed_inv(mongo_conn, *rows, **kw)
    return _client(mongo_db_url)


def test_t2_post_of_a_contribution_is_201_and_get_returns_a_null_bank_row(mongo_db_url, mongo_conn):
    client = _inv_client(mongo_db_url, mongo_conn)
    response = _tpost(client, PUT_IN)
    assert response.status_code == 201, response.text
    rows = _get(client, TRANSFERS)
    assert [(r["to_name"], r["same_as_bank_row"]) for r in rows] == [("Fund", None)]


def test_t2_get_returns_the_date_of_a_near_bank_row(mongo_db_url, mongo_conn):
    client = _inv_client(mongo_db_url, mongo_conn, _bank("b1", "-2500.00", 14))
    response = _tpost(client, PUT_IN)
    assert response.status_code == 201, response.text
    assert [r["same_as_bank_row"] for r in _get(client, TRANSFERS)] == ["2026-01-14"]


def test_t2_post_of_a_movement_already_on_record_is_409_and_writes_nothing(mongo_db_url, mongo_conn):
    client = _inv_client(mongo_db_url, mongo_conn, _bank("b1", "-2500.00", 15))
    response = _tpost(client, PUT_IN)
    assert (response.status_code, response.json()) == (409, {
        "detail": "Fund already has this movement: 2 500.00 on 2026-01-15, Black card. Nothing was recorded",
        "code": "movement_exists",
        "params": {"account": "Fund", "other": "Black card", "amount": "2500.00", "currency": "UAH", "date": "2026-01-15"}})
    assert _get(client, TRANSFERS) == []


def test_t2_post_over_the_investment_balance_is_409_and_writes_nothing(mongo_db_url, mongo_conn):
    client = _inv_client(mongo_db_url, mongo_conn, opening="1100.00")
    response = _tpost(client, {**PUT_IN, "from_account": "fund", "to_account": "cash", "amount": "1600.00"})
    assert (response.status_code, response.json()) == (409, {
        "detail": "Fund holds 1 100.00, can't take out 1 600.00. Nothing was recorded", "code": "not_enough_held",
        "params": {"account": "Fund", "held": "1100.00", "amount": "1600.00", "currency": "UAH"}})
    assert _get(client, TRANSFERS) == []


# ---------------------------------------------------------------- MF-39/T2: GET /api/accounts with balances


def _seed_balances(conn, card_limit=None):
    """The accounts of spec section 7: two cards read at 18:05, one account never read, cash, a debt, a hidden card."""
    def bank(id, name, currency="UAH", include=True, role="main"):
        return replace(account(id, currency=currency, include=include, role=role), name=name)

    cash = replace(account("acc-cash", kind="cash", cash_from=date(2026, 1, 1)), name="Cash", cash_opening=Decimal("1250.00"))
    store.replace_imported(
        conn, owners=(replace(owner(), display="Sam"),),
        accounts=(bank("acc-card", "Main card", role="income"), bank("acc-usd", "Dollar card", "USD"),
                  bank("acc-manual", "Other bank"), bank("acc-hidden", "Hidden card", include=False), cash,
                  debt_account("acc-alex", "Alex", "2200.00")),
        transactions=(tx("salary", account_id="acc-card", direction="income", amount="500.00", day=5, hour=9),),
        rules=(), rulings=(replace(attribute_ruling("salary", "2026-01"), created_by="import"),),
        categories=("Debts", "Food"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)
    read_at = datetime(2026, 12, 19, 18, 5, tzinfo=UTC)
    store.save_balances(
        conn,
        (BankBalance("acc-card", Decimal("12500.00"), "UAH", read_at, card_limit),
         BankBalance("acc-usd", Decimal("985.00"), "USD", read_at, None)),
        (BalanceRate("USD", Decimal("45.0000"), date(2026, 12, 19)),))


@pytest.fixture
def bclient(mongo_db_url, mongo_conn):
    _seed_balances(mongo_conn)
    return _client(mongo_db_url)


def _api_row(id, name, kind, currency, balance, balance_uah, read_at=None):
    return {"id": id, "name": name, "kind": kind, "owner": "Sam", "currency": currency, "balance": balance,
            "balance_uah": balance_uah, "read_at": read_at, "stale": False, "available": None,
            "investment": None}


def test_accounts_answers_with_the_total_and_every_row(bclient):
    at = "2026-12-19T18:05:00Z"
    assert _accounts(bclient) == {
        "total": {
            "amount": "60275.00", "currency": "UAH",
            "rates": [{"currency": "USD", "rate": "45.0000", "date": "2026-12-19"}],
            "by_kind": [{"kind": "bank", "amount": "56825.00"}, {"kind": "cash", "amount": "1250.00"},
                        {"kind": "debt", "amount": "2200.00"}],
            "left_out": ["acc-manual"]},
        # by name inside a kind: "Dollar card", "Main card", "Other bank"
        "accounts": [
            _api_row("acc-usd", "Dollar card", "bank", "USD", "985.00", "44325.00", at),
            _api_row("acc-card", "Main card", "bank", "UAH", "12500.00", "12500.00", at),
            _api_row("acc-manual", "Other bank", "bank", "UAH", None, None),
            _api_row("acc-cash", "Cash", "cash", "UAH", "1250.00", "1250.00"),
            _api_row("acc-alex", "Alex", "debt", "UAH", "2200.00", "2200.00"),
        ],
    }


def test_accounts_has_exactly_the_keys_total_and_accounts(bclient):
    assert sorted(_accounts(bclient)) == ["accounts", "total"]


@pytest.fixture
def limit_client(mongo_db_url, mongo_conn):
    """The same accounts; the UAH card has a credit limit."""
    _seed_balances(mongo_conn, card_limit=Decimal("20000.00"))
    return _client(mongo_db_url)


def test_accounts_returns_available_for_a_bank_account_with_a_limit(limit_client):
    rows = {r["id"]: r for r in _accounts(limit_client)["accounts"]}
    assert rows["acc-card"]["available"] == "32500.00"


def test_accounts_available_is_null_with_no_limit_and_for_the_other_kinds(limit_client):
    rows = {r["id"]: r for r in _accounts(limit_client)["accounts"]}
    assert {k: r.get("available", "no key") for k, r in rows.items() if k != "acc-card"} == {
        "acc-usd": None, "acc-manual": None, "acc-cash": None, "acc-alex": None}


def test_accounts_total_is_unchanged_by_a_limit(limit_client):
    total = _accounts(limit_client)["total"]
    assert (total["amount"], total["by_kind"], total["left_out"]) == (
        "60275.00",
        [{"kind": "bank", "amount": "56825.00"}, {"kind": "cash", "amount": "1250.00"},
         {"kind": "debt", "amount": "2200.00"}],
        ["acc-manual"])


def test_t3_accounts_returns_the_investment_object_as_strings_and_null_on_the_others(
        mongo_db_url, mongo_conn):
    client = _inv_client(
        mongo_db_url, mongo_conn, _bank("b1", "-25000.00", 10), _bank("b2", "12000.00", 12),
        opening="5000.00")
    rows = {r["id"]: r for r in _accounts(client)["accounts"]}
    assert (rows["fund"]["balance"], rows["fund"].get("investment")) == ("18000.00", {
        "opening": "5000.00", "contributed": "25000.00", "withdrawn": "12000.00", "over_withdrawn": "0.00"})
    assert {k: r.get("investment", "no key") for k, r in rows.items() if r["kind"] != "investment"} == {
        "acc1": None, "inc": None, "cash": None, "alice": None}


# ---------------------------------------------------------------- the due day (MF-42/T1, spec 5 and 6)

PUT_DUE = "/api/plan/due-day"
GOOD_DUE = {"month": "2026-02", "category": "Food", "subcategory": "Groceries", "due_day": 15, "forward": False}
DUE_SHAPE = "body must have month, category and subcategory as strings, due_day and forward"
DUE_DAY = "due_day must be a whole number from 1 to 31 or null"
DUE_FORWARD = "forward must be true or false"
NO_LINE = "no plan line for this subcategory"


def _due_put(client, body=GOOD_DUE):
    return client.put(PUT_DUE, json=body)


def _due(**changes):
    return {**GOOD_DUE, **changes}


def _days(conn):
    """The stored day of every plan line that has one."""
    return {d["_id"]: d["due_day"] for d in conn.db.plan_lines.find() if d.get("due_day") is not None}


def _set_raw_day(conn, line_id, day):
    assert conn.db.plan_lines.update_one({"_id": line_id}, {"$set": {"due_day": day}}).matched_count == 1


def _refused_due(response, status, detail, conn):
    assert (response.status_code, response.json()) == (status, _refusal_body(detail))
    assert _days(conn) == {"p3": 7}


@pytest.fixture
def due_writer(plan_writer, mongo_conn):
    _set_raw_day(mongo_conn, "p3", 7)  # Food/Groceries, the open month
    return plan_writer


@pytest.mark.parametrize("field", ["month", "category", "subcategory", "due_day", "forward"])
def test_due_day_put_is_400_when_a_field_is_missing(due_writer, mongo_conn, field):
    body = {k: v for k, v in GOOD_DUE.items() if k != field}
    _refused_due(_due_put(due_writer, body), 400, DUE_SHAPE, mongo_conn)


@pytest.mark.parametrize("body", [
    _due(month=202602), _due(category=None), _due(subcategory=None), [], "text",
], ids=["month-number", "category-null", "subcategory-null", "list", "string"])
def test_due_day_put_is_400_for_a_bad_shape(due_writer, mongo_conn, body):
    _refused_due(_due_put(due_writer, body), 400, DUE_SHAPE, mongo_conn)


def test_due_day_put_is_400_for_a_body_that_is_not_json(due_writer, mongo_conn):
    response = due_writer.put(PUT_DUE, content=b"not json", headers={"content-type": "application/json"})
    _refused_due(response, 400, DUE_SHAPE, mongo_conn)


# each body also breaks every later rule that can be broken together with it, so the answer pins the order
@pytest.mark.parametrize(("body", "detail"), [
    ({"month": "bad", "category": "", "subcategory": "x", "due_day": 0}, DUE_SHAPE),
    (_due(month="2026-13", category="", due_day=0, forward="yes"), "month must be YYYY-MM"),
    (_due(month="2026-01", category=" ", due_day=0, forward="yes"), "category must not be empty"),
    (_due(month="2026-01", category="Ghost", due_day=0, forward="yes"), DUE_DAY),
    (_due(month="2026-01", category="Ghost", forward="yes"), DUE_FORWARD),
    (_due(month="2026-01", category="Ghost"), "only the open month and later can be changed"),
    (_due(category="Ghost"), NO_LINE),
], ids=["1-shape", "2-month", "3-category", "4-due-day", "5-forward", "7-too-early", "8-no-line"])
def test_due_day_put_refusals_come_in_order(due_writer, mongo_conn, body, detail):
    _refused_due(_due_put(due_writer, body), 400, detail, mongo_conn)


@pytest.mark.parametrize("day", [0, 32, -1, 15.0, 15.5, "15", True, False])
def test_due_day_put_refuses_a_day_that_is_not_1_to_31_or_null(due_writer, mongo_conn, day):
    _refused_due(_due_put(due_writer, _due(due_day=day)), 400, DUE_DAY, mongo_conn)


@pytest.mark.parametrize("forward", [1, 0, "true", None])
def test_due_day_put_refuses_a_forward_that_is_not_a_bool(due_writer, mongo_conn, forward):
    _refused_due(_due_put(due_writer, _due(forward=forward)), 400, DUE_FORWARD, mongo_conn)


def test_due_day_put_is_409_with_no_open_month(mongo_db_url, mongo_conn):
    response = _due_put(_client(mongo_db_url), _due(month="2000-01"))
    assert (response.status_code, response.json()) == (409, {"detail": "no open month", "code": "no_open_month"})


def test_due_day_put_is_400_for_a_month_ahead_with_no_line(due_writer, mongo_conn):
    _refused_due(_due_put(due_writer, _due(month="2026-04", forward=True)), 400, NO_LINE, mongo_conn)


def test_due_day_put_sets_the_day_of_one_month(due_writer, mongo_conn):
    response = _due_put(due_writer)
    assert (response.status_code, response.json()) == (200, {"updated": 1})
    assert _days(mongo_conn) == {"p3": 15}


@pytest.mark.parametrize("day", [1, 31])
def test_due_day_put_accepts_the_edge_days_for_this_month_and_later(due_writer, mongo_conn, day):
    response = _due_put(due_writer, _due(due_day=day, forward=True))
    assert (response.status_code, response.json()) == (200, {"updated": 3})  # p3, and p8 and p9 in 2026-03
    assert _days(mongo_conn) == {"p3": day, "p8": day, "p9": day}


def test_due_day_put_null_clears_the_day(due_writer, mongo_conn):
    response = _due_put(due_writer, _due(due_day=None))
    assert (response.status_code, response.json()) == (200, {"updated": 1})
    assert _days(mongo_conn) == {}


def test_due_day_put_ignores_an_extra_key(due_writer, mongo_conn):
    response = _due_put(due_writer, _due(amount="1", note="x"))
    assert (response.status_code, response.json()) == (200, {"updated": 1})
    assert _days(mongo_conn) == {"p3": 15}


def _plan_of(client, category, currency="UAH"):
    plan = _get(client, "/api/plan", currency=currency)
    return next(c for c in plan["categories"] if c["category"] == category), plan["total"]


def _sub_days(client, category, subcategory, currency="UAH"):
    found, _ = _plan_of(client, category, currency)
    cells = next(s for s in found["subcategories"] if s["subcategory"] == subcategory)["cells"]
    return [cell.get("due_day", "absent") for cell in cells]


def test_plan_read_carries_the_day_on_subcategory_cells_only(client, mongo_conn):
    _set_raw_day(mongo_conn, "p3", 7)
    assert _sub_days(client, "Food", "Groceries") == [7, None]
    food, total = _plan_of(client, "Food")
    assert [c for c in (*food["cells"], *total) if "due_day" in c] == []


@pytest.mark.parametrize("currency", ["UAH", "USD", "ALL"])
def test_plan_read_gives_the_lowest_day_of_two_currencies_whatever_the_view(client, mongo_conn, currency):
    _set_raw_day(mongo_conn, "p8", 20)  # 2026-03 UAH
    _set_raw_day(mongo_conn, "p9", 7)  # 2026-03 USD
    assert _sub_days(client, "Food", "Groceries", currency)[-1] == 7


def test_plan_read_shows_the_day_of_a_line_of_the_other_currency(client, mongo_conn):
    _set_raw_day(mongo_conn, "p7", 9)  # Food/Cafe 2026-02 has a UAH line (p4) and this USD one
    assert _sub_days(client, "Food", "Cafe", "UAH")[0] == 9


# ---------------------------------------------------------------- closing a plan line (MF-42/T4, spec 6a)

PUT_CLOSED = "/api/plan/closed"
GOOD_CLOSED = {"month": "2026-02", "category": "Food", "subcategory": "Groceries", "closed": True}
CLOSED_SHAPE = "body must have month, category and subcategory as strings and closed"
CLOSED_BOOL = "closed must be true or false"
ONLY_OPEN = "only the open month can be changed"


def _closed_put(client, body=GOOD_CLOSED):
    return client.put(PUT_CLOSED, json=body)


def _closing(**changes):
    return {**GOOD_CLOSED, **changes}


def _marked(conn):
    """The ids of the plan lines stored as closed."""
    return sorted(d["_id"] for d in conn.db.plan_lines.find() if d.get("closed") is True)


def _mark(conn, line_id):
    assert conn.db.plan_lines.update_one({"_id": line_id}, {"$set": {"closed": True}}).matched_count == 1


def _refused_closed(response, status, detail, conn):
    assert (response.status_code, response.json()) == (status, _refusal_body(detail))
    assert _marked(conn) == []


@pytest.mark.parametrize("field", ["month", "category", "subcategory", "closed"])
def test_closed_put_is_400_when_a_field_is_missing(plan_writer, mongo_conn, field):
    body = {k: v for k, v in GOOD_CLOSED.items() if k != field}
    _refused_closed(_closed_put(plan_writer, body), 400, CLOSED_SHAPE, mongo_conn)


@pytest.mark.parametrize("body", [
    _closing(month=202602), _closing(category=None), _closing(subcategory=None), [], "text",
], ids=["month-number", "category-null", "subcategory-null", "list", "string"])
def test_closed_put_is_400_for_a_bad_shape(plan_writer, mongo_conn, body):
    _refused_closed(_closed_put(plan_writer, body), 400, CLOSED_SHAPE, mongo_conn)


def test_closed_put_is_400_for_a_body_that_is_not_json(plan_writer, mongo_conn):
    response = plan_writer.put(PUT_CLOSED, content=b"not json", headers={"content-type": "application/json"})
    _refused_closed(response, 400, CLOSED_SHAPE, mongo_conn)


# each body also breaks every later rule that can be broken together with it, so the answer pins the order
@pytest.mark.parametrize(("body", "detail"), [
    ({"month": "bad", "category": "", "subcategory": "x"}, CLOSED_SHAPE),
    (_closing(month="2026-13", category="", closed="yes"), "month must be YYYY-MM"),
    (_closing(month="2026-01", category=" ", closed="yes"), "category must not be empty"),
    (_closing(month="2026-01", category="Ghost", closed="yes"), CLOSED_BOOL),
    (_closing(month="2026-01", category="Ghost"), ONLY_OPEN),
    (_closing(category="Ghost"), NO_LINE),
], ids=["1-shape", "2-month", "3-category", "4-closed", "6-not-open", "7-no-line"])
def test_closed_put_refusals_come_in_order(plan_writer, mongo_conn, body, detail):
    _refused_closed(_closed_put(plan_writer, body), 400, detail, mongo_conn)


@pytest.mark.parametrize("closed", [1, 0, "true", None])
def test_closed_put_refuses_a_mark_that_is_not_a_bool(plan_writer, mongo_conn, closed):
    _refused_closed(_closed_put(plan_writer, _closing(closed=closed)), 400, CLOSED_BOOL, mongo_conn)


@pytest.mark.parametrize("month", ["2026-01", "2026-03"], ids=["earlier", "later"])
def test_closed_put_changes_the_open_month_only(plan_writer, mongo_conn, month):
    _refused_closed(_closed_put(plan_writer, _closing(month=month)), 400, ONLY_OPEN, mongo_conn)


@pytest.mark.parametrize(("closed", "status", "detail"), [
    (True, 409, "no open month"), ("yes", 400, CLOSED_BOOL),
], ids=["5-no-open-month", "4-before-5"])
def test_closed_put_with_no_open_month(mongo_db_url, mongo_conn, closed, status, detail):
    response = _closed_put(_client(mongo_db_url), _closing(closed=closed))
    assert (response.status_code, response.json()) == (status, _refusal_body(detail))


def test_closed_put_marks_the_line_of_the_open_month(plan_writer, mongo_conn):
    response = _closed_put(plan_writer)
    assert (response.status_code, response.json()) == (200, {"updated": 1})
    assert _marked(mongo_conn) == ["p3"]


def test_closed_put_marks_both_currencies_and_counts_them(plan_writer, mongo_conn):
    response = _closed_put(plan_writer, _closing(subcategory="Cafe"))
    assert (response.status_code, response.json()) == (200, {"updated": 2})
    assert _marked(mongo_conn) == ["p4", "p7"]


def test_closed_put_false_undoes_the_mark(plan_writer, mongo_conn):
    _mark(mongo_conn, "p3")
    response = _closed_put(plan_writer, _closing(closed=False))
    assert (response.status_code, response.json()) == (200, {"updated": 1})
    assert _marked(mongo_conn) == []


def _closed_rows(client, currency="UAH", month="2026-02"):
    body = _get(client, "/api/cycle", currency=currency, month=month)
    return {(c["category"], s["subcategory"]): s["closed"] for c in body["categories"] for s in c["subcategories"]}


@pytest.mark.parametrize("currency", ["UAH", "USD", "ALL"])
def test_cycle_read_marks_a_closed_subcategory_row_whatever_the_view(client, mongo_conn, currency):
    _mark(mongo_conn, "p7")  # only the USD line of Food/Cafe
    found = _closed_rows(client, currency)
    assert found[("Food", "Cafe")] is True
    assert [key for key, closed in found.items() if closed] == [("Food", "Cafe")]


def test_cycle_read_of_a_past_month_shows_its_marks(client, mongo_conn):
    _mark(mongo_conn, "p1")
    assert _closed_rows(client, month="2026-01")[("Food", "Groceries")] is True


# ---------------------------------------------------------------- cash edits (MF-44/T1)

from tests.services.test_cash_edits import seed as _seed_cash  # noqa: E402

CASH_EDITS = "/api/cash-edits"
C_BODY = {"counted": "700.00", "expected": "1000.00", "kind": "spending", "category": "Food", "subcategory": "Cafe"}
C_PLAIN = {"category": None, "subcategory": None}
C_FIELDS = {"id", "date", "kind", "difference", "counted", "category", "subcategory", "created_at"}
BAD_COUNTED = "counted must be 0 or more with at most 2 decimals"
BAD_EXPECTED = "expected must be a number with at most 2 decimals"


@pytest.fixture
def cclient(mongo_db_url, mongo_conn):
    """Cash 1000.00 from 2026-01-01; the app's today is 2026-02-10."""
    _seed_cash(mongo_conn)
    return _client(mongo_db_url)


def _cpost(client, body=None):
    return client.post(CASH_EDITS, json=C_BODY if body is None else body)


def _cash_balance(client):
    return _of_kind(_accounts(client), "cash")[0]["balance"]


def _nothing_saved(client):
    assert _get(client, CASH_EDITS) == []
    assert _cash_balance(client) == "1000.00"


def test_cash_edit_post_is_201_with_the_edit_and_cash_is_the_typed_amount(cclient):
    response = _cpost(cclient)
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == C_FIELDS
    assert (body["date"], body["kind"], body["difference"], body["counted"], body["category"], body["subcategory"]) == (
        "2026-02-10", "spending", "-300.00", "700.00", "Food", "Cafe")
    assert len(body["id"]) == 32
    assert _cash_balance(cclient) == "700.00"


@pytest.mark.parametrize("body,status,detail", [
    ({**C_BODY, "counted": "-1", "expected": "999.00"}, 400, BAD_COUNTED),
    ({**C_BODY, "counted": "999.00", "expected": "999.00"}, 409, "cash in hand is now 1000.00"),
    ({**C_BODY, "counted": "1000.00", "category": None, "subcategory": None}, 400, "no difference to save"),
    ({**C_BODY, "counted": "1300.00", "category": None, "subcategory": None}, 400,
     "spending needs less cash than the app shows"),
    ({**C_BODY, "category": "Debts", "subcategory": None}, 400, "Debts can't be used for cash spending"),
], ids=["shape-before-stale", "stale-before-no-difference", "no-difference-before-category",
        "sign-before-category", "category"])
def test_cash_edit_checks_answer_in_order_and_save_nothing(cclient, body, status, detail):
    response = _cpost(cclient, body)
    assert (response.status_code, response.json()) == (status, _refusal_body(detail))
    _nothing_saved(cclient)


@pytest.mark.parametrize("field,value,detail", [
    ("counted", "-5.00", BAD_COUNTED), ("counted", "1.234", BAD_COUNTED), ("counted", "", BAD_COUNTED),
    ("counted", "1000000000000", BAD_COUNTED), ("expected", "1.234", BAD_EXPECTED), ("expected", "", BAD_EXPECTED),
    ("expected", "1000000000000", BAD_EXPECTED),
])
def test_cash_edit_post_refuses_a_bad_amount_with_400(cclient, field, value, detail):
    response = _cpost(cclient, {**C_BODY, field: value})
    assert (response.status_code, response.json()) == (400, _refusal_body(detail))
    _nothing_saved(cclient)


@pytest.mark.parametrize("body", [
    {**C_BODY, "counted": 700}, {**C_BODY, "expected": 1000}, {**C_BODY, "kind": "gift"}, [C_BODY],
], ids=["counted-number", "expected-number", "unknown-kind", "not-an-object"])
def test_cash_edit_post_refuses_a_malformed_body_with_400(cclient, body):
    response = _cpost(cclient, body)
    assert response.status_code == 400, response.text
    assert response.json()["detail"]
    _nothing_saved(cclient)


@pytest.mark.parametrize("expected,counted", [("-5.00", "700.00"), ("999999999999.99", "700.00")])
def test_cash_edit_expected_may_be_negative_or_12_digits_and_is_then_stale(cclient, expected, counted):
    response = _cpost(cclient, {**C_BODY, "expected": expected, "counted": counted})
    assert (response.status_code, response.json()) == (409, {"detail": "cash in hand is now 1000.00", "code": "cash_moved", "params": {"now": "1000.00"}})
    _nothing_saved(cclient)


def test_cash_edit_delete_is_204_and_restores_the_numbers(cclient):
    before = _accounts(cclient)
    made = _cpost(cclient)
    assert made.status_code == 201, made.text
    response = cclient.delete(f"{CASH_EDITS}/{made.json()['id']}")
    assert (response.status_code, response.content) == (204, b"")
    assert _accounts(cclient) == before
    assert _get(cclient, CASH_EDITS) == []


def test_cash_edit_delete_is_404_for_an_unknown_edit(cclient):
    response = cclient.delete(f"{CASH_EDITS}/nope")
    assert response.status_code == 404, response.text
    assert response.json()["detail"]


def test_get_cash_edits_is_latest_first(cclient):
    first = _cpost(cclient)
    second = _cpost(cclient, {**C_BODY, **C_PLAIN, "counted": "500.00", "expected": "700.00", "kind": "correction"})
    assert (first.status_code, second.status_code) == (201, 201), (first.text, second.text)
    rows = _get(cclient, CASH_EDITS)
    assert [r["id"] for r in rows] == [second.json()["id"], first.json()["id"]]
    assert set(rows[0]) == C_FIELDS
    assert (rows[0]["kind"], rows[0]["difference"], rows[0]["category"]) == ("correction", "-200.00", None)


@pytest.mark.parametrize("body", [
    C_BODY, {**C_BODY, **C_PLAIN, "kind": "income", "counted": "1300.00"},
], ids=["spending", "income"])
def test_transactions_answers_200_with_the_minted_row_after_a_cash_edit(cclient, body):
    made = _cpost(cclient, body)
    assert made.status_code == 201, made.text
    screen = _get(cclient, "/api/transactions")
    assert f"cash-edit:{made.json()['id']}" in [i for g in screen["groups"] for i in _ids(g["rows"])]


# --- another change at the same moment


def test_a_busy_category_edit_is_409_with_its_text(mongo_db_url, mongo_conn, monkeypatch):
    def busy(*args, **kwargs):
        raise Busy

    seed(mongo_conn)
    monkeypatch.setattr("moneyflow.services.category_edit.set_category", busy)
    client = _client(mongo_db_url, raise_server_exceptions=False)
    response = client.put(
        "/api/transactions/f2/category", json={"category": "Food", "subcategory": None})
    assert response.status_code == 409, response.text
    assert response.json() == {"detail": "another change is being saved, try again", "code": "busy"}


# ---------------------------------------------------------------- payout date (MF-51/T3)

PREV_BOOL = "previous_month must be true or false"
PREV_INCOME = "only income can be paid in the month before"
GOOD_PAYOUT = {"month": "2026-02", "category": "Income", "subcategory": "Main job", "due_day": 30, "forward": False,
               "previous_month": True}


@pytest.fixture
def payout_writer(mongo_db_url, mongo_conn):
    seed(mongo_conn, plan=(*_plan(), _p("i2", "2026-02", "Income", "Main job", "2000.00"),
                           _p("i3", "2026-03", "Income", "Main job", "100.00")))
    _set_raw_day(mongo_conn, "p3", 7)
    return _client(mongo_db_url)


def _payout(**changes):
    return {**GOOD_PAYOUT, **changes}


def _set_raw_payout(conn, line_id, day, flag):
    update = {"$set": {"due_day": day, "due_prev_month": flag}}
    assert conn.db.plan_lines.update_one({"_id": line_id}, update).matched_count == 1


def _payout_of(conn, line_id):
    doc = conn.db.plan_lines.find_one({"_id": line_id})
    return doc.get("due_day"), doc.get("due_prev_month")


def test_due_day_put_sets_a_payout_in_the_month_before(payout_writer, mongo_conn):
    response = _due_put(payout_writer, GOOD_PAYOUT)
    assert (response.status_code, response.json()) == (200, {"updated": 1})
    assert _payout_of(mongo_conn, "i2") == (30, True)


@pytest.mark.parametrize("body", [
    {k: v for k, v in GOOD_PAYOUT.items() if k != "previous_month"}, _payout(previous_month=False),
], ids=["missing", "false"])
def test_due_day_put_without_the_month_before_turns_the_flag_off(payout_writer, mongo_conn, body):
    _set_raw_payout(mongo_conn, "i2", 15, True)
    assert _due_put(payout_writer, body).status_code == 200
    assert _payout_of(mongo_conn, "i2") == (30, False)


def test_due_day_put_of_no_day_with_the_month_before_saves_no_flag(payout_writer, mongo_conn):
    _set_raw_payout(mongo_conn, "i2", 15, True)
    assert _due_put(payout_writer, _payout(due_day=None)).status_code == 200
    assert _payout_of(mongo_conn, "i2") == (None, False)


@pytest.mark.parametrize("value", ["yes", "false", 1, 0, None], ids=["yes", "string-false", "1", "0", "null"])
def test_due_day_put_refuses_a_previous_month_that_is_not_a_bool(payout_writer, mongo_conn, value):
    _refused_due(_due_put(payout_writer, _payout(previous_month=value)), 400, PREV_BOOL, mongo_conn)


@pytest.mark.parametrize("day", [15, None], ids=["day", "no-day"])
def test_due_day_put_refuses_the_month_before_for_spending(payout_writer, mongo_conn, day):
    _refused_due(_due_put(payout_writer, _due(due_day=day, previous_month=True)), 400, PREV_INCOME, mongo_conn)


def test_due_day_put_takes_previous_month_false_for_spending(payout_writer, mongo_conn):
    assert _due_put(payout_writer, _due(previous_month=False)).status_code == 200
    assert _payout_of(mongo_conn, "p3") == (15, None)


@pytest.mark.parametrize(("body", "detail"), [
    (_payout(due_day=0, previous_month="yes"), DUE_DAY),
    (_payout(forward="yes", previous_month="yes"), DUE_FORWARD),
    (_payout(month="2026-01", previous_month="yes"), PREV_BOOL),
    (_due(month="2026-01", previous_month=True), PREV_INCOME),
], ids=["day-first", "forward-first", "bool-before-open-month", "income-before-open-month"])
def test_due_day_put_payout_refusals_come_in_order(payout_writer, mongo_conn, body, detail):
    _refused_due(_due_put(payout_writer, body), 400, detail, mongo_conn)


def _source_cells(client):
    return _get(client, "/api/plan", currency="UAH")["income"][0]["cells"]


def test_plan_read_carries_flag_and_date_on_income_cells(payout_writer, mongo_conn):
    _set_raw_payout(mongo_conn, "i2", 30, True)
    keys = ("due_day", "due_prev_month", "payout_date")
    assert [tuple(c.get(k, "absent") for k in keys) for c in _source_cells(payout_writer)] == [
        (30, True, "2026-01-30"), (None, False, None)]


def test_plan_read_adds_no_payout_key_to_spending_cells(payout_writer):
    plan = _get(payout_writer, "/api/plan", currency="UAH")
    cells = [c for cat in plan["categories"] for row in (cat, *cat["subcategories"]) for c in row["cells"]]
    assert cells
    assert [c for c in cells if "due_prev_month" in c or "payout_date" in c] == []


# ---------------------------------------------------------------- the month of a salary (MF-52/T2)

SALARY = "/api/salaries/s"
CAME = {"month": "2026-02", "start": "2026-01-28"}
CAME_EFFECT = {
    "month": "2026-02", "start": "2026-01-28", "month_start": "2026-01-28", "start_changes": True,
    "previous": {"month": "2026-01", "end": "2026-01-27"}, "moved": 4, "counted_month": "2026-02"}
WAITING = {"date": "2026-01-28", "amount": "500.00", "currency": "UAH", "amount_uah": "500.00", "description": "shop"}


def _salary_client(url, conn):
    test_salary.seed(conn)
    return TestClient(create_app(url, today=lambda: test_salary.TODAY, gate=Local()), base_url="http://127.0.0.1")


@pytest.fixture
def salaries(mongo_db_url, mongo_conn):
    return _salary_client(mongo_db_url, mongo_conn)


def _said(response):
    return response.status_code, response.json()


def test_get_a_salary(salaries):
    assert _said(salaries.get(SALARY)) == (200, {
        "transaction_id": "s", **WAITING, "month": None, "start": None,
        "months": ["2025-12", "2026-01", "2026-02"], "suggested_month": "2026-02"})


def test_preview_a_month(salaries):
    assert _said(salaries.get(f"{SALARY}/preview", params=CAME)) == (200, CAME_EFFECT)


def test_preview_a_month_with_no_start(salaries):
    response = salaries.get(f"{SALARY}/preview", params={"month": "2026-02"})
    assert response.status_code == 200 and response.json()["start"] == "2026-02-01"


def test_put_a_month(salaries, mongo_conn):
    assert _said(salaries.put(f"{SALARY}/month", json=CAME)) == (200, CAME_EFFECT)
    assert mongo_conn.db.rulings.find_one({"_id": "attribute:s"})["payload"] == {"budget_month": "2026-02"}


def test_preview_and_delete_a_month(salaries, mongo_conn):
    assert salaries.put(f"{SALARY}/month", json=CAME).status_code == 200
    previewed = salaries.get(f"{SALARY}/preview", params={"remove": "true"})
    removed = salaries.delete(f"{SALARY}/month")
    assert (previewed.status_code, removed.status_code) == (200, 200)
    assert previewed.json() == removed.json()
    got = removed.json()
    assert (got["month"], got["start"], got["month_start"], got["previous"], got["moved"]) == (
        "2026-02", None, None, {"month": "2026-01", "end": None}, 4)
    assert mongo_conn.db.rulings.find_one({"_id": "attribute:s"}) is None


def test_a_removal_has_no_counted_month(salaries):
    assert salaries.put(f"{SALARY}/month", json=CAME).status_code == 200
    previewed = salaries.get(f"{SALARY}/preview", params={"remove": "true"}).json()
    removed = salaries.delete(f"{SALARY}/month").json()
    assert (previewed["counted_month"], removed["counted_month"]) == (None, None)


def test_the_history_of_a_salary_carries_the_month_and_the_start(salaries):
    assert salaries.put(f"{SALARY}/month", json=CAME).status_code == 200
    history = _get(salaries, "/api/transactions/s/history")
    assert [(h["old"], h["new"]) for h in history] == [(None, {"budget_month": "2026-02", "start": "2026-01-28"})]


def _refused_call(client, conn, status, send, detail=None):
    before = test_salary.everything(conn)
    response = send(client)
    assert response.status_code == status, response.text
    got = response.json()["detail"]
    if detail is None:
        assert got not in ("Not Found", "Method Not Allowed", "internal error")
    else:
        assert got == detail
    assert test_salary.everything(conn) == before


UNKNOWN_SALARY = {
    "get": lambda c: c.get("/api/salaries/nope"),
    "preview": lambda c: c.get("/api/salaries/nope/preview", params=CAME),
    "put": lambda c: c.put("/api/salaries/nope/month", json=CAME),
    "delete": lambda c: c.delete("/api/salaries/nope/month"),
}


@pytest.mark.parametrize("call", UNKNOWN_SALARY)
def test_an_unknown_salary_is_404(salaries, mongo_conn, call):
    _refused_call(salaries, mongo_conn, 404, UNKNOWN_SALARY[call], "no such transaction")


def test_delete_with_no_month_is_404(salaries, mongo_conn):
    _refused_call(salaries, mongo_conn, 404, lambda c: c.delete(f"{SALARY}/month"))


@pytest.mark.parametrize("body", [
    {"content": b""}, {"content": b"not json"}, {"json": []}, {"json": {}},
    {"json": {"month": "2026-02"}}, {"json": {"start": "2026-01-28"}},
    {"json": {**CAME, "month": "2026-13"}}, {"json": {**CAME, "month": 2}},
    {"json": {**CAME, "start": "2026-02-30"}}, {"json": {**CAME, "start": "20260128"}}, {"json": {**CAME, "start": None}},
], ids=["no-body", "not-json", "list", "empty", "no-start", "no-month", "month-13", "month-number", "no-such-day",
        "day-no-dashes", "null-start"])
def test_put_refuses_a_wrong_body(salaries, mongo_conn, body):
    _refused_call(salaries, mongo_conn, 400, lambda c: c.put(f"{SALARY}/month", **body))


@pytest.mark.parametrize("params", [
    {}, {"month": "2026-13"}, {"month": "2026-02", "start": "2026-02-30"},
], ids=["no-month", "month-13", "no-such-day"])
def test_preview_refuses_a_wrong_month_or_day(salaries, mongo_conn, params):
    _refused_call(salaries, mongo_conn, 400, lambda c: c.get(f"{SALARY}/preview", params=params))


@pytest.mark.parametrize("send", [
    lambda c: c.put(f"{SALARY}/month", json={**CAME, "month": "2026-07"}),
    lambda c: c.get(f"{SALARY}/preview", params={**CAME, "month": "2026-07"}),
], ids=["put", "preview"])
def test_a_month_outside_the_list_is_400(salaries, mongo_conn, send):
    _refused_call(salaries, mongo_conn, 400, send)


@pytest.mark.parametrize("send", [
    lambda c: c.get("/api/salaries/e1"),
    lambda c: c.get("/api/salaries/e1/preview", params=CAME),
    lambda c: c.put("/api/salaries/e1/month", json=CAME),
], ids=["get", "preview", "put"])
def test_a_row_that_is_not_a_salary_is_409(salaries, mongo_conn, send):
    _refused_call(salaries, mongo_conn, 409, send)


def test_a_split_salary_is_409(salaries, mongo_conn):
    for n, amount in ((1, "100.00"), (2, "400.00")):
        plant_ruling(mongo_conn, f"split:s:{n}", "s", "split",
                     {"amount": amount, "category": "food", "subcategory": None, "label": None, "date": None})
    rebuild(mongo_conn, today=test_salary.TODAY)
    _refused_call(salaries, mongo_conn, 409, lambda c: c.put(f"{SALARY}/month", json=CAME),
                  "change it with the entries command")


def test_months_out_of_order_are_409_with_the_reason_of_the_build(salaries, mongo_conn):
    _refused_call(salaries, mongo_conn, 409, lambda c: c.put(f"{SALARY}/month", json={**CAME, "month": "2025-12"}),
                  "2026-01 would start on 2026-01-05, but 2025-12 starts on 2026-01-28")


@pytest.mark.parametrize("send", [
    lambda c: c.delete("/api/salaries/jan/month"),
    lambda c: c.get("/api/salaries/jan/preview", params={"remove": "true"}),
], ids=["delete", "preview"])
def test_removing_the_only_month_is_409(salaries, mongo_conn, send):
    _refused_call(salaries, mongo_conn, 409, send, "this is the only month, it can't be removed")


def test_meta_lists_the_waiting_salaries_oldest_first(salaries):
    assert _get(salaries, "/api/meta")["waiting_salaries"] == [
        {"transaction_id": "s", **WAITING},
        {"transaction_id": "b", **WAITING, "date": "2026-02-12"}]


def test_salary_is_true_only_on_counted_income_of_an_income_account(salaries, mongo_conn):
    plant_ruling(mongo_conn, "attribute:s", "s", "attribute", {"budget_month": "2026-02"})
    rebuild(mongo_conn, today=test_salary.TODAY)
    got = {}
    for month in ("2026-01", "2026-02"):
        page = _get(salaries, "/api/transactions", month=month)
        rows = [r for g in page["groups"] for r in g["rows"]] + page["to_review"]
        got |= {r["transaction_id"]: r.get("salary") for r in rows}
    assert {"jan", "s", "gift", "fee", "e1", "e2"} <= set(got)
    assert got == {i: i in ("jan", "s") for i in got}


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_meta_carries_the_currency_and_the_way_months_are_counted(plan_writer, mongo_conn):
    put_settings(mongo_conn, by_calendar("2026-01", "EUR"))
    body = _get(plan_writer, "/api/meta")
    assert (body["base_currency"], body["currencies"], body["months_by"]) == ("EUR", ["EUR"], "calendar")


def test_plan_put_in_the_base_currency_is_saved(plan_writer, mongo_conn):
    put_settings(mongo_conn, in_currency("EUR"))
    response = _plan_put(plan_writer, _with(currency="EUR"))
    assert response.status_code == 200, response.text
    assert response.json()["currency"] == "EUR"


def test_plan_put_in_uah_is_400_with_a_base_of_eur(plan_writer, mongo_conn):
    put_settings(mongo_conn, in_currency("EUR"))
    response = _plan_put(plan_writer)
    assert response.status_code == 400, response.text


def test_plan_put_in_eur_is_400_with_a_base_of_uah(plan_writer):
    response = _plan_put(plan_writer, _with(currency="EUR"))
    assert (response.status_code, response.json()) == (400, {"detail": BAD_CURRENCY, "code": "bad_request"})


# ---------------------------------------------------------------- calendar months on the pages (MF-50/T3)

IN_MARCH = date(2026, 3, 10)


def _by_the_calendar(conn, url, *rows):
    """A store counted by the calendar from January, built and read on 10 March."""
    cash = dataclasses.replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=Decimal("1000.00"))
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account("acc1"), account("inc", role="income"), cash), transactions=rows,
        rules=(), rulings=(), categories=("food",), fx_rates=(), category_colours={})
    put_settings(conn, by_calendar("2026-01"))
    rebuild(conn, today=IN_MARCH)
    return TestClient(create_app(url, today=lambda: IN_MARCH, gate=Local()), base_url="http://127.0.0.1")


def _january_rows():
    withdrawal = dataclasses.replace(tx("atm", day=14, month=2, amount="300.00"), mcc=6011)
    return tx("e", day=5), withdrawal


def test_a_calendar_month_with_no_rows_is_on_the_pages(mongo_db_url, mongo_conn):
    client = _by_the_calendar(mongo_conn, mongo_db_url, *_january_rows())
    meta = _get(client, "/api/meta")
    assert (meta["months"], meta["open_month"]) == (["2026-03", "2026-02", "2026-01"], "2026-03")


def test_a_plan_line_is_saved_for_the_current_calendar_month_and_not_an_earlier_one(mongo_db_url, mongo_conn):
    client = _by_the_calendar(mongo_conn, mongo_db_url, *_january_rows())
    line = {"category": "food", "subcategory": "", "currency": "UAH", "amount": "10.00"}
    assert client.put(PUT_PLAN, json={**line, "month": "2026-03"}).status_code == 200
    early = client.put(PUT_PLAN, json={**line, "month": "2026-01"})
    assert (early.status_code, early.json()) == (400, {"detail": TOO_EARLY, "code": "month_closed"})


def test_cash_counts_a_withdrawal_of_a_calendar_month_with_no_counted_rows(mongo_db_url, mongo_conn):
    client = _by_the_calendar(mongo_conn, mongo_db_url, *_january_rows())
    cash = next(a for a in _get(client, "/api/accounts")["accounts"] if a["id"] == "cash")
    assert Decimal(cash["balance"]) == Decimal("1300.00")


def test_a_store_with_no_rows_has_the_current_calendar_month_open(mongo_db_url, mongo_conn):
    meta = _get(_by_the_calendar(mongo_conn, mongo_db_url), "/api/meta")
    assert (meta["months"], meta["open_month"]) == (["2026-03", "2026-02", "2026-01"], "2026-03")


def test_with_calendar_months_no_row_says_it_is_a_salary(mongo_db_url, mongo_conn):
    income = tx("s", account_id="inc", direction="income", amount="900.00", day=2, month=3)
    client = _by_the_calendar(mongo_conn, mongo_db_url, income)
    listed = _get(client, "/api/transactions")
    rows = listed["to_review"] + [r for g in listed["groups"] for r in g["rows"]]
    this_cycle = _get(client, "/api/cycle")["to_review"]
    assert {r["salary"] for r in rows} == {False}
    assert [r["salary"] for r in this_cycle] == [False]


# ---------------------------------------------------------------- MF-50/T5: cash with no cycle


def _cash_and_no_cycle(mongo_conn, cash_from):
    cash = replace(account("acc-cash", kind="cash", cash_from=cash_from), name="Main cash", cash_opening=Decimal("120.00"))
    store.replace_imported(
        mongo_conn, owners=(owner(),), accounts=(cash,), transactions=(), rules=(), rulings=(), categories=("Food",),
        fx_rates=(), category_colours={})
    rebuild(mongo_conn, today=TODAY)


@pytest.mark.parametrize("cash_from", [date(2026, 1, 1), TODAY], ids=["past start", "starts today"])
def test_accounts_with_cash_and_no_cycle_shows_the_opening_balance(empty_client, mongo_conn, cash_from):
    _cash_and_no_cycle(mongo_conn, cash_from)
    response = empty_client.get("/api/accounts")
    assert response.status_code == 200, response.text
    assert _of_kind(response.json(), "cash")[0]["balance"] == "120.00"


def test_accounts_with_no_cycle_and_cash_starting_later_has_a_null_balance(empty_client, mongo_conn):
    _cash_and_no_cycle(mongo_conn, TODAY + timedelta(days=1))
    response = empty_client.get("/api/accounts")
    assert response.status_code == 200, response.text
    assert _of_kind(response.json(), "cash")[0]["balance"] is None


def test_a_cash_edit_with_no_cycle_is_still_refused(empty_client, mongo_conn):
    _cash_and_no_cycle(mongo_conn, date(2026, 1, 1))
    body = {"counted": "100.00", "expected": "120.00", "kind": "correction", "category": None, "subcategory": None}
    response = empty_client.post("/api/cash-edits", json=body)
    assert (response.status_code, response.json()) == (409, {"detail": "no open cycle", "code": "books_refused", "params": {"transaction": None}})
