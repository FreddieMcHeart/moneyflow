"""Read-only JSON API (MF-10/T1, spec 3.2): the six GET routes under /api and the error mapping.

The numbers are the ones tests/services/test_screens.py pins on the same seeded database; here they are checked as
JSON: money as strings, dates as ISO strings. Mock data only.
"""

import dataclasses
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneyflow.api.web import create_app
from moneyflow.services import screens
from tests.core._builders import fx_rate
from tests.services.test_screens import CATEGORIES, TODAY, _e, _ledger, _rates, seed

MONTH_ROUTES = ("/api/cycle", "/api/transactions")
CURRENCY_ROUTES = ("/api/cycle", "/api/months", "/api/transactions", "/api/plan")
ALL_ROUTES = ("/api/meta", "/api/cycle", "/api/months", "/api/transactions", "/api/plan", "/api/categories")


def _client(url, **kwargs):
    return TestClient(create_app(url, today=lambda: TODAY), **kwargs)


@pytest.fixture
def client(db_url, conn):
    seed(conn)
    return _client(db_url)


@pytest.fixture
def empty_client(db_url, conn):
    return _client(db_url)


def _get(client, path, **params):
    response = client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _row(tid, date, description, account, category, subcategory, amount, currency, uah, mcc=None):
    return {"transaction_id": tid, "part": 0, "date": date, "description": description, "account": account,
            "category": category, "subcategory": subcategory, "amount": amount, "currency": currency,
            "amount_uah": uah, "mcc": mcc}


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
        "category_colours": {}, "to_review_count": 3, "today": "2026-02-10"}


def test_meta_of_an_empty_store(empty_client):
    assert _get(empty_client, "/api/meta") == {
        "months": [], "open_month": None, "categories": [], "category_colours": {}, "to_review_count": 0,
        "today": "2026-02-10"}


def test_meta_carries_the_colour_map(db_url, conn):
    colours = {"Food": "#e8a87c", "Rent": "#8fb8de"}
    seed(conn, colours=colours)
    assert _get(_client(db_url), "/api/meta")["category_colours"] == colours


def test_the_url_comes_from_the_environment_when_none_is_given(db_url, conn, monkeypatch):
    seed(conn)
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", db_url)
    body = _get(TestClient(create_app(today=lambda: TODAY)), "/api/meta")
    assert body["open_month"] == "2026-02"


# ---------------------------------------------------------------- cycle


def test_cycle_defaults_to_the_open_month(client):
    body = _get(client, "/api/cycle", currency="UAH")
    assert body["headline"] == {"month": "2026-02", "start": "2026-02-01", "end": None, "open": True, "day": 10,
                                "days_total": 31, "days_left": 21}
    assert body["stats"] == {"income": "2000.00", "income_count": 1, "plan": "1260.00", "plan_categories": 3,
                             "spent": "1050.25", "spent_pct_of_plan": 83, "left": "209.75", "per_day_left": "9.99"}
    assert set(body) == {"headline", "stats", "categories", "pie", "coming_up", "to_review"}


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
        {"subcategory": "Groceries", "plan": "300.00", "spent": "200.00", "left": "100.00", "state": "ok", "count": 1},
        {"subcategory": "Cafe", "plan": "100.00", "spent": "50.25", "left": "49.75", "state": "ok", "count": 1}]


def test_cycle_pie_and_coming_up(client):
    body = _get(client, "/api/cycle", currency="UAH")
    assert body["pie"] == [{"label": "Rent", "spent": "800.00", "share_pct": 76},
                           {"label": "Food", "spent": "250.25", "share_pct": 24}]
    assert body["coming_up"] == [
        {"category": "Food", "subcategory": "Groceries", "plan": "300.00", "spent": "200.00", "left": "100.00"},
        {"category": "Transport", "subcategory": "Bus", "plan": "60.00", "spent": "0.00", "left": "60.00"},
        {"category": "Food", "subcategory": "Cafe", "plan": "100.00", "spent": "50.25", "left": "49.75"}]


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


