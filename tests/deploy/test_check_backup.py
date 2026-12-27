"""deploy/gcp/check-backup.sh: billing is on and the newest READY backup of one database is young.

`gcloud` is a made-up executable first on PATH; it answers from files in tmp_path.
"""

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "gcp" / "check-backup.sh"
PROJECT = "demo-project"
DATABASE = "moneyflow"
SECONDS = "%Y-%m-%dT%H:%M:%SZ"
MICROS = "%Y-%m-%dT%H:%M:%S.%fZ"

FAKE_GCLOUD = r'''
import os
import sys
from pathlib import Path

data = Path(os.environ["FAKE_GCLOUD_DIR"])
args = sys.argv[1:]
flags = sorted(a for a in args if a.startswith("--"))
words = [a for a in args if not a.startswith("--")]

if words == ["billing", "projects", "describe", "demo-project"] and flags == ["--format=json"]:
    name = "billing"
elif words == ["firestore", "backups", "list"] and flags == ["--format=json", "--project=demo-project"]:
    name = "backups"
else:
    with (data / "unknown").open("a") as log:
        log.write(" ".join(args) + "\\n")
    sys.exit("fake gcloud: unknown command: " + " ".join(args))

sys.stdout.write((data / (name + ".out")).read_text())
code = int((data / (name + ".rc")).read_text())
if code:
    sys.stderr.write("ERROR: (gcloud) made-up failure\\nsecond line of the made-up failure\\n")
sys.exit(code)
'''


