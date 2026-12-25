"""services/to_review: the same rows as the Transactions page, every month (MF-53/T1, spec section 2)."""

from fastapi.testclient import TestClient

from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from moneyflow.services.to_review import to_review
from tests.services.test_screens import TODAY, seed


def test_to_review_is_the_lists_of_the_api_month_by_month(store_conn, store_url):
    seed(store_conn)
    api = TestClient(create_app(store_url, today=lambda: TODAY, gate=Local()), base_url="http://127.0.0.1")
    meta = api.get("/api/meta").json()
    rows = [row for month in meta["months"]
            for row in api.get("/api/transactions", params={"month": month}).json()["to_review"]]
    assert [r["transaction_id"] for r in rows] == ["f7", "f4", "g1"]
    assert to_review(store_conn, today=TODAY) == {"to_review_count": meta["to_review_count"], "rows": rows}


def test_to_review_of_an_empty_store(store_conn):
    assert to_review(store_conn, today=TODAY) == {"to_review_count": 0, "rows": []}
