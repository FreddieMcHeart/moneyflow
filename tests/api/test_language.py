"""PUT /api/me/language and me.language of the meta (MF-58/T2, spec section 5). Made-up people only."""

import json
import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from tests.api.test_access import CLOSED, NO_ROLE, Listed, _app, _roles
from tests.api.test_who import (  # noqa: F401  (bank_job is an autouse fixture)
    OWNER, SALARY_MONTH, SECOND, _a_ruling, _client, _new_records, _seed, bank_job)
from tests.copy_helpers import REFUSAL, put_mark, whole_store
from tests.services.test_screens import TODAY

ROUTE = "/api/me/language"


@pytest.fixture(autouse=True)
def no_page(tmp_path, monkeypatch):
    """No built web app, so its catch-all route doesn't answer for a missing one."""
    monkeypatch.setenv("MONEYFLOW_WEB_DIST", str(tmp_path))


@pytest.fixture
def client(mongo_db_url, mongo_conn):
    _seed(mongo_conn)
    return _client(mongo_db_url)


def _local(url):
    return TestClient(create_app(url, today=lambda: TODAY, gate=Local()), base_url="http://127.0.0.1")


def _answer(response):
    return response.status_code, response.json()


def _stored(conn) -> dict:
    """{address: the stored value} of every language document."""
    found = conn.db.build_state.find({"_id": {"$regex": "^language:"}})
    return {d["_id"].removeprefix("language:"): d["language"] for d in found}


def _me(client) -> dict:
    return client.get("/api/meta").json()["me"]


PEOPLE = {
    "owner": (lambda url: _client(url, OWNER), OWNER, "owner", True),
    "editor": (lambda url: _client(url, SECOND), SECOND, "editor", False),
    "local": (_local, "local", "owner", False),
}


@pytest.mark.parametrize("person", PEOPLE)
def test_a_saved_language_comes_back_with_the_meta(client, mongo_conn, mongo_db_url, person):
    build, email, role, people = PEOPLE[person]
    mine = build(mongo_db_url)
    assert _answer(mine.put(ROUTE, json={"language": "ru"})) == (200, {"language": "ru"})
    assert _me(mine) == {"email": email, "role": role, "people": people, "language": "ru"}
    assert _stored(mongo_conn) == {email: "ru"}


def test_each_of_two_people_sees_their_own_choice(client, mongo_db_url):
    second = _client(mongo_db_url, SECOND)
    assert client.put(ROUTE, json={"language": "ru"}).status_code == 200
    assert second.put(ROUTE, json={"language": "uk"}).status_code == 200
    assert (_me(client).get("language"), _me(second).get("language")) == ("ru", "uk")


@pytest.mark.parametrize("person", PEOPLE)
def test_the_meta_has_null_before_any_choice(client, mongo_db_url, person):
    build, email, role, people = PEOPLE[person]
    assert _me(build(mongo_db_url)) == {"email": email, "role": role, "people": people, "language": None}


BAD = {
    **{name: json.dumps({"language": value}) for name, value in [
        ("upper", "RU"), ("three", "rus"), ("one", "r"), ("empty", ""), ("newline", "ru\n"), ("digits", "12"), ("cyrillic", "яя"),
        ("number", 1), ("null", None), ("list", ["ru"])]},
    "missing-field": "{}",
    "no-body": "",
    "not-json": "{broken",
    "an-array": '["ru"]',
    "a-string": '"ru"',
    "a-null": "null",
}


@pytest.mark.parametrize("case", BAD)
def test_a_bad_body_is_400_and_saves_and_records_nothing(client, mongo_conn, case):
    before = whole_store(mongo_conn)
    response = client.put(ROUTE, content=BAD[case], headers={"content-type": "application/json"})
    assert (response.status_code, response.json().get("code")) == (400, "bad_request")
    assert whole_store(mongo_conn) == before


@pytest.mark.parametrize("chosen", ["uk", "zz"])
def test_any_two_lower_case_letters_are_taken(client, mongo_conn, chosen):
    assert _answer(client.put(ROUTE, json={"language": chosen})) == (200, {"language": chosen})
    assert _me(client)["language"] == chosen


@pytest.mark.parametrize("case", NO_ROLE)
def test_a_person_without_a_role_is_refused_and_nothing_is_saved(client, mongo_conn, mongo_db_url, case):
    stored, body = NO_ROLE[case]
    _roles(mongo_conn, (OWNER, "owner"), *stored)
    before = whole_store(mongo_conn)
    second = _app(mongo_db_url, Listed(SECOND))
    assert _answer(second.put(ROUTE, json={"language": "ru"})) == (403, body)
    # the answer of the other routes, so the two stay the same
    assert _answer(second.get("/api/cycle")) == (403, body)
    assert body["detail"] == CLOSED["detail"]
    assert whole_store(mongo_conn) == before


def test_a_body_cannot_name_another_person(client, mongo_conn):
    mongo_conn.db.build_state.insert_one({"_id": f"language:{SECOND}", "language": "uk"})
    response = client.put(ROUTE, json={"language": "ru", "email": SECOND})
    assert _answer(response) == (200, {"language": "ru"})
    assert _stored(mongo_conn) == {SECOND: "uk", OWNER: "ru"}


@pytest.mark.parametrize("person", PEOPLE)
def test_a_save_leaves_one_record_with_the_address_as_its_target(client, mongo_conn, mongo_db_url, person):
    build, email, _, _ = PEOPLE[person]
    mine = build(mongo_db_url)
    response, records = _new_records(mongo_conn, lambda: mine.put(ROUTE, json={"language": "ru"}))
    assert response.status_code == 200, response.text
    assert [(r["who"], r["action"], r["target"]) for r in records] == [(email, "me.language", email)]


def test_a_copy_refuses_a_save(client, mongo_conn):
    put_mark(mongo_conn)
    before = whole_store(mongo_conn)
    response = client.put(ROUTE, json={"language": "ru"})
    assert _answer(response) == (409, {"detail": REFUSAL, "code": "is_copy"})
    assert whole_store(mongo_conn) == before


# what fills each {name} of a GET route; "later" is the seed's income, "t1" the expense that gets a ruling below
IDS = {
    "/api/salaries/{transaction_id}": {"transaction_id": "later"},
    "/api/salaries/{transaction_id}/preview": {"transaction_id": "later"},
    "/api/transactions/{transaction_id}/history": {"transaction_id": "t1"},
}
QUERIES = {"/api/salaries/{transaction_id}/preview": SALARY_MONTH}


def _get_answers(client) -> dict:
    """{path of the route: its answer} for every GET route under /api that the app has."""
    paths = sorted(
        route.path for route in client.app.routes
        if isinstance(route, APIRoute) and "GET" in route.methods and route.path.startswith("/api/"))
    assert {path for path in paths if "{" in path} == set(IDS), "a GET route with an id needs a value in IDS"
    answers = {}
    for path in paths:
        url = re.sub(r"\{([^}]*)\}", lambda found: IDS[path][found[1]], path)
        answers[path] = _answer(client.get(url, params=QUERIES.get(path)))
    return answers


def test_the_get_routes_answer_the_same_with_a_language_stored(client):
    _a_ruling(client)
    before = _get_answers(client)
    assert {path: status for path, (status, _) in before.items() if status != 200} == {}
    assert client.put(ROUTE, json={"language": "ru"}).status_code == 200
    after = _get_answers(client)
    assert after["/api/meta"][1]["me"].pop("language") == "ru"
    assert before["/api/meta"][1]["me"].pop("language") is None
    assert after == before
