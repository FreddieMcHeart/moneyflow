"""`/api/meta` tells the page whether the store is a copy."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from moneyflow.services.demo import load_demo
from tests.copy_helpers import ADDRESS, put_mark

TODAY = date(2026, 2, 10)


@pytest.fixture
def client(mongo_db_url, mongo_conn):
    load_demo(mongo_conn, TODAY)
    return TestClient(create_app(mongo_db_url, today=lambda: TODAY, gate=Local()), base_url="http://127.0.0.1")


def _meta(client) -> dict:
    response = client.get("/api/meta")
    assert response.status_code == 200, response.text
    return response.json()


def test_not_live_is_null_without_the_mark(client):
    assert _meta(client).get("not_live", "no such field") is None


@pytest.mark.parametrize("address", [None, ADDRESS], ids=["no address", "address"])
def test_not_live_has_the_address_and_the_time_with_the_mark(client, mongo_conn, address):
    put_mark(mongo_conn, live_at=address)
    found = _meta(client).get("not_live")
    assert found is not None and set(found) == {"live_at", "since"}
    assert found["live_at"] == address and found["since"].startswith("2026-02-10T12:00:00")
