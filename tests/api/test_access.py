"""The role check on every route and the two routes about people (MF-57/T4, spec sections 2 and 4). Made-up people only."""

import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.responses import Response
from starlette.routing import Route

from moneyflow.api import web
from moneyflow.api.access import LOWEST
from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from moneyflow.storage import access as stored_access
from moneyflow.storage import store
from tests.api.test_gate import PAGE, dist  # noqa: F401  (a fixture)
from tests.api.test_who import OWNER, SECOND, WRITES, Person, _seed, bank_job  # noqa: F401  (an autouse fixture)
from tests.copy_helpers import REFUSAL, put_mark, whole_store
from tests.services.test_screens import TODAY
from tests.storage.test_access import document, plant, raw, records

THIRD = "third@example.com"
OFF, OFF_TOO = "off@example.com", "also-off@example.com"
LISTED = (OWNER, SECOND, THIRD)
OWNER_ROUTES = {("GET", "/api/people"), ("PUT", "/api/people/{email}")}
OWNERS_ONLY = {"detail": "only an owner can do this", "code": "owners_only"}
CLOSED = {"detail": "no access", "code": "no_access", "reason": "closed"}
WAITING = {"detail": "no access", "code": "no_access", "reason": "waiting", "email": SECOND}
NO_SUCH = {"detail": "no such person", "code": "no_such_person"}
LAST_OWNER = {"detail": "at least one owner must stay", "code": "last_owner"}
NO_PEOPLE_HERE = {"detail": "no people here", "code": "no_people_here"}
DOWN = "mongodb://nobody:hunter2@127.0.0.1:1/nowhere?serverSelectionTimeoutMS=200"


class Listed(Person):
    def __init__(self, email, people=LISTED):
        super().__init__(email)
        self.people = people


def _app(url, gate):
    return TestClient(create_app(url, today=lambda: TODAY, gate=gate), base_url="http://127.0.0.1")


def _roles(conn, *people):
    """The stored roles are exactly these; none at all means no document."""
    conn.db.build_state.delete_one({"_id": "access"})
    if people:
        plant(conn, *people)


@pytest.fixture
def client_of(mongo_db_url, mongo_conn):
    _seed(mongo_conn)
    _roles(mongo_conn)

    def build(email, people=LISTED):
        return _app(mongo_db_url, Listed(email, people))

    return build


def _api_routes(app):
    """{(method, path)} at and under /api; what is no FastAPI route gets its class for a method, so LOWEST has no match."""
    found = set()
    for route in app.routes:
        if route.path == "/api" or route.path.startswith("/api/"):
            methods = route.methods if isinstance(route, APIRoute) else [type(route).__name__]
            found |= {(method, route.path) for method in methods}
    return found


def _walk(client):
    """Every /api/ route, and the two about people, with a broken body and a bad query: {route: answer}."""
    answers = {}
    for method, path in sorted(_api_routes(client.app) | OWNER_ROUTES):
        body = None if method == "GET" else b"{broken"
        url = re.sub(r"\{[^}]*\}", "x", path)
        answers[method, path] = client.request(method, url, params={"currency": "EUR"}, content=body)
    return answers


def _answer(response):
    return response.status_code, response.json()


# ---------------------------------------------------------------- 1: the walk


def test_every_api_route_has_its_lowest_role_in_the_table(client_of):
    routes = _api_routes(client_of(OWNER).app)
    assert routes == set(LOWEST)
    assert {route for route, role in LOWEST.items() if role == "owner"} == OWNER_ROUTES
    assert set(LOWEST.values()) == {"editor", "owner"}


def test_a_route_that_is_not_in_the_table_is_refused_even_to_the_owner(client_of, tmp_path, monkeypatch):
    monkeypatch.setenv("MONEYFLOW_WEB_DIST", str(tmp_path))  # no page, so its catch-all does not hide the new route
    client = client_of(OWNER)
    client.app.get("/api/extra")(lambda: {"ran": True})
    assert _answer(client.get("/api/extra")) == (403, OWNERS_ONLY)


