"""Starting the bank job. No test here opens a connection: urllib's opener is a fake. Every value is made up."""

import io
import json
import traceback
import urllib.error
import urllib.request
from http.client import IncompleteRead

import pytest

from moneyflow.adapters import cloud_run

JOB = "projects/made-up-project/locations/made-up-region/jobs/moneyflow-bank"
TOKEN = "made-up-access-token"
TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
RUN_URL = f"https://run.googleapis.com/v2/{JOB}:run"
TOKEN_ANSWER = json.dumps({"access_token": TOKEN, "expires_in": 3599, "token_type": "Bearer"}).encode()


class Answer(io.BytesIO):
    status = 200


class Google:
    """What urllib's opener is asked; each of the two answers is bytes or an exception to raise."""

    def __init__(self) -> None:
        self.token, self.run, self.requests = TOKEN_ANSWER, b"{}", []

    def open(self, request, data=None, timeout=None):
        headers = {name.lower(): value for name, value in request.header_items()}
        body = request.data if data is None else data
        self.requests.append((request.get_method(), request.full_url, headers, body, timeout))
        answer = self.token if request.full_url == TOKEN_URL else self.run
        if isinstance(answer, Exception):
            raise answer
        return Answer(answer)


@pytest.fixture(autouse=True)
def google(monkeypatch):
    fake = Google()
    monkeypatch.setattr(
        urllib.request.OpenerDirector, "open", lambda _, *args, **kwargs: fake.open(*args, **kwargs))
    return fake


def refused(status: int) -> urllib.error.HTTPError:
    """An error whose words echo the token, so a kept cause would show it."""
    return urllib.error.HTTPError("https://made-up.invalid", status, f"denied {TOKEN}", None, io.BytesIO())


def not_started() -> cloud_run.NotStarted:
    with pytest.raises(cloud_run.NotStarted) as caught:
        cloud_run.run_job(JOB)
    return caught.value


def test_a_job_is_started_with_exactly_two_requests(google):
    cloud_run.run_job(JOB)
    assert google.requests == [
        ("GET", TOKEN_URL, {"metadata-flavor": "Google"}, None, 10),
        ("POST", RUN_URL, {"authorization": f"Bearer {TOKEN}", "content-type": "application/json"}, b"", 10),
    ]


SILENT = pytest.mark.parametrize("error", [
    urllib.error.URLError(f"no route {TOKEN}"), TimeoutError(f"timed out {TOKEN}"), IncompleteRead(TOKEN.encode()),
], ids=["no-connection", "timeout", "half-an-answer"])


@pytest.mark.parametrize("at", ["token", "run"])
def test_a_refusal_is_not_started_with_its_status(google, at):
    setattr(google, at, refused(403))
    found = not_started()
    assert found.status == 403
    assert len(google.requests) == (1 if at == "token" else 2)
    assert TOKEN not in "".join(traceback.format_exception(found))


@SILENT
def test_no_access_token_is_not_started(google, error):
    google.token = error
    assert not_started().status is None
    assert len(google.requests) == 1


@SILENT
def test_a_lost_answer_to_the_start_is_no_answer(google, error):
    """The job may be on its way, so this is not a refusal."""
    google.run = error
    with pytest.raises(cloud_run.NoAnswer) as caught:
        cloud_run.run_job(JOB)
    assert not isinstance(caught.value, cloud_run.NotStarted)
    assert len(google.requests) == 2
    assert TOKEN not in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize("answer", [
    b"made-up words, not json", b"{}", b'{"expires_in": 3599}', b'["made-up"]', b'{"access_token": ""}',
], ids=["not-json", "empty", "no-token", "a-list", "an-empty-token"])
def test_a_token_answer_without_a_token_is_not_started(google, answer):
    google.token = answer
    not_started()
    assert len(google.requests) == 1


def test_the_message_is_the_same_for_every_failure(google):
    google.run = refused(403)
    first = str(not_started())
    google.token = urllib.error.URLError(f"no route {TOKEN}")
    second = str(not_started())
    assert first == second
    assert TOKEN not in first and JOB not in first
