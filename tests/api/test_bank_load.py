"""`GET` and `POST /api/bank-load` (MF-54/T3). Google is a fake and urllib is blocked. Every value is made up."""

import dataclasses
import json
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from moneyflow.adapters import cloud_run, rates
from moneyflow.api.web import create_app
from moneyflow.core.model import BuildRefused
from moneyflow.services import bank_load_state
from moneyflow.services.bank_import import Options, import_rows
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.api.test_who import OWNER, Person, _client
from tests.bank_load_fakes import (
    ANNA_TOKEN, BOB, CARD, FOP, START, FakeBank, FakeClock, item, run_load, seed, stored,
)
from tests.copy_helpers import whole_store
from tests.core._builders import account, owner, tx
from tests.services.test_bank_import import Pages
from tests.services.test_bank_load import ago, its_income, lonely_transfer
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build
from tests.store_rows import insert_row

JOB = "projects/made-up-project/locations/made-up-region/jobs/moneyflow-bank"
URL = "/api/bank-load"
MINUTE = timedelta(minutes=1)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)


class Jobs:
    """The fake `run_job`: the names it was asked to run, and what it raises."""

    def __init__(self) -> None:
        self.asked, self.error = [], None

    def __call__(self, job: str) -> None:
        self.asked.append(job)
        if self.error:
            raise self.error


@pytest.fixture(autouse=True)
def jobs(monkeypatch):
    fake = Jobs()
    monkeypatch.setattr(cloud_run, "run_job", fake)
    monkeypatch.setenv("MONEYFLOW_BANK_JOB", JOB)
    return fake


@pytest.fixture
def conn(mongo_conn):
    store.replace_imported(
        mongo_conn, owners=(dataclasses.replace(owner(), display="Anna"),),
        accounts=(dataclasses.replace(account("acc-blue"), name="Blue card", token_env="TOKEN_ANNA"),),
        transactions=(), rules=(), rulings=(), categories=("Misc",), fx_rates=(), category_colours={})
    return mongo_conn


@pytest.fixture
def client(conn, mongo_db_url):
    return _client(mongo_db_url)


def moment() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def naive(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=None)


