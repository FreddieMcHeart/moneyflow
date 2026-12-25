"""The command line and the logs (MF-53/T4, spec section 5). uvicorn is patched, no database is read."""

import json

import pytest
import uvicorn

from moneyflow import __main__ as cli

WORD = "zebraquill"
DB = "mongodb://127.0.0.1:1/unused_test"
CLOUD = ("K_SERVICE", "CLOUD_RUN_JOB")


@pytest.fixture(autouse=True)
def not_in_the_cloud(monkeypatch):
    for name in (*CLOUD, "MONEYFLOW_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


def test_uvicorns_access_log_is_off(monkeypatch):
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setenv("MONEYFLOW_AUTH", "local")
    assert cli.main(["serve", "--db", DB]) == 0
    assert [kwargs.get("access_log") for kwargs in calls] == [False]


def _break(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError(WORD)

    monkeypatch.setattr(cli.store, "migrate", fail)
    monkeypatch.setattr(cli.store, "connect", fail)


@pytest.mark.parametrize("command", ["migrate", "rebuild"])
@pytest.mark.parametrize("setting", CLOUD)
def test_a_command_that_breaks_in_the_cloud_writes_one_line(monkeypatch, capsys, caplog, setting, command):
    _break(monkeypatch)
    monkeypatch.setenv(setting, "made-up")
    try:
        ended = cli.main([command, "--db", DB])
    except RuntimeError:
        ended = "the error went up"
    assert ended == 1
    written = capsys.readouterr()
    out = (written.out + written.err).splitlines()
    assert len(out) == 1, out
    assert WORD not in out[0] and WORD not in caplog.text
    line = json.loads(out[0])
    assert (line["severity"], line["error"]) == ("ERROR", "RuntimeError")
    assert any(step.startswith("moneyflow/__main__.py:") for step in line["at"]), line


@pytest.mark.parametrize("command", ["migrate", "rebuild"])
def test_a_command_that_breaks_on_the_mac_keeps_its_traceback(monkeypatch, command):
    _break(monkeypatch)
    with pytest.raises(RuntimeError, match=WORD):
        cli.main([command, "--db", DB])