ELSE_UNDER_API = {
    "mount": lambda app: app.mount("/api", Response()),
    "plain-route": lambda app: app.routes.append(Route("/api/plan", Response(), methods=["PUT"])),
    "websocket": lambda app: app.websocket("/api/socket")(lambda websocket: None),
    "exactly-api": lambda app: app.get("/api")(lambda: None),
}


@pytest.mark.parametrize("kind", ELSE_UNDER_API)
def test_the_walk_sees_anything_else_under_api(client_of, kind):
    app = client_of(OWNER).app
    ELSE_UNDER_API[kind](app)
    assert _api_routes(app) != set(LOWEST)


# ---------------------------------------------------------------- 2: who is refused


def test_an_editor_is_refused_on_the_owner_routes_and_on_no_other(client_of, mongo_conn):
    client = client_of(SECOND)
    _roles(mongo_conn, (OWNER, "owner"), (SECOND, "editor"))
    answers = _walk(client)
    assert {route for route, r in answers.items() if r.status_code == 403} == OWNER_ROUTES
    assert [_answer(answers[route]) for route in sorted(OWNER_ROUTES)] == [(403, OWNERS_ONLY)] * 2


NO_ROLE = {"waiting": ((), WAITING), "closed": (((SECOND, "closed"),), CLOSED)}


@pytest.mark.parametrize("case", NO_ROLE)
def test_a_person_without_a_role_is_refused_on_every_route(client_of, mongo_conn, case):
    stored, body = NO_ROLE[case]
    client = client_of(SECOND)
    _roles(mongo_conn, (OWNER, "owner"), *stored)
    before = whole_store(mongo_conn)
    answers = {route: _answer(r) for route, r in _walk(client).items()}
    assert answers == dict.fromkeys(answers, (403, body))
    assert whole_store(mongo_conn) == before


@pytest.mark.parametrize("case", NO_ROLE)
@pytest.mark.parametrize("route", WRITES, ids=lambda route: " ".join(route))
def test_a_good_write_of_a_person_without_a_role_changes_nothing(client_of, mongo_conn, route, case):
    stored, body = NO_ROLE[case]
    prepare, send, _, _ = WRITES[route]
    made = prepare(client_of(OWNER))
    _roles(mongo_conn, (OWNER, "owner"), *stored)
    before = whole_store(mongo_conn)
    response = send(client_of(SECOND), made)
    assert (response.status_code, response.content and response.json()) == (403, body)
    assert whole_store(mongo_conn) == before


# ---------------------------------------------------------------- 3: the first owner


def test_the_first_on_the_list_is_the_owner_with_nothing_stored(client_of, mongo_conn):
    owner, second = client_of(OWNER), client_of(SECOND)
    assert raw(mongo_conn) is None
    assert owner.get("/api/people").status_code == 200
    assert _answer(second.get("/api/cycle")) == (403, WAITING)
    assert raw(mongo_conn) is None


def test_an_editor_first_on_the_list_is_not_an_owner(client_of, mongo_conn):
    client = client_of(OWNER)
    _roles(mongo_conn, (OWNER, "editor"))
    assert _answer(client.get("/api/people")) == (403, OWNERS_ONLY)
    assert client.get("/api/meta").json()["me"] == {"email": OWNER, "role": "editor", "people": False, "language": None}


# ---------------------------------------------------------------- 4: close and open again


def test_a_closed_person_is_refused_on_the_next_request_and_let_in_when_opened_again(client_of):
    owner, second = client_of(OWNER), client_of(SECOND)
    assert owner.put(f"/api/people/{SECOND}", json={"role": "editor"}).status_code == 200
    assert second.get("/api/cycle").status_code == 200
    assert owner.put(f"/api/people/{SECOND}", json={"role": "closed"}).status_code == 200
    assert _answer(second.get("/api/cycle")) == (403, CLOSED)
    assert owner.put(f"/api/people/{SECOND}", json={"role": "editor"}).status_code == 200
    assert second.get("/api/cycle").status_code == 200


