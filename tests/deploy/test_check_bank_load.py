"""deploy/gcp/check-bank-load.sh: the newest successful run of the bank job is young.

`gcloud` is a made-up executable first on PATH; it answers from files in tmp_path.
"""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "gcp" / "check-bank-load.sh"
PROJECT = "demo-project"
REGION = "europe-west1"
SECONDS = "%Y-%m-%dT%H:%M:%SZ"
MICROS = "%Y-%m-%dT%H:%M:%S.%fZ"
LIMIT = 36
USAGE = "FAIL: usage: check-bank-load.sh PROJECT REGION"
CANT_READ = f"FAIL: can't read the runs of moneyflow-bank in {PROJECT}: "
NO_SUCCESS = f"FAIL: no successful load in {PROJECT}"

FAKE_GCLOUD = r'''
import os
import sys
from pathlib import Path

data = Path(os.environ["FAKE_GCLOUD_DIR"])
args = sys.argv[1:]
flags = sorted(a for a in args if a.startswith("--"))
words = [a for a in args if not a.startswith("--")]
expected = [
    "--format=json",
    "--job=moneyflow-bank",
    "--project=demo-project",
    "--region=europe-west1",
]

if words != ["run", "jobs", "executions", "list"] or flags != expected:
    with (data / "unknown").open("a") as log:
        log.write(" ".join(args) + "\n")
    sys.exit("fake gcloud: unknown command: " + " ".join(args))

with (data / "called").open("a") as log:
    log.write("call\n")
sys.stdout.write((data / "runs.out").read_text())
sys.stderr.write((data / "runs.err").read_text())
sys.exit(int((data / "runs.rc").read_text()))
'''

GCLOUD_ERROR = "ERROR: (gcloud) made-up failure\nsecond line of the made-up failure\n"


def _run(age: timedelta, status: str = "True", fmt: str = MICROS, ident: str = "abc") -> dict:
    """One execution, finished (or, with status "Unknown", started) `age` ago."""
    moment = datetime.now(UTC) - age
    state = {
        "startTime": (moment - timedelta(minutes=4)).strftime(fmt),
        "conditions": [
            {"type": "Completed", "status": status, "lastTransitionTime": moment.strftime(fmt)},
            {"type": "ResourcesAvailable", "status": "True"},
            {"type": "Started", "status": "True"},
            {"type": "ContainerReady", "status": "True"},
        ],
    }
    if status == "True":
        state["completionTime"] = moment.strftime(fmt)
        state["succeededCount"] = 1
    elif status == "False":
        state["completionTime"] = moment.strftime(fmt)
        state["failedCount"] = 1
    else:
        state["startTime"] = moment.strftime(fmt)
        state["runningCount"] = 1
    return {
        "metadata": {
            "name": f"moneyflow-bank-{ident}",
            "creationTimestamp": (moment - timedelta(minutes=5)).strftime(fmt),
        },
        "spec": {},
        "status": state,
    }


def _hours(hours: int) -> timedelta:
    # one minute past the whole hour, so rounding down and to nearest give the same number
    return timedelta(hours=hours, minutes=1)