def test_plan_ahead(client):
    body = _get(client, "/api/plan", currency="UAH")
    cell = {"month": "2026-03", "amount": "310.00"}
    assert body == {"months": ["2026-03"],
                    "categories": [{"category": "Food", "cells": [cell],
                                    "subcategories": [{"subcategory": "Groceries", "cells": [cell]}]}],
                    "total": [cell], "rate": None}


def test_plan_ahead_all_view(client):
    body = _get(client, "/api/plan", currency="ALL")
    assert body["total"] == [{"month": "2026-03", "amount": "706.00"}]
    assert body["rate"] == {"day": "2026-02-02", "rate": "99.00"}


def test_plan_ahead_all_view_without_a_rate_on_the_first_of_the_month_uses_the_latest_official(db_url, conn):
    seed(conn, rates=tuple(r for r in _rates() if r.date != date(2026, 3, 1)))
    body = _get(_client(db_url), "/api/plan", currency="ALL")
    assert body["total"] == [{"month": "2026-03", "amount": "706.00"}]  # 310 + 4 x 99
    assert body["rate"] == {"day": "2026-02-02", "rate": "99.00"}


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
    assert (response.status_code, response.json()) == (404, {"detail": "no such month"})


def test_no_open_month_on_an_empty_store_is_404(empty_client):
    response = empty_client.get("/api/cycle")
    assert (response.status_code, response.json()) == (404, {"detail": "no such month"})


def test_build_refused_from_an_all_view_is_409_with_its_message(db_url, conn):
    seed(conn, ledger=_ledger() + (_e("f8", "Food", "Cafe", "-2.00", 9, 2, currency="USD", account_id="acc_usd", uah=None),))
    response = _client(db_url).get("/api/cycle", params={"currency": "ALL"})
    assert response.status_code == 409
    assert "not converted to UAH" in response.json()["detail"]


def test_missing_official_rate_is_409(db_url, conn):
    seed(conn, rates=(fx_rate(2, "99", month=2),))
    response = _client(db_url).get("/api/cycle", params={"currency": "ALL"})
    assert response.status_code == 409
    assert "no official rate" in response.json()["detail"]


def test_unreachable_store_is_503_without_the_url(db_url):
    url = "postgresql://nobody:hunter2@127.0.0.1:1/nowhere?connect_timeout=2"
    response = _client(url).get("/api/meta")
    assert (response.status_code, response.json()) == (503, {"detail": "store unavailable"})
    assert "hunter2" not in response.text and "127.0.0.1" not in response.text and "nowhere" not in response.text


def test_a_mongo_url_serves_the_seeded_data(mongo_db_url, mongo_conn):
    seed(mongo_conn)
    body = _get(_client(mongo_db_url), "/api/meta")
    assert (body["open_month"], body["to_review_count"], body["months"]) == ("2026-02", 3, ["2026-02", "2026-01"])


def test_an_unreachable_mongo_url_is_503_without_the_url():
    url = "mongodb://nobody:hunter2@127.0.0.1:1/nowhere?serverSelectionTimeoutMS=200"
    response = _client(url).get("/api/meta")
    assert (response.status_code, response.json()) == (503, {"detail": "store unavailable"})
    assert "hunter2" not in response.text and "127.0.0.1" not in response.text and "nowhere" not in response.text


@pytest.mark.parametrize("path", CURRENCY_ROUTES)
@pytest.mark.parametrize("currency", ["EUR", "uah", ""])
def test_bad_currency_is_422(client, path, currency):
    assert _get(client, "/api/meta")["open_month"] == "2026-02"
    assert client.get(path, params={"currency": currency}).status_code == 422