def text(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def plant(conn, state: str, **over) -> None:
    """The document as it is stored, alive for two more minutes; times are given in UTC."""
    now = moment()
    fields = {
        "_id": "bank_load", "run": "r-1", "state": state, "by": "schedule", "started_at": now - MINUTE,
        "ended_at": None, "alive_until": now + 2 * MINUTE, "doing": None, "step": None, "steps": None,
        "share": None, "grew": False, "left": None, "error": None, "error_token": None, "added": None,
        "changed": None, "balances_ok": None, "differences": None, "last_ok_at": None, "marks": [], "held": [],
        **over,
    }
    conn.db.build_state.insert_one(
        {name: naive(v) if isinstance(v, datetime) else v for name, v in fields.items()})


def held_row() -> dict:
    row = tx("held-1", account_id="acc-blue", amount="250.00", day=9, description="made-up words")
    return {"row": store.to_document("transactions", dataclasses.asdict(row)).document, "reason": "no_second_side"}


def document(conn) -> dict | None:
    return conn.db.build_state.find_one({"_id": "bank_load"})


def body(state: str, **over) -> dict:
    return {
        "can_load": True, "state": state, "run": "r-1", "by": "schedule", "started_at": None, "ended_at": None,
        "last_ok_at": None, "progress": None, "result": None, "error": None, "held": [], "answers_changed": [], **over,
    }


def read(client) -> dict:
    response = client.get(URL)
    assert response.status_code == 200, response.text
    return response.json()


def records(conn) -> list[tuple]:
    return [(r["who"], r["action"], r["target"]) for r in conn.db.changes.find()]


# ---------------------------------------------------------------- GET


def test_before_the_first_load_the_state_is_never(client):
    assert read(client) == body("never", run=None, by=None)


def test_a_starting_run_has_no_steps_yet(client, conn):
    started = moment() - MINUTE
    plant(conn, "starting", by="button", started_at=started)
    progress = {"step": None, "steps": None, "share": 0, "doing": None, "grew": False, "minutes_left": None}
    assert read(client) == body("starting", by="button", started_at=text(started), progress=progress)


def test_a_going_run_as_in_the_example_of_the_spec(client, conn):
    started = moment() - MINUTE
    last = started - timedelta(days=1)
    plant(conn, "going", started_at=started, last_ok_at=last, doing="statement", step=3, steps=8, share=0.44,
          grew=True, left=4, held=[held_row()])
    day = held_row()["row"]["date"]
    assert read(client) == body(
        "going", started_at=text(started), last_ok_at=text(last),
        progress={"step": 3, "steps": 8, "share": 0.44, "doing": "statement", "grew": True, "minutes_left": 5},
        held=[{
            "day": str(day)[:10], "amount": "250.00", "currency": "UAH", "account": "Blue card",
            "reason": "no_second_side", "id": "held-1", "description": "made-up words", "comment": "",
        }])


def test_a_run_the_job_has_just_taken_has_no_plan_yet(client, conn):
    plant(conn, "going")
    assert read(client)["progress"] == {
        "step": None, "steps": None, "share": 0, "doing": None, "grew": False, "minutes_left": None}


def test_a_done_run_gives_its_counts(client, conn):
    started, ended = moment() - 3 * MINUTE, moment() - MINUTE
    plant(conn, "done", started_at=started, ended_at=ended, last_ok_at=ended, added=6, changed=1, balances_ok=True,
          differences=0, step=8, steps=8, share=1.0, left=0)
    assert read(client) == body(
        "done", started_at=text(started), ended_at=text(ended), last_ok_at=text(ended),
        result={"added": 6, "changed": 1, "balances_ok": True, "differences": 0})


@pytest.mark.parametrize(("code", "person"), [
    ("token_refused", "Anna"), ("bank_down", None), ("row_refused", None), ("database", None), ("other", None),
    ("not_started", None), ("stopped", None),
])
def test_a_failed_run_gives_its_code_and_the_person_only_of_a_refused_token(client, conn, code, person):
    started, ended = moment() - 3 * MINUTE, moment() - MINUTE
    plant(conn, "failed", started_at=started, ended_at=ended, error=code, error_token="TOKEN_ANNA")
    found = read(client)
    error = found.pop("error") or {}
    assert (error.get("code"), error.get("person")) == (code, person)
    expected = body("failed", started_at=text(started), ended_at=text(ended))
    del expected["error"]
    assert found == expected


@pytest.mark.parametrize("state", ["starting", "going"])
def test_a_dead_run_reads_as_stopped_and_nothing_is_written(client, conn, state):
    started = moment() - 10 * MINUTE
    plant(conn, state, started_at=started, alive_until=moment() - timedelta(seconds=1))
    before = whole_store(conn)
    found = read(client)
    error = found.pop("error") or {}
    assert (error.get("code"), error.get("person")) == ("stopped", None)
    expected = body("failed", started_at=text(started))
    del expected["error"]
    assert found == expected
    assert whole_store(conn) == before


@pytest.mark.parametrize(("job", "can"), [(None, False), ("", False), (JOB, True)], ids=["unset", "empty", "set"])
def test_can_load_says_whether_the_job_is_named(client, monkeypatch, job, can):
    if job is None:
        monkeypatch.delenv("MONEYFLOW_BANK_JOB")
    else:
        monkeypatch.setenv("MONEYFLOW_BANK_JOB", job)
    assert read(client) == body("never", run=None, by=None, can_load=can)


# ---------------------------------------------------------------- POST


def assert_started(response, conn, jobs) -> None:
    assert response.status_code == 202, response.text
    found, kept = response.json(), document(conn)
    assert kept is not None
    assert (found["state"], found["by"], found["run"], found["can_load"]) == ("starting", "button", kept["run"], True)
    assert kept["state"] == "starting"
    assert jobs.asked == [JOB]
    assert records(conn) == [(OWNER, "bank.load", kept["run"])]


def test_a_press_starts_the_job_and_leaves_a_record(client, conn, jobs):
    assert_started(client.post(URL), conn, jobs)


@pytest.mark.parametrize("state", ["starting", "going"])
def test_a_press_after_a_dead_run_starts_the_job(client, conn, jobs, state):
    plant(conn, state, alive_until=moment() - timedelta(seconds=1))
    assert_started(client.post(URL), conn, jobs)
    assert document(conn)["run"] != "r-1"


@pytest.mark.parametrize("state", ["starting", "going"])
def test_a_press_while_a_run_is_going_is_409(client, conn, jobs, state):
    plant(conn, state, share=0.0)
    before = whole_store(conn)
    response = client.post(URL)
    assert response.status_code == 409, response.text
    assert (response.json()["state"], response.json()["run"]) == (state, "r-1")
    assert jobs.asked == []
    assert whole_store(conn) == before


def test_a_job_google_refuses_is_503_and_keeps_the_record(client, conn, jobs, capsys):
    jobs.error = cloud_run.NotStarted(403)
    response = client.post(URL)
    assert response.status_code == 503, response.text
    found, kept = response.json(), document(conn)
    assert (found["state"], found["error"]["code"]) == ("failed", "not_started")
    assert (kept["state"], kept["error"], found["run"]) == ("failed", "not_started", kept["run"])
    assert kept["ended_at"] is not None
    assert jobs.asked == [JOB]
    assert records(conn) == [(OWNER, "bank.load", kept["run"])]
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    (line,) = [line for line in lines if line.get("code") == "not_started"]
    assert line["status"] == 403


def test_a_lost_answer_of_google_leaves_the_run_to_the_job(client, conn, jobs, capsys):
    """The job can still come: it takes the run of the button, and the record names the run that went."""
    jobs.error = cloud_run.NoAnswer()
    assert_started(client.post(URL), conn, jobs)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert [line["severity"] for line in lines if line.get("code") == "no_answer"] == ["WARNING"]
    found = store.take_bank_load(conn, run="r-job", now=moment())
    assert (found.by, found.run) == ("button", records(conn)[0][2])


def test_a_run_is_dead_at_the_exact_end_of_its_lease(conn):
    end = moment()
    plant(conn, "going", alive_until=end)
    assert bank_load_state.read(conn, now=end).state == "failed"
    assert bank_load_state.read(conn, now=end - timedelta(milliseconds=1)).state == "going"


@pytest.mark.parametrize("job", [None, ""], ids=["unset", "empty"])
def test_a_press_without_the_job_is_503_and_writes_nothing(client, conn, jobs, monkeypatch, job):
    if job is None:
        monkeypatch.delenv("MONEYFLOW_BANK_JOB")
    else:
        monkeypatch.setenv("MONEYFLOW_BANK_JOB", job)
    before = whole_store(conn)
    response = client.post(URL)
    assert response.status_code == 503, response.text
    assert response.json() == body("never", run=None, by=None, can_load=False)
    assert jobs.asked == []
    assert whole_store(conn) == before


# ---------------------------------------------------------------- the two buttons (MF-54/T8)

SPENDING = {"category": "food", "subcategory": "groceries"}
NOT_COUNTED = {"note": "made-up reason"}
BUTTONS = {"spending": SPENDING, "not-counted": NOT_COUNTED}
PRESSES = pytest.mark.parametrize("button", BUTTONS)
USD_CARD = "acc-anna-usd"


@pytest.fixture
def world(mongo_conn, monkeypatch):
    """The store of the bank fakes with a salary that opens 2026-02, and the rate pages faked."""
    monkeypatch.setattr(rates, "fetch_url", Pages())
    seed(mongo_conn)
    salary = dataclasses.replace(
        tx("salary-x", account_id=FOP, direction="income", amount="900.00", description="made-up pay"),
        date=datetime(2026, 2, 1).date(), time=datetime(2026, 2, 1, 9, 0))
    bank_save(mongo_conn, salary, Options(months={"salary-x": "2026-02"}))
    store.add_subcategory(mongo_conn, "food", "groceries")
    return mongo_conn


@pytest.fixture
def app(world, mongo_db_url):
    return TestClient(
        create_app(mongo_db_url, today=lambda: TODAY, gate=Person(OWNER)), base_url="http://127.0.0.1")


def bank_save(conn, row, options: Options) -> None:
    import_rows(conn, (row,), options, today=TODAY, fetch=Pages(), guard=lambda session: None)


def load(conn, *rows, account_id: str = CARD) -> None:
    """One real load; with no rows given it leaves `transfer-1` held with no second side."""
    bank = FakeBank(FakeClock())
    bank.accounts[ANNA_TOKEN].append(USD_CARD)
    bank.add(account_id, *(rows or (lonely_transfer(), item("card-1", ago(days=2)))))
    run_load(conn, bank)


def two_held(conn) -> None:
    load(conn, lonely_transfer(), lonely_transfer("transfer-2"))


def press(client, button: str, transaction_id: str = "transfer-1", body: object = None):
    body = BUTTONS[button] if body is None else body
    return client.post(f"{URL}/held/{transaction_id}/{button}", json=body)


def held(conn) -> list[tuple[str, str]]:
    return [(row.id, reason) for row, reason in store.load_bank_load(conn).held]


def month_spent(conn) -> dict[tuple[str, str], str]:
    """What was spent in 2026-02, by category and subcategory, without the empty cells."""
    cells = conn.db.month_totals.find_one({"_id": "2026-02"})["cells"]
    return {(c["category"], c["subcategory"]): str(c["spent_uah"]) for c in cells if c["spent_count"]}


def rulings(conn, transaction_id: str = "transfer-1") -> dict[str, dict]:
    return {r["kind"]: r["payload"] for r in conn.db.rulings.find({"transaction_id": transaction_id})}


def entry(conn, transaction_id: str = "transfer-1") -> tuple:
    found = conn.db.ledger_entries.find_one({"transaction_id": transaction_id}) or {}
    return found.get("status"), found.get("category"), found.get("subcategory")


def assert_saved(response, client, conn) -> None:
    assert response.status_code == 200, response.text
    assert stored(conn, "transfer-1") is not None
    assert response.json() == read(client)
    assert response.json()["held"] == []
    assert_results_are_a_fresh_build(conn)


# the code of a detail that is not a code itself
CODE_OF = {
    "not held": "not_held", "a load is going": "load_going", "no rate": "no_rate",
    "body must have category as a string and subcategory as a string or null": "bad_request",
    "the reason must be 1 to 200 characters": "reason_length",
}


def assert_refused(response, conn, before, status: int, detail: str) -> None:
    params = {"params": {"day": None}} if detail == "no rate" else {}
    assert (response.status_code, response.json()) == (
        status, {"detail": detail, "code": CODE_OF.get(detail, detail), **params})
    assert whole_store(conn) == before


def set_load(conn, state: str, alive: timedelta) -> None:
    conn.db.build_state.update_one(
        {"_id": "bank_load"}, {"$set": {"state": state, "alive_until": naive(moment() + alive)}})


def test_spending_saves_the_row_in_its_category(app, world):
    load(world)
    assert month_spent(world) == {}
    assert_saved(press(app, "spending"), app, world)
    assert entry(world) == ("kept", "food", "groceries")
    assert set(rulings(world)) == {"category", "white_card"}
    category = rulings(world)["category"]
    assert (category["category"], category["subcategory"]) == ("food", "groceries")
    assert month_spent(world) == {("food", "groceries"): "-100.00"}


def test_spending_without_a_subcategory(app, world):
    load(world)
    response = press(app, "spending", body={"category": "food", "subcategory": None})
    assert_saved(response, app, world)
    assert entry(world) == ("kept", "food", "")
    assert rulings(world)["category"]["subcategory"] is None
    assert month_spent(world) == {("food", ""): "-100.00"}


def test_not_counted_saves_the_row_out_of_every_total(app, world):
    load(world)
    totals = list(world.db.month_totals.find().sort("_id"))
    assert_saved(press(app, "not-counted"), app, world)
    assert entry(world)[0] == "excluded"
    assert set(rulings(world)) == {"exclude"}
    assert rulings(world)["exclude"] == {"reason": "cross-owner-unpaired", "note": "made-up reason"}
    assert month_spent(world) == {}
    after = list(world.db.month_totals.find().sort("_id"))
    assert [c for d in after for c in d["cells"] if c["spent_count"]] == [
        c for d in totals for c in d["cells"] if c["spent_count"]]


@PRESSES
def test_a_saved_row_leaves_held(app, world, button):
    two_held(world)
    before = store.load_bank_load(world)
    response = press(app, button)
    assert response.status_code == 200, response.text
    assert [line["id"] for line in response.json()["held"]] == ["transfer-2"]
    rest = tuple(one for one in before.held if one[0].id != "transfer-1")
    assert store.load_bank_load(world) == dataclasses.replace(before, held=rest)


@pytest.mark.parametrize("state", ["starting", "going"])
@PRESSES
def test_a_button_during_a_load_is_409_and_saves_nothing(app, world, button, state):
    load(world)
    set_load(world, state, 2 * MINUTE)
    before = whole_store(world)
    assert_refused(press(app, button), world, before, 409, "a load is going")


@pytest.mark.parametrize("state", ["starting", "going"])
@PRESSES
def test_a_run_with_an_ended_lease_does_not_stop_a_button(app, world, button, state):
    load(world)
    set_load(world, state, -timedelta(seconds=1))
    response = press(app, button)
    assert response.status_code == 200, response.text
    assert stored(world, "transfer-1") is not None
    assert held(world) == []


@PRESSES
def test_a_load_that_starts_before_the_save_is_409_and_nothing_is_saved(app, world, monkeypatch, button):
    load(world)
    real, started = store.find_held, []

    def find_then_a_load_starts(conn, transaction_id, *, now):
        found = real(conn, transaction_id, now=now)
        assert store.start_bank_load(conn, run="r-late", now=datetime.now(UTC)) is not None
        started.append(whole_store(conn))
        return found

    monkeypatch.setattr(store, "find_held", find_then_a_load_starts)
    response = press(app, button)
    assert (response.status_code, response.json()) == (409, {"detail": "a load is going", "code": "load_going"})
    assert started == [whole_store(world)]


@PRESSES
def test_a_reason_that_changes_before_the_save_is_404_and_nothing_is_saved(app, world, monkeypatch, button):
    load(world)
    real, changed = store.find_held, []

    def find_then_the_reason_changes(conn, transaction_id, *, now):
        found = real(conn, transaction_id, now=now)
        conn.db.build_state.update_one({"_id": "bank_load"}, {"$set": {"held.0.reason": "sides_differ"}})
        changed.append(whole_store(conn))
        return found

    monkeypatch.setattr(store, "find_held", find_then_the_reason_changes)
    response = press(app, button)
    assert (response.status_code, response.json()) == (404, {"detail": "not held", "code": "not_held"})
    assert changed == [whole_store(world)]


@PRESSES
def test_a_load_that_is_going_comes_before_not_held(app, world, button):
    load(world)
    set_load(world, "going", MINUTE)
    before = whole_store(world)
    assert_refused(press(app, button, "no-such-row"), world, before, 409, "a load is going")


ANSWERS = {
    "spending": Options(white_cards={"transfer-1": ("food", "groceries")}),
    "not-counted": Options(exclude={"transfer-1": "cross-owner-unpaired"}, note=NOT_COUNTED["note"]),
}


@pytest.mark.parametrize("stored_as", ANSWERS)
@PRESSES
def test_a_row_the_command_saved_meanwhile_takes_the_answer_of_the_button(app, world, button, stored_as):
    load(world)
    row = store.find_held(world, "transfer-1", now=datetime.now(UTC))
    bank_save(world, row, ANSWERS[stored_as])
    assert_saved(press(app, button), app, world)
    assert entry(world)[0] == {"spending": "kept", "not-counted": "excluded"}[button]


@PRESSES
def test_transfers_both_ways_on_one_day_are_refused_and_stay(app, world, button):
    """A known limit: with no saved row of Bob's, Anna's transfer goes in as an ordinary row and only Bob's is held."""
    world.db.transactions.delete_many({"account_id": BOB})
    rebuild(world, today=TODAY)
    bank = FakeBank(FakeClock())
    bank.add(CARD, lonely_transfer(), item("card-1", ago(days=2)))
    bank.add(BOB, item("back-1", ago(days=5), -7000, "from orig"))
    run_load(world, bank)
    assert held(world) == [("back-1", "no_second_side")]
    before = whole_store(world)
    assert_refused(press(app, button, "back-1"), world, before, 422, "no_second_side")


@pytest.mark.parametrize("second", BUTTONS)
@pytest.mark.parametrize("first", BUTTONS)
def test_a_second_press_is_404(app, world, first, second):
    load(world)
    assert press(app, first).status_code == 200
    before = whole_store(world)
    assert_refused(press(app, second), world, before, 404, "not held")


@PRESSES
def test_an_unknown_id_is_404(app, world, button):
    load(world)
    before = whole_store(world)
    assert_refused(press(app, button, "made-up-nobody"), world, before, 404, "not held")


@pytest.mark.parametrize("reason", ["second_side_late", "sides_differ", "not_in_a_month", "debt_over", "other"])
@PRESSES
def test_a_row_held_for_another_reason_is_404(app, world, button, reason):
    load(world)
    world.db.build_state.update_one({"_id": "bank_load"}, {"$set": {"held.0.reason": reason}})
    before = whole_store(world)
    assert_refused(press(app, button), world, before, 404, "not held")


@PRESSES
def test_a_waiting_row_takes_both_buttons(app, world, button):
    """AC10: the answer, loads with the other card's rows before and after its day, then the second side."""
    clock = FakeClock()
    bank = FakeBank(clock)
    sent = ago(hours=1)
    bank.add(CARD, {**lonely_transfer(when=sent), "comment": "made-up comment"}, item("card-1", ago(days=2)))
    run_load(world, bank)
    assert held(world) == [("transfer-1", "waits_for_rows")]

    assert_saved(press(app, button), app, world)
    assert entry(world)[0] == {"spending": "kept", "not-counted": "excluded"}[button]
    for row in (item("bob-before", ago(days=3)), item("bob-after", START + timedelta(hours=20))):
        bank.add(BOB, row)
        clock.later(days=1)
        run_load(world, bank)
        found = store.load_bank_load(world)
        assert (found.state, found.held, found.differences) == ("done", (), 0)
        assert stored(world, row["id"]) is not None

    bank.add(BOB, its_income(when=sent))
    clock.later(days=1)
    run_load(world, bank)
    found = store.load_bank_load(world)
    assert (found.state, found.held, found.differences) == ("done", (), 0)
    assert (entry(world)[0], entry(world, "arrived-1")[0]) == ("excluded", "excluded")
    lines = read(app).get("answers_changed")
    assert lines is not None
    assert [(line["id"], line["comment"], line["category"], line["subcategory"]) for line in lines] == (
        [("transfer-1", "made-up comment", "food", "groceries")] if button == "spending" else [])
    if lines:
        assert app.post(seen_url("transfer-1")).status_code == 200
        assert read(app)["answers_changed"] == []


@pytest.mark.parametrize("comment", ["", "made-up comment"], ids=["none", "given"])
def test_get_gives_the_comment_of_a_held_row(app, world, comment):
    load(world, {**lonely_transfer(), "comment": comment}, item("card-1", ago(days=2)))
    (line,) = read(app)["held"]
    assert line.get("comment") == comment


# ---------------------------------------------------------------- the changed answers (MF-54/T9)


def seen_url(transaction_id: str) -> str:
    return f"{URL}/answers-changed/{transaction_id}/seen"


def changed_row(id: str, day: int, comment: str = "", category: str | None = "food", sub: str | None = None) -> dict:
    row = tx(id, account_id="acc-blue", amount="250.00", day=day, description="made-up words", comment=comment)
    document = store.to_document("transactions", dataclasses.asdict(row)).document
    return {"row": document, "category": category, "subcategory": sub}


def changed_line(id: str, day: str, comment: str = "", category: str | None = "food", sub: str | None = None) -> dict:
    return {
        "id": id, "description": "made-up words", "comment": comment, "day": day, "amount": "250.00",
        "currency": "UAH", "account": "Blue card", "category": category, "subcategory": sub,
    }


def two_changed(conn, state: str = "done") -> None:
    counts = {"added": 0, "changed": 0, "balances_ok": True, "differences": 0} if state == "done" else {}
    plant(conn, state, **counts, answers_changed=[
        changed_row("old-1", 7, category=None), changed_row("new-1", 9, "made-up comment", "food", "cafe")])


def kept_ids(conn) -> list[str]:
    return [one["row"]["_id"] for one in document(conn)["answers_changed"]]


def test_get_gives_the_changed_answers_newest_day_first(client, conn):
    two_changed(conn)
    assert read(client).get("answers_changed") == [
        changed_line("new-1", "2026-01-09", "made-up comment", "food", "cafe"),
        changed_line("old-1", "2026-01-07", category=None)]


def test_seen_takes_the_line_away_once(client, conn):
    two_changed(conn)
    response = client.post(seen_url("new-1"))
    assert response.status_code == 200, response.text
    assert response.json() == read(client)
    assert [line["id"] for line in response.json()["answers_changed"]] == ["old-1"]
    assert kept_ids(conn) == ["old-1"]
    assert records(conn) == [(OWNER, "bank.seen", "new-1")]

    again = client.post(seen_url("new-1"))
    assert (again.status_code, again.json()) == (200, response.json())
    assert records(conn) == [(OWNER, "bank.seen", "new-1")]


@pytest.mark.parametrize("state", ["starting", "going"])
def test_seen_during_a_load_is_409_and_the_list_stays(client, conn, state):
    two_changed(conn, state)
    before = whole_store(conn)
    assert_refused(client.post(seen_url("new-1")), conn, before, 409, "a load is going")


def test_seen_of_an_unknown_id_is_200_with_no_record(client, conn):
    two_changed(conn)
    before = whole_store(conn)
    response = client.post(seen_url("made-up-nobody"))
    assert response.status_code == 200, response.text
    assert response.json() == read(client)
    assert whole_store(conn) == before


def test_a_refused_row_stays_held_with_422(app, world):
    """Two transfers wait, the income of one is saved by now: spending for one alone is what the build refuses."""
    two_held(world)
    income = dataclasses.replace(
        tx("arrived-1", account_id=BOB, direction="income", amount="100.00", description="from orig"),
        date=ago(days=5).date(), time=ago(days=5).replace(tzinfo=None))
    bank_save(world, income, Options())
    before = whole_store(world)
    assert_refused(press(app, "spending"), world, before, 422, "second_side_late")
    assert held(world) == [("transfer-1", "no_second_side"), ("transfer-2", "no_second_side")]


@pytest.mark.parametrize("body", [
    {"category": "made-up-gone", "subcategory": None}, {"category": "food", "subcategory": "made-up-gone"},
], ids=["category", "subcategory"])
def test_a_name_that_is_gone_is_422_other(app, world, body):
    load(world)
    before = whole_store(world)
    assert_refused(press(app, "spending", body=body), world, before, 422, "other")


@PRESSES
def test_a_refusal_with_no_code_is_422_other_without_its_text(app, world, monkeypatch, button):
    load(world)

    def refuse(conn, transaction_id, *, now):
        raise BuildRefused("add --exclude=made-up-words", transaction_id)

    monkeypatch.setattr(store, "find_held", refuse)
    before = whole_store(world)
    assert_refused(press(app, button), world, before, 422, "other")


def test_no_rate_for_the_day_is_503_and_nothing_is_saved(app, world, monkeypatch):
    card = dataclasses.replace(account(USD_CARD, currency="USD"), pull="always", token_env="TOKEN_ANNA")
    insert_row(world, "accounts", dataclasses.asdict(card))
    load(world, lonely_transfer(), account_id=USD_CARD)
    assert held(world) == [("transfer-1", "no_second_side")]
    monkeypatch.setattr(rates, "fetch_url", Pages(official=None))
    before = whole_store(world)
    assert_refused(press(app, "spending"), world, before, 503, "no rate")


CATEGORY_BODY = "body must have category as a string and subcategory as a string or null"
REASON_BODY = "the reason must be 1 to 200 characters"


@pytest.mark.parametrize(("button", "content", "detail"), [
    *[("spending", content, CATEGORY_BODY) for content in (
        "not json", "[]", "{}", '{"category": "food"}', '{"category": 5, "subcategory": null}',
        '{"category": "food", "subcategory": 5}')],
    *[("not-counted", content, REASON_BODY) for content in (
        "not json", "[]", "{}", '{"note": 5}', '{"note": ""}', '{"note": "   "}',
        json.dumps({"note": "x" * 201}))],
])
def test_a_malformed_body_is_400_and_nothing_is_saved(app, world, button, content, detail):
    load(world)
    before = whole_store(world)
    response = app.post(f"{URL}/held/transfer-1/{button}", content=content)
    assert_refused(response, world, before, 400, detail)


@pytest.mark.parametrize(("sent", "kept"), [
    ("x", "x"), ("x" * 200, "x" * 200), ("  made-up words  ", "made-up words"), (f" {'x' * 200} ", "x" * 200),
], ids=["1", "200", "spaces", "200-and-spaces"])
def test_a_note_is_cut_and_stored(app, world, sent, kept):
    load(world)
    response = press(app, "not-counted", body={"note": sent})
    assert response.status_code == 200, response.text
    assert rulings(world).get("exclude", {}).get("note") == kept


def test_get_gives_the_id_and_the_description_of_a_held_row(app, world):
    load(world)
    (line,) = read(app)["held"]
    assert (line["id"], line["description"]) == ("transfer-1", "to partner")


@PRESSES
def test_a_button_leaves_one_changes_record(app, world, button):
    load(world)
    before = [d["_id"] for d in world.db.changes.find()]
    response = press(app, button)
    assert response.status_code == 200, response.text
    new = list(world.db.changes.find({"_id": {"$nin": before}}))
    assert [(r["who"], r["action"], r["target"], r["old"]) for r in new] == [
        (OWNER, "bank.held", "transfer-1", None)]
    assert new[0]["new"] == {"spending": SPENDING, "not-counted": "made-up reason"}[button]
