"""`./local.sh` never opens a cloud database (MF-53/T1, spec section 2). Fake runner, fake docker, no connection."""

import pytest

from moneyflow.storage import mongo
from tests.tools.test_local import Runner, _built_root
from tools import local

CLOUD = "mongodb://x.firestore.goog:443/moneyflow?authMechanism=MONGODB-OIDC&tls=true"
REFUSED = "the local app doesn't open a cloud database, use its address"


@pytest.mark.parametrize("command", ["up", "web", "refresh", "status", "stop"])
def test_a_cloud_url_in_env_is_refused(command, tmp_path, monkeypatch, capsys):
    root = _built_root(tmp_path)
    with open(root / ".env", "a") as env:
        env.write(f"\nMF_MONGO_URL={CLOUD}\n")
    docker = tmp_path / "bin" / "docker"  # only to be found on PATH: the runner is fake
    docker.parent.mkdir()
    docker.write_text("#!/bin/sh\nexit 1\n")
    docker.chmod(0o755)
    monkeypatch.setenv("PATH", str(docker.parent))
    monkeypatch.delenv("MF_MONGO_URL", raising=False)
    monkeypatch.delenv("MF_COMPOSE", raising=False)
    asked = []

    def opened(url, **kwargs):
        asked.append("client")
        raise ConnectionError("no connection in a test")

    monkeypatch.setattr(mongo, "MongoClient", opened)
    runner = Runner()

    code = local.main([command], root=root, runner=runner)

    assert (code, runner.calls, asked) == (2, [], [])
    output = capsys.readouterr()
    assert REFUSED in output.out + output.err
    assert "firestore.goog" not in output.out + output.err


@pytest.mark.parametrize("command", ["up", "refresh", "status", "stop"])
def test_a_cloud_url_in_the_environment_is_refused(command, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MF_MONGO_URL", CLOUD)
    monkeypatch.setattr(mongo, "MongoClient", _no_client)
    runner = Runner()

    assert local.main([command], root=_built_root(tmp_path), runner=runner) == 2
    assert runner.calls == []
    assert REFUSED in capsys.readouterr().err


def _no_client(*args, **kwargs):
    raise AssertionError("a database client was opened")


def test_web_takes_its_url_from_env_file_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("MF_MONGO_URL", CLOUD)
    runner = Runner()

    assert local.main(["web"], root=_built_root(tmp_path), runner=runner) == 0
    assert runner.calls and "firestore.goog" not in str(vars(runner))


def test_web_on_fake_data_does_not_look_at_the_url(tmp_path):
    root = _built_root(tmp_path)
    with open(root / ".env", "a") as env:
        env.write(f"\nMF_MONGO_URL={CLOUD}\n")
    runner = Runner()

    assert local.main(["web", "--mock"], root=root, runner=runner) == 0
    assert runner.calls


@pytest.mark.parametrize("args", [["--db", CLOUD], ["--db=" + CLOUD], ["--d", CLOUD]], ids=["two words", "one word", "short"])
def test_refresh_refuses_a_cloud_url_in_its_options(args, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mongo, "MongoClient", _no_client)
    runner = Runner()

    assert local.main(["refresh", *args], root=_built_root(tmp_path), runner=runner) == 2
    assert runner.calls == []
    assert REFUSED in capsys.readouterr().err