@pytest.mark.parametrize("error", [LookupError("boom"), KeyError("boom"), IndexError("boom")])
def test_only_an_unknown_month_is_404_any_other_lookup_error_is_500(db_url, conn, monkeypatch, error):
    seed(conn)
    healthy = _client(db_url, raise_server_exceptions=False)
    assert healthy.get("/api/meta").status_code == 200

    def broken(*args, **kwargs):
        raise error

    monkeypatch.setattr(screens, "load", broken)
    for path in ALL_ROUTES:
        response = healthy.get(path)
        assert response.status_code == 500, path
        assert response.json().get("detail") != "no such month", path


def test_unknown_api_path_is_a_json_404(client):
    assert _get(client, "/api/meta")["open_month"] == "2026-02"
    response = client.get("/api/nope")
    assert response.status_code == 404 and response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Not Found"}


# ---------------------------------------------------------------- AC7: nothing changes data


def test_the_only_write_route_is_the_colour_put(client):
    app = client.app
    api = [r for r in app.routes if getattr(r, "path", "").startswith("/api")]
    gets = [r for r in api if set(r.methods) & {"GET", "HEAD"}]
    assert sorted(r.path for r in gets) == sorted(ALL_ROUTES)
    assert all(set(r.methods) <= {"GET", "HEAD"} for r in gets)
    others = [r for r in api if r not in gets]
    assert [(r.path, set(r.methods)) for r in others] == [("/api/categories/{name}/colour", {"PUT"})]


@pytest.mark.parametrize("path", ALL_ROUTES)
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


def test_static_assets_and_index_fallback(db_url, conn, dist):
    seed(conn)
    client = _client(db_url)
    assert client.get("/assets/app.js").text == "console.log('mock')"
    for path in ("/", "/months", "/transactions/2026-01"):
        response = client.get(path)
        assert (response.status_code, response.text) == (200, "<html>mock shell</html>"), path


def test_unknown_api_path_stays_a_json_404_with_the_ui_mounted(db_url, conn, dist):
    seed(conn)
    client = _client(db_url)
    assert _get(client, "/api/meta")["open_month"] == "2026-02"
    response = client.get("/api/nope")
    assert response.status_code == 404 and response.headers["content-type"].startswith("application/json")


def test_categories_omit_a_subcategory_last_used_65_days_before_today_and_list_one_used_64_days_before(db_url, conn):
    old, fresh = date(2025, 12, 7), date(2025, 12, 8)  # 65 and 64 days before TODAY
    moved = {"j3": dataclasses.replace(_e("j3", "Rent", "Old", "-500.00", 2), date=old),
             "j2": dataclasses.replace(_e("j2", "Rent", "Fresh", "-30.00", 6), date=fresh)}
    seed(conn, ledger=tuple(moved.get(e.transaction_id, e) for e in _ledger()))
    rent = next(c for c in _get(_client(db_url), "/api/categories")["categories"] if c["category"] == "Rent")
    assert rent["subcategories"] == ["Fresh", "Housing"]



# ---------------------------------------------------------------- the colour write (MF-17/T1, spec 6.3)

TOKEN = "tok-for-tests"
GOOD = {"authorization": f"Bearer {TOKEN}"}
COLOURS = {"Food": "#e8a87c", "Rent": "#8fb8de"}
PUT_FOOD = "/api/categories/Food/colour"


@pytest.fixture
def writer(db_url, conn, monkeypatch):
    seed(conn, colours=COLOURS)
    monkeypatch.setenv("MONEYFLOW_WRITE_TOKEN", TOKEN)
    return _client(db_url)


def _meta_colours(client):
    return _get(client, "/api/meta")["category_colours"]


def _put(client, path=PUT_FOOD, body=None, headers=GOOD):
    return client.put(path, json={"colour": "#112233"} if body is None else body, headers=headers)


@pytest.mark.parametrize("token", [None, ""])
def test_put_is_403_when_the_server_has_no_write_token(db_url, conn, monkeypatch, token):
    seed(conn, colours=COLOURS)
    if token is None:
        monkeypatch.delenv("MONEYFLOW_WRITE_TOKEN", raising=False)
    else:
        monkeypatch.setenv("MONEYFLOW_WRITE_TOKEN", token)
    client = _client(db_url)
    response = _put(client, headers={"authorization": "Bearer "})
    assert (response.status_code, response.json()) == (403, {"detail": "writes are off: MF_WRITE_TOKEN is not set"})
    assert _put(client).status_code == 403
    assert _meta_colours(client) == COLOURS