def _backup(age=timedelta(hours=1), database=DATABASE, state="READY", fmt=MICROS, ident="b1") -> dict:
    return {
        "name": f"projects/{PROJECT}/locations/eur3/backups/{ident}",
        "database": f"projects/{PROJECT}/databases/{database}",
        "state": state,
        "snapshotTime": (datetime.now(UTC) - age).strftime(fmt),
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

    def run(
        *,
        argv=(PROJECT, DATABASE),
        billing={"billingEnabled": True},
        backups=(),
        billing_rc=0,
        backups_rc=0,
        env=None,
    ) -> subprocess.CompletedProcess:
        # a str is sent as it is, anything else as JSON
        for name, answer, code in (("billing", billing, billing_rc), ("backups", backups, backups_rc)):
            text = answer if isinstance(answer, str) else json.dumps(answer)
            (tmp_path / f"{name}.out").write_text(text)
            (tmp_path / f"{name}.rc").write_text(str(code))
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


def _assert_ok(result):
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 1 and lines[0].startswith("ok:"), result.stdout


def _assert_fails(result, word: str):
    assert result.returncode == 1, (result.returncode, result.stdout, result.stderr)
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1, result.stderr
    assert word in lines[0].lower(), result.stderr
    assert "ok:" not in result.stdout


def _assert_too_old(result, hours: int):
    _assert_fails(result, "backup")
    assert re.search(rf"\b{hours} ?(h\b|hours?\b)", result.stderr), result.stderr


def test_fresh_backup_with_billing_on_passes(gcloud):
    _assert_ok(gcloud(backups=[_backup()]))


@pytest.mark.parametrize("billing", [{"billingEnabled": False}, {}], ids=["false", "absent"])
def test_billing_off_fails(gcloud, billing):
    _assert_fails(gcloud(billing=billing, backups=[_backup()]), "billing")


@pytest.mark.parametrize("zone", ["UTC", "America/Los_Angeles", "Pacific/Auckland"])
def test_backup_of_49_hours_is_too_old(gcloud, zone):
    _assert_too_old(gcloud(backups=[_backup(_hours(49))], env={"TZ": zone}), 49)


@pytest.mark.parametrize("zone", ["UTC", "America/Los_Angeles", "Pacific/Auckland"])
def test_backup_of_47_hours_passes(gcloud, zone):
    _assert_ok(gcloud(backups=[_backup(_hours(47))], env={"TZ": zone}))


def test_max_age_hours_raises_the_limit(gcloud):
    _assert_ok(gcloud(backups=[_backup(_hours(60))], env={"MAX_AGE_HOURS": "72"}))


def test_max_age_hours_with_a_leading_zero_is_a_decimal_number(gcloud):
    _assert_ok(gcloud(backups=[_backup(_hours(7))], env={"MAX_AGE_HOURS": "08"}))
    _assert_too_old(gcloud(backups=[_backup(_hours(9))], env={"MAX_AGE_HOURS": "08"}), 9)


def test_no_backup_at_all_fails(gcloud):
    _assert_fails(gcloud(backups=[]), "backup")


@pytest.mark.parametrize("state", ["CREATING", "NOT_AVAILABLE"])
def test_fresh_backup_that_is_not_ready_does_not_count(gcloud, state):
    _assert_fails(gcloud(backups=[_backup(state=state)]), "backup")


@pytest.mark.parametrize("state", ["CREATING", "NOT_AVAILABLE"])
def test_old_ready_backup_is_not_hidden_by_a_newer_unready_one(gcloud, state):
    backups = [_backup(state=state, ident="new"), _backup(_hours(60), ident="old")]
    _assert_too_old(gcloud(backups=backups), 60)


@pytest.mark.parametrize("other", ["elsewhere", "moneyflow-copy", "moneyflow2", "money"])
def test_backup_of_another_database_does_not_count(gcloud, other):
    _assert_fails(gcloud(backups=[_backup(database=other)]), "backup")


def test_the_database_argument_picks_the_backup(gcloud):
    backups = [_backup(_hours(60)), _backup(database="second", ident="b2")]
    _assert_ok(gcloud(argv=(PROJECT, "second"), backups=backups))


@pytest.mark.parametrize("order", [(1, 100, 200), (100, 1, 200), (200, 100, 1)])
def test_newest_of_several_backups_passes_in_any_order(gcloud, order):
    backups = [_backup(_hours(h), ident=f"b{h}") for h in order]
    _assert_ok(gcloud(backups=backups))


@pytest.mark.parametrize("order", [(60, 100, 200), (100, 60, 200), (200, 100, 60)])
def test_age_of_the_newest_backup_is_reported_in_any_order(gcloud, order):
    backups = [_backup(_hours(h), ident=f"b{h}") for h in order]
    _assert_too_old(gcloud(backups=backups), 60)


def test_max_age_zero_rejects_a_backup_of_this_minute(gcloud):
    result = gcloud(backups=[_backup(timedelta(seconds=5))], env={"MAX_AGE_HOURS": "0"})
    _assert_too_old(result, 0)


# the payload is good in the failing calls: only the exit code says that gcloud failed
def test_gcloud_failing_on_billing_fails(gcloud):
    _assert_fails(gcloud(billing_rc=1, backups=[_backup()]), "billing")


def test_gcloud_failing_on_backups_fails(gcloud):
    _assert_fails(gcloud(backups=[_backup()], backups_rc=1), "backup")


@pytest.mark.parametrize("answer", ["", "not json", '{"billingEnabled": true'])
def test_unreadable_billing_answer_fails(gcloud, answer):
    _assert_fails(gcloud(billing=answer, backups=[_backup()]), "billing")


@pytest.mark.parametrize("answer", ["", "not json", '[{"state": "READY"'])
def test_unreadable_backups_answer_fails(gcloud, answer):
    _assert_fails(gcloud(backups=answer), "backup")


@pytest.mark.parametrize("argv", [(), (PROJECT,)], ids=["no-arguments", "no-database"])
def test_missing_argument_is_a_usage_error(gcloud, argv):
    result = gcloud(argv=argv, backups=[_backup()])
    assert result.returncode != 0
    assert "usage" in result.stderr.lower(), result.stderr
    assert len(result.stderr.strip().splitlines()) == 1, result.stderr
    assert "ok:" not in result.stdout


@pytest.mark.parametrize("value", ["abc", "1.5", "-1", "48h"])
def test_max_age_hours_that_is_not_a_whole_number_fails(gcloud, value):
    result = gcloud(backups=[_backup()], env={"MAX_AGE_HOURS": value})
    assert result.returncode != 0
    assert "MAX_AGE_HOURS" in result.stderr, result.stderr
    assert len(result.stderr.strip().splitlines()) == 1, result.stderr
    assert "ok:" not in result.stdout


FORMATS = pytest.mark.parametrize("fmt", [SECONDS, MICROS], ids=["no-fraction", "fraction"])


@FORMATS
def test_fresh_snapshot_time_is_read(gcloud, fmt):
    _assert_ok(gcloud(backups=[_backup(fmt=fmt)]))


@FORMATS
def test_old_snapshot_time_is_read(gcloud, fmt):
    _assert_too_old(gcloud(backups=[_backup(_hours(49), fmt=fmt)]), 49)