# ---------------------------------------------------------------- 5: the people


def _person(email, role, *, listed=True, you=False):
    return {"email": email, "role": role, "listed": listed, "you": you}


def test_people_are_the_list_in_its_order_then_the_stored_ones_off_it(client_of, mongo_conn):
    client = client_of(SECOND)
    _roles(mongo_conn, (OFF, "editor"), (OFF_TOO, "closed"), (SECOND, "owner"), (OWNER, "closed"))
    assert _answer(client.get("/api/people")) == (200, [
        _person(OWNER, "closed"), _person(SECOND, "owner", you=True), _person(THIRD, "waiting"),
        _person(OFF, "editor", listed=False), _person(OFF_TOO, "closed", listed=False)])


def test_the_first_owner_with_nothing_stored_is_listed_as_owner(client_of):
    assert _answer(client_of(OWNER).get("/api/people")) == (200, [
        _person(OWNER, "owner", you=True), _person(SECOND, "waiting"), _person(THIRD, "waiting")])


# ---------------------------------------------------------------- 6: a change


@pytest.mark.parametrize("email, listed", [(SECOND, True), (OFF, False)], ids=["on-the-list", "stored-off-the-list"])
def test_a_change_answers_the_person_and_records_who_made_it(client_of, mongo_conn, email, listed):
    client = client_of(OWNER)
    _roles(mongo_conn, (OWNER, "owner"), (email, "editor"))
    response = client.put(f"/api/people/{email}", json={"role": "closed"})
    assert _answer(response) == (200, _person(email, "closed", listed=listed))
    assert raw(mongo_conn) == document((OWNER, "owner"), (email, "closed"))
    assert records(mongo_conn) == [(OWNER, "access.role", email, "editor", "closed")]


@pytest.mark.parametrize("content", [
    b"{broken", b"", b"null", b"[]", b"{}", b'{"role": "admin"}', b'{"role": "waiting"}', b'{"role": 1}',
    b'{"role": ["owner"]}',
], ids=["not-json", "empty", "null", "a-list", "no-role", "unknown", "waiting", "a-number", "a-list-role"])
def test_another_body_is_400_and_changes_nothing(client_of, mongo_conn, content):
    client = client_of(OWNER)
    before = whole_store(mongo_conn)
    assert client.put(f"/api/people/{SECOND}", content=content).status_code == 400
    assert whole_store(mongo_conn) == before


@pytest.mark.parametrize("email", ["stranger@example.com", "not-an-address"])
def test_an_address_neither_listed_nor_stored_is_404(client_of, mongo_conn, email):
    client = client_of(OWNER)
    before = whole_store(mongo_conn)
    assert _answer(client.put(f"/api/people/{email}", json={"role": "editor"})) == (404, NO_SUCH)
    assert whole_store(mongo_conn) == before


def test_the_last_owner_cannot_lower_themselves(client_of, mongo_conn):
    client = client_of(OWNER)
    before = whole_store(mongo_conn)
    assert _answer(client.put(f"/api/people/{OWNER}", json={"role": "editor"})) == (409, LAST_OWNER)
    assert whole_store(mongo_conn) == before


def test_a_change_on_a_copy_is_409(client_of, mongo_conn):
    client = client_of(OWNER)
    put_mark(mongo_conn)
    before = whole_store(mongo_conn)
    assert _answer(client.put(f"/api/people/{SECOND}", json={"role": "editor"})) == (409, {"detail": REFUSAL, "code": "is_copy"})
    assert whole_store(mongo_conn) == before


