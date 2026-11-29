from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from moneyflow.api import web
from moneyflow.api.web_models import _money
from tests.services.test_screens import TODAY, _seed

DIST = "MONEYFLOW_WEB_DIST"


@pytest.fixture
def client(conn, db_url, monkeypatch):
    _seed(conn)
    conn.commit()
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", db_url)
    return TestClient(web.create_app(today=lambda: TODAY))


def test_money_is_rounded_half_up_to_cents():
    assert _money(Decimal("0.005")) == "0.01"
    assert _money(Decimal("-0.005")) == "-0.01"
    assert _money(Decimal("120.5")) == "120.50"


def test_meta(client):
    assert client.get("/api/meta").json() == {
        "months": ["2026-01"], "open_month": "2026-01", "categories": ["Cafe", "Salary", "Transport"],
        "to_review_count": 1, "today": TODAY.isoformat()}


def test_cycle_shape_and_money_strings(client):
    body = client.get("/api/cycle").json()
    assert body["headline"]["month"] == "2026-01" and body["headline"]["open"] is True
    assert body["stats"]["income"] == "1000.00" and body["stats"]["spent"] == "13.50"
    assert body["stats"]["left"] == "106.50" and body["stats"]["plan"] == "120.00"
    assert [c["category"] for c in body["categories"]] == ["Cafe", "Transport"]
    assert body["to_review"][0]["transaction_id"] == "t5" and body["to_review"][0]["date"] == "2026-01-06"
    assert client.get("/api/cycle", params={"month": "2026-01", "currency": "USD"}).json()["stats"]["spent"] == "2.00"


def test_months_transactions_plan_categories(client):
    assert client.get("/api/months").json()["overview"][0]["spent"] == "13.50"
    tx = client.get("/api/transactions", params={"category": "Cafe", "text": "latte"}).json()
    assert [(g["category"], g["total"]) for g in tx["groups"]] == [("Cafe", "10.50")]
    assert client.get("/api/plan").json()["months"] == ["2026-02"]
    assert [c["category"] for c in client.get("/api/plan").json()["categories"]] == ["Transport"]
    assert client.get("/api/plan", params={"currency": "USD"}).json()["categories"] == []
    assert [c["category"] for c in client.get("/api/categories").json()["categories"]] == ["Cafe", "Transport"]


@pytest.mark.parametrize("path", ["/api/cycle", "/api/transactions", "/api/categories"])
def test_unknown_month_is_404(client, path):
    response = client.get(path, params={"month": "2030-01"})
    assert response.status_code == 404 and response.json() == {"detail": "no such month"}


def test_all_view_refusal_is_409(client, conn):
    conn.execute("update ledger_entries set amount_uah = null where transaction_id = 't4'")
    conn.commit()
    response = client.get("/api/cycle", params={"currency": "ALL"})
    assert response.status_code == 409 and "not converted to UAH" in response.json()["detail"]


def test_bad_currency_is_422(client):
    assert client.get("/api/cycle", params={"currency": "EUR"}).status_code == 422


def test_no_database_url_refuses_to_build_the_app(monkeypatch):
    monkeypatch.delenv("MONEYFLOW_DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="MONEYFLOW_DATABASE_URL is not set"):
        web.create_app()


def test_unreachable_store_is_503_without_details():
    app = web.create_app("postgresql://nobody@127.0.0.1:1/none", today=lambda: date(2026, 1, 12))
    response = TestClient(app).get("/api/meta")
    assert response.status_code == 503 and response.json() == {"detail": "store unavailable"}


def test_every_route_is_read_only(client):
    for route in client.app.routes:
        assert set(getattr(route, "methods", None) or ()) <= {"GET", "HEAD"}, route.path
    for path in ["/api/meta", "/api/cycle", "/api/months", "/api/transactions", "/api/plan", "/api/categories"]:
        assert client.post(path).status_code == 405, path


def test_static_catch_all(client, tmp_path, monkeypatch, conn, db_url):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "index.html").write_text("<html>spa</html>")
    monkeypatch.setenv(DIST, str(tmp_path))
    app = TestClient(web.create_app(today=lambda: TODAY))
    assert app.get("/months").text == "<html>spa</html>"
    assert app.get("/assets/app.js").text == "console.log(1)"
    assert app.get("/api/nope").status_code == 404 and app.get("/api/nope").json() == {"detail": "Not Found"}


def test_no_dist_means_no_catch_all(client, tmp_path, monkeypatch):
    monkeypatch.setenv(DIST, str(tmp_path / "missing"))
    assert TestClient(web.create_app(today=lambda: TODAY)).get("/months").status_code == 404


def test_internal_key_error_is_500_not_404(conn, db_url, monkeypatch):
    _seed(conn)
    conn.commit()
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", db_url)

    def boom(*args, **kwargs):
        return {}[42]

    monkeypatch.setattr(web.screens, "meta", boom)
    response = TestClient(web.create_app(today=lambda: TODAY), raise_server_exceptions=False).get("/api/meta")
    assert response.status_code == 500, response.text
    assert "42" not in response.text