@pytest.fixture
def gcloud(tmp_path):
    """Set up the made-up gcloud; returns a function that runs the script against it."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "gcloud"
    fake.write_text(f"#!{sys.executable}\n{FAKE_GCLOUD}")
    fake.chmod(0o755)

    def run(*, argv=(PROJECT, REGION), runs=(), rc=0, err="", env=None):
        # a str is sent as it is, anything else as JSON
        answer = runs if isinstance(runs, str) else json.dumps(runs)
        (tmp_path / "runs.out").write_text(answer)
        (tmp_path / "runs.rc").write_text(str(rc))
        (tmp_path / "runs.err").write_text(err)
        environ = {k: v for k, v in os.environ.items() if k != "MAX_AGE_HOURS"}
        environ["PATH"] = f"{bin_dir}{os.pathsep}{environ['PATH']}"
        environ["FAKE_GCLOUD_DIR"] = str(tmp_path)
        environ.update(env or {})
        result = subprocess.run(
            [str(SCRIPT), *argv],
            env=environ,
            capture_output=True,
            text=True,
            timeout=30,
        )
        unknown = tmp_path / "unknown"
        assert not unknown.exists(), f"unexpected gcloud call: {unknown.read_text()}"
        return result

    return run


def _assert_ok(result, hours: int):
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        f"ok: the newest successful load is {hours}h old\n",
        "",
    )


def _assert_fails(result, message: str):
    assert (result.returncode, result.stdout, result.stderr) == (1, "", message + "\n")


def _assert_too_old(result, hours: int, limit: int = LIMIT):
    _assert_fails(
        result, f"FAIL: the newest successful load is {hours}h old, the limit is {limit}h"
    )


@pytest.mark.parametrize("zone", ["UTC", "America/Los_Angeles", "Pacific/Auckland"])
def test_young_success_passes(gcloud, zone):
    _assert_ok(gcloud(runs=[_run(_hours(2))], env={"TZ": zone}), 2)


@pytest.mark.parametrize("zone", ["UTC", "America/Los_Angeles", "Pacific/Auckland"])
def test_success_just_past_the_limit_fails(gcloud, zone):
    age = timedelta(hours=LIMIT, minutes=1)
    _assert_too_old(gcloud(runs=[_run(age)], env={"TZ": zone}), LIMIT)


def test_success_one_minute_before_the_limit_passes(gcloud):
    age = timedelta(hours=LIMIT) - timedelta(minutes=1)
    _assert_ok(gcloud(runs=[_run(age)]), LIMIT - 1)


def test_failed_run_newer_than_an_old_success_does_not_count(gcloud):
    runs = [_run(_hours(1), "False", ident="new"), _run(_hours(50), ident="old")]
    _assert_too_old(gcloud(runs=runs), 50)


def test_running_run_does_not_count(gcloud):
    runs = [_run(_hours(0), "Unknown", ident="new"), _run(_hours(40), ident="old")]
    _assert_too_old(gcloud(runs=runs), 40)


def test_success_inside_the_limit_is_enough_next_to_a_newer_failure(gcloud):
    runs = [_run(_hours(1), "False", ident="new"), _run(_hours(25), ident="old")]
    _assert_ok(gcloud(runs=runs), 25)


@pytest.mark.parametrize("order", [(3, 100, 200), (100, 3, 200), (200, 100, 3)])
def test_newest_success_wins_in_any_order(gcloud, order):
    runs = [_run(_hours(h), ident=f"r{h}") for h in order]
    _assert_ok(gcloud(runs=runs), 3)


@pytest.mark.parametrize("order", [(60, 100, 200), (100, 60, 200), (200, 100, 60)])
def test_age_of_the_newest_success_is_reported_in_any_order(gcloud, order):
    runs = [_run(_hours(h), ident=f"r{h}") for h in order]
    _assert_too_old(gcloud(runs=runs), 60)


def test_no_run_at_all_fails(gcloud):
    _assert_fails(gcloud(runs=[]), NO_SUCCESS)


def test_only_failed_runs_fail(gcloud):
    runs = [_run(_hours(1), "False", ident="a"), _run(_hours(25), "False", ident="b")]
    _assert_fails(gcloud(runs=runs), NO_SUCCESS)


# the payload is good: only the exit code says that gcloud failed
def test_gcloud_failing_is_reported_with_its_first_line(gcloud):
    result = gcloud(runs=[_run(_hours(1))], rc=1, err=GCLOUD_ERROR)
    _assert_fails(result, CANT_READ + "ERROR: (gcloud) made-up failure")


@pytest.mark.parametrize("answer", ["not json", '[{"status": {}'])
def test_answer_that_is_not_json_fails(gcloud, answer):
    _assert_fails(gcloud(runs=answer), CANT_READ + "the answer isn't the expected JSON")


def test_empty_answer_fails(gcloud):
    _assert_fails(gcloud(runs=""), CANT_READ + "the answer is empty")


@pytest.mark.parametrize("fmt", [SECONDS, MICROS], ids=["no-fraction", "fraction"])
def test_completion_time_is_read_with_and_without_a_fraction(gcloud, fmt):
    _assert_ok(gcloud(runs=[_run(_hours(5), fmt=fmt)]), 5)
    _assert_too_old(gcloud(runs=[_run(_hours(49), fmt=fmt)]), 49)


def test_max_age_hours_sets_the_limit(gcloud):
    env = {"MAX_AGE_HOURS": "72"}
    _assert_ok(gcloud(runs=[_run(_hours(60))], env=env), 60)
    _assert_too_old(gcloud(runs=[_run(_hours(73))], env=env), 73, limit=72)


def test_max_age_hours_with_a_leading_zero_is_a_decimal_number(gcloud):
    env = {"MAX_AGE_HOURS": "08"}
    _assert_ok(gcloud(runs=[_run(_hours(7))], env=env), 7)
    _assert_too_old(gcloud(runs=[_run(_hours(9))], env=env), 9, limit=8)


@pytest.mark.parametrize("value", ["abc", "1.5", "-1", "36h"])
def test_max_age_hours_that_is_not_a_whole_number_fails(gcloud, value):
    result = gcloud(runs=[_run(_hours(1))], env={"MAX_AGE_HOURS": value})
    _assert_fails(result, f"FAIL: MAX_AGE_HOURS must be a whole number, not '{value}'")


@pytest.mark.parametrize(
    "argv",
    [(), (PROJECT,), (PROJECT, REGION, "extra")],
    ids=["no-arguments", "no-region", "too-many"],
)
def test_wrong_number_of_arguments_is_a_usage_error(gcloud, argv):
    _assert_fails(gcloud(argv=argv, runs=[_run(_hours(1))]), USAGE)


def test_gcloud_is_asked_once_for_the_runs_of_the_job(gcloud, tmp_path):
    # the made-up gcloud accepts this one command only and records every other one
    result = gcloud(runs=[_run(_hours(1))])
    called = tmp_path / "called"
    assert called.exists(), (result.returncode, result.stderr)
    assert called.read_text() == "call\n"
