"""Every write route leaves one `changes` document with the person the gate named. Synthetic data only.

Seed: January 2026 is the open cycle and today is 2026-01-31; cash holds 1000.00, Alice owes 500.00, t1 is an
unruled card expense.
"""

import dataclasses
import time
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from moneyflow.adapters import cloud_run, rates
from moneyflow.api.web import create_app
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import TODAY, account, attribute_ruling, debt_account, owner, tx
from tests.services.test_bank_import import Pages
from tests.store_rows import insert_row

OWNER = "owner@example.com"
SECOND = "second@example.com"


class Person:
    people = (OWNER, SECOND)

    def __init__(self, email):
        self.email = email

    def who(self, headers):
        return self.email

    def host_ok(self, host):
        return True


def _client(url, email=OWNER):
    return TestClient(create_app(url, today=lambda: TODAY, gate=Person(email)), base_url="http://127.0.0.1")


def _seed(conn):
    cash = dataclasses.replace(
        account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=Decimal("1000.00"))
    salary = tx("salary", account_id="inc", direction="income", amount="500.00", day=5, hour=9)
    store.replace_imported(
        conn,
        owners=(owner(counterparty_strings=("orig",)), owner("p", budget=False, counterparty_strings=("partner",))),
        accounts=(
            account("acc1"), account("inc", role="income"), cash, debt_account("alice", "Alice", "500.00"),
            dataclasses.replace(account("bob"), owner="p")),
        transactions=(
            salary, tx("t1", day=10), tx("later", account_id="inc", direction="income", day=20, hour=9),
            tx("bob-first", account_id="bob", day=2), tx("bob-last", account_id="bob", day=30)),
        rules=(),
        rulings=(dataclasses.replace(attribute_ruling("salary", "2026-01"), created_by="import"),),
        categories=("Debts", "Food", "Hobby", "Misc"), fx_rates=(), category_colours={})
    for category, name in (("Food", "Cafe"), ("Misc", "Games")):
        conn.db.subcategories.insert_one(
            {"_id": f"{category}|{name}", "category": category, "name": name, "created_at": datetime(2026, 1, 1)})
    insert_row(conn, "plan_lines", {
        "id": "2026-01|Food|Cafe|UAH", "budget_month": "2026-01", "category": "Food", "subcategory": "Cafe",
        "currency": "UAH", "amount": Decimal("100.00"), "source": "app", "handed_over": False})
    # stored here, with no record, so a write leaves only its own
    conn.db.build_state.insert_one(
        {"_id": "access", "people": [{"email": OWNER, "role": "owner"}, {"email": SECOND, "role": "editor"}]})
    rebuild(conn, today=TODAY)
    _hold(conn, tx("held-1", account_id="acc1", amount="250.00", day=15, description="to partner"))
    _changed(conn, tx("gone-1", account_id="acc1", amount="80.00", day=14, description="to partner"))


def _hold(conn, row):
    """A transfer to the other person that a load left out: their card has no income for it."""
    store.take_bank_load(conn, run="r-seed", now=datetime(2026, 1, 30))
    counts = {"added": 0, "changed": 0, "balances_ok": True, "differences": 0}
    store.step_bank_load(conn, "r-seed", {"state": "done", "held": ((row, "no_second_side"),), **counts})


def _changed(conn, row):
    """An answer that a load took back, for a person to press OK on."""
    stored = store.to_document("transactions", dataclasses.asdict(row)).document
    conn.db.build_state.update_one(
        {"_id": "bank_load"}, {"$set": {"answers_changed": [{"row": stored, "category": "Food", "subcategory": None}]}})


@pytest.fixture(autouse=True)
def bank_job(monkeypatch):
    """The app can start a load, and Google and the rate pages are fakes."""
    monkeypatch.setattr(rates, "fetch_url", Pages())
    monkeypatch.setenv("MONEYFLOW_BANK_JOB", "projects/made-up/locations/made-up/jobs/moneyflow-bank")
    monkeypatch.setattr(cloud_run, "run_job", lambda job: None)


@pytest.fixture
def client(mongo_db_url, mongo_conn):
    _seed(mongo_conn)
    return _client(mongo_db_url)