@pytest.mark.parametrize("headers", [{}, {"authorization": "Basic abc"}, {"authorization": TOKEN},
                                     {"authorization": "Bearer wrong"}, {"authorization": f"Bearer {TOKEN}x"}])
def test_put_is_401_without_the_right_bearer_token(writer, headers):
    response = _put(writer, headers=headers)
    assert (response.status_code, response.json()) == (401, {"detail": "write token missing or wrong"})
    assert _meta_colours(writer) == COLOURS


@pytest.mark.parametrize("body", [{"colour": "#GGGGGG"}, {"colour": "red"}, {"colour": "#ABCDEF"}, {"colour": "#abc"},
                                  {"colour": "#abcdef0"}, {"colour": "abcdef"}, {"colour": ""}, {}, {"colour": 1},
                                  {"colour": None}, {"other": "#112233"}, ["#112233"], "#112233", 5])
def test_put_is_400_for_a_bad_colour_or_body(writer, body):
    response = _put(writer, body=body)
    assert (response.status_code, response.json()) == (400, {"detail": "colour must be #rrggbb, lower-case hex"})
    assert _meta_colours(writer) == COLOURS


def test_put_is_400_for_a_body_that_is_not_json(writer):
    response = writer.put(PUT_FOOD, content=b"not json", headers={**GOOD, "content-type": "application/json"})
    assert (response.status_code, response.json()) == (400, {"detail": "colour must be #rrggbb, lower-case hex"})
    empty = writer.put(PUT_FOOD, headers=GOOD)
    assert (empty.status_code, empty.json()) == (400, {"detail": "colour must be #rrggbb, lower-case hex"})
    assert _meta_colours(writer) == COLOURS


def test_put_is_404_for_an_unknown_category(writer):
    response = _put(writer, path="/api/categories/Ghost/colour")
    assert (response.status_code, response.json()) == (404, {"detail": "no such category"})
    assert _meta_colours(writer) == COLOURS


def test_put_writes_the_colour_and_meta_carries_it(writer):
    response = _put(writer)
    assert (response.status_code, response.json()) == (200, {"category": "Food", "colour": "#112233"})
    assert _meta_colours(writer) == {"Food": "#112233", "Rent": "#8fb8de"}


def test_put_sets_a_colour_on_a_category_that_had_none(writer):
    response = _put(writer, path="/api/categories/Transport/colour", body={"colour": "#0a0b0c"})
    assert (response.status_code, response.json()) == (200, {"category": "Transport", "colour": "#0a0b0c"})
    assert _meta_colours(writer)["Transport"] == "#0a0b0c"


def test_the_checks_run_in_order_403_then_401_then_400_then_404(db_url, conn, monkeypatch):
    seed(conn, colours=COLOURS)
    monkeypatch.delenv("MONEYFLOW_WRITE_TOKEN", raising=False)
    assert _put(_client(db_url), body={"colour": "red"}, headers={}).status_code == 403
    monkeypatch.setenv("MONEYFLOW_WRITE_TOKEN", TOKEN)
    client = _client(db_url)
    assert _put(client, body={"colour": "red"}, headers={}).status_code == 401
    assert _put(client, path="/api/categories/Ghost/colour", body={"colour": "red"}).status_code == 400
    assert _put(client, path="/api/categories/Ghost/colour").status_code == 404


def test_the_token_is_read_when_the_app_is_built(db_url, conn, monkeypatch):
    seed(conn, colours=COLOURS)
    monkeypatch.setenv("MONEYFLOW_WRITE_TOKEN", TOKEN)
    client = _client(db_url)
    monkeypatch.setenv("MONEYFLOW_WRITE_TOKEN", "changed-later")
    assert _put(client).status_code == 200
