"""`GET` and `POST /api/bank-load` (MF-54/T3). Google is a fake and urllib is blocked. Every value is made up."""

import dataclasses
import json
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest

from moneyflow.adapters import cloud_run
from moneyflow.services import bank_load_state
from moneyflow.storage import store
from tests.api.test_who import OWNER, _client
from tests.copy_helpers import whole_store
from tests.core._builders import account, owner, tx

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
        "last_ok_at": None, "progress": None, "result": None, "error": None, "held": [], **over,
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
            "reason": "no_second_side",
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