@pytest.fixture
def far_time_zone(monkeypatch):
    """The process in UTC+14, half a day from Kyiv."""
    monkeypatch.setenv("TZ", "Pacific/Kiritimati")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _assert_stored_now(document):
    """The clock of the stored `time` and `created_at` is the clock of the process zone, within 2 minutes."""
    now = datetime.now()
    assert abs(document["created_at"] - now) < timedelta(minutes=2), (document["created_at"], now)
    clock = datetime.combine(now.date(), document["time"].time())
    assert abs(clock - now) < timedelta(minutes=2), (document["time"], now)


def test_the_time_of_a_transfer_is_the_process_time_zone(client, mongo_conn, far_time_zone):
    made = _ok(client.post("/api/transfers", json=TRANSFER)).json()

    _assert_stored_now(mongo_conn.db.transfers.find_one({"_id": made["id"]}))


def test_the_time_of_a_cash_edit_is_the_process_time_zone(client, mongo_conn, far_time_zone):
    made = _ok(client.post("/api/cash-edits", json=CASH_EDIT)).json()

    _assert_stored_now(mongo_conn.db.cash_edits.find_one({"_id": made["id"]}))


def _ok(response):
    assert response.status_code in (200, 201, 202, 204), response.text
    return response


def _new_records(conn, call):
    """What `call` returned and the `changes` documents it added."""
    before = [d["_id"] for d in conn.db.changes.find()]
    made = call()
    return made, list(conn.db.changes.find({"_id": {"$nin": before}}))


TX = "/api/transactions/t1/category"
MARK = "/api/transactions/t1/not-counted"
TRANSFER = {"date": "2026-01-20", "from_account": "alice", "to_account": "cash", "amount": "200.00", "note": None}
CASH_EDIT = {"counted": "700.00", "expected": "1000.00", "kind": "correction"}
KEY = {"month": "2026-01", "category": "Food", "subcategory": "Cafe"}
SALARY = "/api/salaries/later/month"
SALARY_MONTH = {"month": "2026-02", "start": "2026-01-20"}
HELD = "/api/bank-load/held/held-1"


def _nothing(client):
    return None


def _a_ruling(client):
    _ok(client.put(TX, json={"category": "Misc", "subcategory": None}))


def _a_mark(client):
    _ok(client.put(MARK, json={"note": "mine"}))


def _a_transfer(client):
    return _ok(client.post("/api/transfers", json=TRANSFER)).json()["id"]


def _a_cash_edit(client):
    return _ok(client.post("/api/cash-edits", json=CASH_EDIT)).json()["id"]


def _a_month(client):
    _ok(client.put(SALARY, json=SALARY_MONTH))


def _fixed(target):
    return lambda made, response: target


def _run_of_the_answer(made, response):
    return response.json()["run"]


def _id_of_the_answer(made, response):
    return response.json()["id"]


def _id_made(made, response):
    return made


SEEN = "/api/bank-load/answers-changed/gone-1/seen"


