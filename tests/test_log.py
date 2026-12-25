"""The log line and the fields of an error (MF-53/T4, spec section 5). Made-up data only."""

import io
import json
import re
import sys

import jwt

from moneyflow import log
from moneyflow.api.gate import gate_from_env

WORD = "zebraquill"


class _Stdout(io.StringIO):
    """Remembers what was in it at the last flush."""

    flushed = ""

    def flush(self):
        self.flushed = self.getvalue()


def _caught(run):
    try:
        run()
    except Exception as error:
        return error
    raise AssertionError("no error was raised")


def _raise_with_cause():
    try:
        {}[WORD]
    except KeyError as cause:
        raise RuntimeError(WORD) from cause


def test_a_line_is_one_flushed_json_line(monkeypatch):
    out = _Stdout()
    monkeypatch.setattr(sys, "stdout", out)
    log.line("INFO", route="none", status=404)
    assert out.flushed.count("\n") == 1 and out.flushed.endswith("\n")
    assert json.loads(out.flushed) == {"severity": "INFO", "route": "none", "status": 404}


def test_an_error_gives_its_class_and_the_files_from_the_package_name():
    fields = log.error_fields(_caught(lambda: gate_from_env({})))
    assert set(fields) == {"error", "at"}
    assert fields["error"] == "ValueError"
    assert any(re.fullmatch(r"moneyflow/api/gate\.py:[0-9]+", step) for step in fields["at"]), fields["at"]
    assert all(re.fullmatch(r"[^/].*\.py:[0-9]+", step) for step in fields["at"]), fields["at"]


def test_a_file_of_an_installed_package_starts_at_the_package_name():
    fields = log.error_fields(_caught(lambda: jwt.decode(WORD, "key", algorithms=["HS256"])))
    steps = fields.get("at", [])
    assert any(step.startswith("jwt/") for step in steps), steps
    assert not any("site-packages" in step or step.startswith("/") for step in steps), steps


def test_the_line_number_is_the_one_that_raised():
    def fail():
        raise ValueError(WORD)

    steps = log.error_fields(_caught(fail)).get("at", [])
    assert steps and steps[-1].endswith(f"test_log.py:{fail.__code__.co_firstlineno + 1}"), steps


def test_the_message_of_an_error_and_of_its_cause_is_left_out():
    fields = log.error_fields(_caught(_raise_with_cause))
    assert fields.get("error") == "RuntimeError"
    assert WORD not in json.dumps(fields)
