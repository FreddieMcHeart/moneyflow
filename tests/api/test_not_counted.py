"""PUT and DELETE /api/transactions/{id}/not-counted and the list on the page (MF-48/T1). Mock data only."""

import pytest
from fastapi.testclient import TestClient

from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from moneyflow.core.model import BuildRefused
from tests.core._builders import TODAY
from tests.services.not_counted_seed import marks, seed, written

BAD_REASON = "the reason must be 1 to 200 characters"


@pytest.fixture
def client(mongo_db_url, mongo_conn):
    seed(mongo_conn)
    app = create_app(mongo_db_url, today=lambda: TODAY, gate=Local())
    return TestClient(app, base_url="http://127.0.0.1")


def _path(transaction_id):
    return f"/api/transactions/{transaction_id}/not-counted"


def _put(client, transaction_id="t2", note="mine"):
    return client.put(_path(transaction_id), json={"note": note})


def _answer(response):
    return response.status_code, response.json()


def _page(client, **params):
    response = client.get("/api/transactions", params={"month": "2026-01", **params})
    assert response.status_code == 200, response.text
    return response.json()


def _grouped(page):
    return sorted(r["transaction_id"] for g in page["groups"] for r in g["rows"])


def test_put_and_delete_answer_with_the_note(client, mongo_conn):
    assert _answer(_put(client)) == (200, {"transaction_id": "t2", "note": "mine"})
    assert [m["transaction_id"] for m in marks(mongo_conn)] == ["t2"]
    assert _answer(client.delete(_path("t2"))) == (200, {"transaction_id": "t2", "note": None})
    assert marks(mongo_conn) == []


@pytest.mark.parametrize("body", [
    {"content": b""}, {"content": b"not json"}, {"json": []}, {"json": "text"}, {"json": {}},
    {"json": {"note": None}}, {"json": {"note": 5}}, {"json": {"note": ""}}, {"json": {"note": "   "}},
    {"json": {"note": "x" * 201}},
], ids=["no-body", "not-json", "list", "string", "no-note", "null", "number", "empty", "blanks", "201"])
def test_put_refuses_a_bad_reason(client, mongo_conn, body):
    before = written(mongo_conn)
    assert _answer(client.put(_path("t2"), **body)) == (400, {"detail": BAD_REASON, "code": "reason_length"})
    assert written(mongo_conn) == before


def test_put_checks_the_body_before_the_transaction(client):
    assert _answer(_put(client, "nope", "")) == (400, {"detail": BAD_REASON, "code": "reason_length"})


def test_put_takes_200_characters_and_trims_the_blanks_around_them(client, mongo_conn):
    assert _answer(_put(client, note=f"  {'x' * 200}  ")) == (200, {"transaction_id": "t2", "note": "x" * 200})
    assert [m["payload"]["note"] for m in marks(mongo_conn)] == ["x" * 200]


def test_put_on_an_unknown_transaction_is_404(client):
    assert _answer(_put(client, "nope")) == (404, {"detail": "no such transaction", "code": "no_such_transaction"})


def test_delete_with_no_mark_is_404(client):
    assert _answer(client.delete(_path("t2"))) == (404, {"detail": "this transaction is counted", "code": "is_counted"})


@pytest.mark.parametrize(("transaction_id", "detail", "code"), [
    ("t3", "this transaction is already not counted: hold", {"code": "already_not_counted", "params": {"reason": "hold"}}),
    ("t4", "this transaction can't be left out", {"code": "cannot_leave_out"}),
    ("salary", "this income is set as the income of 2026-01, it can't be left out",
     {"code": "is_income_of_month", "params": {"month": "2026-01"}}),
])
def test_put_refusals_are_409_with_the_reason(client, mongo_conn, transaction_id, detail, code):
    before = written(mongo_conn)
    assert _answer(_put(client, transaction_id)) == (409, {"detail": detail, **code})
    assert written(mongo_conn) == before


def test_put_on_a_marked_row_is_409(client):
    _put(client)
    assert _answer(_put(client)) == (409, {"detail": "already not counted", "code": "already_not_counted", "params": {"reason": None}})


def test_put_that_the_build_refuses_is_409_with_its_reason(client, mongo_conn, monkeypatch):
    def refuse(inputs):
        raise BuildRefused("mock refusal", None)

    monkeypatch.setattr("moneyflow.core.build.build", refuse)
    before = written(mongo_conn)
    assert _answer(_put(client)) == (409, {"detail": "mock refusal", "code": "books_refused", "params": {"transaction": None}})
    assert written(mongo_conn) == before


def test_a_marked_row_takes_no_category_edit(client):
    _put(client)
    response = client.put("/api/transactions/t2/category", json={"category": "misc", "subcategory": None})
    assert _answer(response) == (409, {"detail": "not categorizable", "code": "not_categorizable"})


def test_the_page_lists_marked_rows_and_leaves_them_out_of_everything_else(client):
    before = _page(client)
    assert before["not_counted"] == []
    _put(client, "t2", "a present")
    _put(client, "t1", "not mine")
    page = _page(client)
    assert page["not_counted"] == [
        {"transaction_id": "t2", "date": "2026-01-07", "description": "cafe latte", "account": "acc1",
         "amount": "-22.00", "currency": "UAH", "note": "a present"},
        {"transaction_id": "t1", "date": "2026-01-06", "description": "mystery", "account": "acc1",
         "amount": "-11.00", "currency": "UAH", "note": "not mine"},
    ]
    assert _grouped(page) == [i for i in _grouped(before) if i != "t2"]
    assert [r["transaction_id"] for r in page["to_review"]] == [
        r["transaction_id"] for r in before["to_review"] if r["transaction_id"] != "t1"]
    # m1 is the other row of food/cafe, so the group stays with its own total
    assert [(g["count"], g["total"]) for g in page["groups"] if g["subcategory"] == "cafe"] == [(1, "77.00")]


def test_the_page_filters_the_marked_rows_as_the_groups(client):
    _put(client, "t5")
    _put(client, "t2")
    _put(client, "t1")

    def listed(**params):
        return [r["transaction_id"] for r in _page(client, **params)["not_counted"]]

    assert listed(category="misc") == ["t5"]  # the stored category ruling; a rule's category is not stored
    assert listed(text="LATTE") == ["t2"]
    assert listed(currency="USD") == []


def test_the_history_shows_the_mark_and_the_undo(client):
    _put(client, "t5", "mine")
    client.delete(_path("t5"))
    history = client.get("/api/transactions/t5/history").json()
    assert [(c["old"], c["new"]) for c in history] == [
        ({"category": "misc", "subcategory": None, "decided_by": "ruling:category:t5"},
         {"not_counted": True, "note": "mine"}),
        ({"not_counted": True, "note": "mine"}, None),
    ]