# (method, route): (what must be there first, the request, the action, the target)
WRITES = {
    ("PUT", "/api/me/language"): (
        _nothing, lambda c, i: c.put("/api/me/language", json={"language": "ru"}),
        "me.language", _fixed(OWNER)),
    ("PUT", "/api/people/{email}"): (
        _nothing, lambda c, i: c.put(f"/api/people/{SECOND}", json={"role": "closed"}),
        "access.role", _fixed(SECOND)),
    ("PUT", "/api/salaries/{transaction_id}/month"): (
        _nothing, lambda c, i: c.put(SALARY, json=SALARY_MONTH),
        "transaction.month", _fixed("later")),
    ("DELETE", "/api/salaries/{transaction_id}/month"): (
        _a_month, lambda c, i: c.delete(SALARY),
        "transaction.month", _fixed("later")),
    ("PUT", "/api/categories/{name}/colour"): (
        _nothing, lambda c, i: c.put("/api/categories/Food/colour", json={"colour": "#aabbcc"}),
        "category.colour", _fixed("Food")),
    ("PUT", "/api/plan"): (
        _nothing, lambda c, i: c.put("/api/plan", json={**KEY, "currency": "UAH", "amount": "250.00"}),
        "plan.amount", _fixed("2026-01|Food|Cafe|UAH")),
    ("PUT", "/api/plan/due-day"): (
        _nothing, lambda c, i: c.put("/api/plan/due-day", json={**KEY, "due_day": 9, "forward": False}),
        "plan.due_day", _fixed("2026-01|Food|Cafe")),
    ("PUT", "/api/plan/closed"): (
        _nothing, lambda c, i: c.put("/api/plan/closed", json={**KEY, "closed": True}),
        "plan.closed", _fixed("2026-01|Food|Cafe")),
    ("POST", "/api/categories"): (
        _nothing, lambda c, i: c.post("/api/categories", json={"name": "Travel"}),
        "category.add", _fixed("Travel")),
    ("PATCH", "/api/categories/{name}"): (
        _nothing, lambda c, i: c.patch("/api/categories/Hobby", json={"name": "Sport"}),
        "category.rename", _fixed("Hobby")),
    ("DELETE", "/api/categories/{name}"): (
        _nothing, lambda c, i: c.delete("/api/categories/Hobby"),
        "category.remove", _fixed("Hobby")),
    ("POST", "/api/categories/{name}/subcategories"): (
        _nothing, lambda c, i: c.post("/api/categories/Food/subcategories", json={"name": "Bakery"}),
        "subcategory.add", _fixed("Food|Bakery")),
    ("PATCH", "/api/categories/{name}/subcategories/{sub}"): (
        _nothing, lambda c, i: c.patch("/api/categories/Food/subcategories/Cafe", json={"name": "Coffee"}),
        "subcategory.rename", _fixed("Food|Cafe")),
    ("DELETE", "/api/categories/{name}/subcategories/{sub}"): (
        _nothing, lambda c, i: c.delete("/api/categories/Misc/subcategories/Games"),
        "subcategory.remove", _fixed("Misc|Games")),
    ("PUT", "/api/transactions/{transaction_id}/category"): (
        _nothing, lambda c, i: c.put(TX, json={"category": "Misc", "subcategory": None}),
        "transaction.category", _fixed("t1")),
    ("DELETE", "/api/transactions/{transaction_id}/category"): (
        _a_ruling, lambda c, i: c.delete(TX),
        "transaction.category", _fixed("t1")),
    ("PUT", "/api/transactions/{transaction_id}/not-counted"): (
        _nothing, lambda c, i: c.put(MARK, json={"note": "mine"}),
        "transaction.not_counted", _fixed("t1")),
    ("DELETE", "/api/transactions/{transaction_id}/not-counted"): (
        _a_mark, lambda c, i: c.delete(MARK),
        "transaction.not_counted", _fixed("t1")),
    ("POST", "/api/bank-load"): (
        _nothing, lambda c, i: c.post("/api/bank-load"),
        "bank.load", _run_of_the_answer),
    ("POST", "/api/bank-load/held/{transaction_id}/spending"): (
        _nothing, lambda c, i: c.post(f"{HELD}/spending", json={"category": "Misc", "subcategory": None}),
        "bank.held", _fixed("held-1")),
    ("POST", "/api/bank-load/answers-changed/{transaction_id}/seen"): (
        _nothing, lambda c, i: c.post(SEEN),
        "bank.seen", _fixed("gone-1")),
    ("POST", "/api/bank-load/held/{transaction_id}/not-counted"): (
        _nothing, lambda c, i: c.post(f"{HELD}/not-counted", json={"note": "mine"}),
        "bank.held", _fixed("held-1")),
    ("POST", "/api/transfers"): (
        _nothing, lambda c, i: c.post("/api/transfers", json=TRANSFER),
        "transfer.add", _id_of_the_answer),
    ("DELETE", "/api/transfers/{transfer_id}"): (
        _a_transfer, lambda c, i: c.delete(f"/api/transfers/{i}"),
        "transfer.remove", _id_made),
    ("POST", "/api/cash-edits"): (
        _nothing, lambda c, i: c.post("/api/cash-edits", json=CASH_EDIT),
        "cash_edit.add", _id_of_the_answer),
    ("DELETE", "/api/cash-edits/{edit_id}"): (
        _a_cash_edit, lambda c, i: c.delete(f"/api/cash-edits/{i}"),
        "cash_edit.remove", _id_made),
}