def test_an_owner_lowers_themselves_while_another_stays(client_of, mongo_conn):
    client = client_of(OWNER)
    _roles(mongo_conn, (OWNER, "owner"), (SECOND, "owner"))
    response = client.put(f"/api/people/{OWNER}", json={"role": "editor"})
    assert _answer(response) == (200, _person(OWNER, "editor", you=True))
    assert _answer(client.get("/api/people")) == (403, OWNERS_ONLY)
    assert store.load_access(mongo_conn) == {OWNER: "editor", SECOND: "owner"}


def test_an_owner_closed_after_the_check_cannot_write(client_of, mongo_conn, monkeypatch):
    client = client_of(OWNER)
    _roles(mongo_conn, (OWNER, "owner"), (SECOND, "owner"))
    read_body = web._json_body

    async def closed_meanwhile(request):
        _roles(mongo_conn, (OWNER, "closed"), (SECOND, "owner"))
        return await read_body(request)

    monkeypatch.setattr(web, "_json_body", closed_meanwhile)
    response = client.put(f"/api/people/{OWNER}", json={"role": "owner"})
    assert _answer(response) == (403, OWNERS_ONLY)
    assert raw(mongo_conn) == document((OWNER, "closed"), (SECOND, "owner"))
    assert records(mongo_conn) == []


def test_a_listed_entry_that_is_not_an_address_is_400(client_of, mongo_conn):
    client = client_of(OWNER, (OWNER, "karina"))
    before = whole_store(mongo_conn)
    response = client.put("/api/people/karina", json={"role": "editor"})
    assert _answer(response) == (400, {"detail": "not an email address", "code": "bad_address"})
    assert whole_store(mongo_conn) == before


# ---------------------------------------------------------------- 7: me


@pytest.mark.parametrize("email, role, people", [(OWNER, "owner", True), (SECOND, "editor", False)],
                         ids=["owner", "editor"])
def test_meta_says_who_i_am(client_of, mongo_conn, email, role, people):
    client = client_of(email)
    _roles(mongo_conn, (OWNER, "owner"), (SECOND, "editor"))
    assert client.get("/api/meta").json()["me"] == {"email": email, "role": role, "people": people, "language": None}


def test_local_mode_has_one_owner_reads_no_role_and_has_no_people(mongo_db_url, mongo_conn, monkeypatch):
    _seed(mongo_conn)
    _roles(mongo_conn)
    read = []

    def load_access(*args, **kwargs):
        read.append(1)
        return {}

    monkeypatch.setattr(store, "load_access", load_access)
    monkeypatch.setattr(stored_access, "load_access", load_access)
    client = _app(mongo_db_url, Local())
    assert client.get("/api/meta").json().get("me") == {"email": "local", "role": "owner", "people": False, "language": None}
    assert _answer(client.get("/api/people")) == (404, NO_PEOPLE_HERE)
    assert _answer(client.put(f"/api/people/{OWNER}", json={"role": "editor"})) == (404, NO_PEOPLE_HERE)
    assert read == []


# ---------------------------------------------------------------- 9: the database is down


def test_the_role_cannot_be_read_while_the_database_is_down():
    client = _app(DOWN, Listed(OWNER))
    # a body that the route itself refuses without the database: only the role check reads it
    response = client.put("/api/plan/due-day", content=b"{broken")
    assert _answer(response) == (503, {"detail": "store unavailable", "code": "store_unavailable"})


# ---------------------------------------------------------------- 10: the page


def test_the_page_and_the_assets_answer_a_person_without_a_role(dist, client_of, mongo_conn, monkeypatch):  # noqa: F811
    client = client_of(SECOND)
    assert client.get("/api/meta").status_code == 403  # the person has no role
    read = []
    monkeypatch.setattr(store, "load_access", lambda *args, **kwargs: read.append(1) or {})
    assert [(r.status_code, r.text) for r in map(client.get, ("/", "/people", "/assets/a.js"))] == [
        (200, PAGE), (200, PAGE), (200, "//")]
    assert read == []