def test_the_table_has_every_write_route(mongo_db_url):
    routes = {
        (method, route.path) for route in _client(mongo_db_url).app.routes
        for method in getattr(route, "methods", None) or () if method not in ("GET", "HEAD", "OPTIONS")
    }
    assert routes == set(WRITES)


@pytest.mark.parametrize("route", WRITES, ids=lambda route: " ".join(route))
def test_a_write_route_leaves_one_record_with_the_person(client, mongo_conn, route):
    prepare, send, action, target = WRITES[route]
    made = prepare(client)
    response, records = _new_records(mongo_conn, lambda: _ok(send(client, made)))
    assert [(r["who"], r["action"], r["target"]) for r in records] == [(OWNER, action, target(made, response))]


def test_each_of_two_people_gets_their_own_record(client, mongo_conn, mongo_db_url):
    second = _client(mongo_db_url, SECOND)
    _ok(client.put("/api/categories/Food/colour", json={"colour": "#aabbcc"}))
    _ok(second.put("/api/categories/Misc/colour", json={"colour": "#aabbcc"}))
    _ok(client.put("/api/categories/Hobby/colour", json={"colour": "#aabbcc"}))
    assert [(r["target"], r["who"]) for r in mongo_conn.db.changes.find().sort("_id", 1)] == [
        ("Food", OWNER), ("Misc", SECOND), ("Hobby", OWNER)]


REFUSED = {
    "400 a bad colour": (400, lambda c: c.put("/api/categories/Food/colour", json={"colour": "red"})),
    "404 no such category": (404, lambda c: c.put("/api/categories/Nope/colour", json={"colour": "#aabbcc"})),
    "400 no plan line": (400, lambda c: c.put(
        "/api/plan/closed", json={**KEY, "subcategory": "Nope", "closed": True})),
    "409 name taken": (409, lambda c: c.post("/api/categories", json={"name": "Food"})),
    "404 no app ruling": (404, lambda c: c.delete(TX)),
    "404 nothing to count again": (404, lambda c: c.delete(MARK)),
    "409 an income with a month": (409, lambda c: c.put("/api/transactions/salary/not-counted", json={"note": "mine"})),
    "404 no such transfer": (404, lambda c: c.delete("/api/transfers/nope")),
    "404 no such cash edit": (404, lambda c: c.delete("/api/cash-edits/nope")),
    "409 stale cash": (409, lambda c: c.post("/api/cash-edits", json={**CASH_EDIT, "expected": "5.00"})),
}


@pytest.mark.parametrize("case", REFUSED)
def test_a_refused_call_leaves_no_record(client, mongo_conn, case):
    status, send = REFUSED[case]
    response, records = _new_records(mongo_conn, lambda: send(client))
    assert (response.status_code, records) == (status, [])


def test_an_editor_may_press_ok_on_a_changed_answer(client, mongo_conn, mongo_db_url):
    response = _client(mongo_db_url, SECOND).post(SEEN)
    assert response.status_code == 200, response.text
    assert mongo_conn.db.changes.count_documents({"who": SECOND, "action": "bank.seen"}) == 1


def test_history_returns_who(client):
    _a_ruling(client)
    history = _ok(client.get("/api/transactions/t1/history")).json()
    assert [entry["who"] for entry in history] == [OWNER]


def test_history_returns_null_for_a_change_stored_without_a_person(client, mongo_conn):
    mongo_conn.db.ruling_changes.insert_one({
        "_id": 1, "seq": 1, "transaction_id": "t1", "old": None, "new": None, "source": "app",
        "created_at": datetime(2026, 1, 1)})
    history = _ok(client.get("/api/transactions/t1/history")).json()
    assert [entry["who"] for entry in history] == [None]


def test_without_a_person_the_store_writes_command_line(mongo_db_url, mongo_conn):
    _seed(mongo_conn)
    with store.connect(mongo_db_url) as conn:
        store.set_category_colour(conn, "Food", "#aabbcc")
    assert [r["who"] for r in mongo_conn.db.changes.find()] == ["command line"]
