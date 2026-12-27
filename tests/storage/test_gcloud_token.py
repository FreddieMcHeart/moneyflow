"""The sign-in of the cloud database (MF-53/T1, spec section 2). `gcloud` is a small script put on PATH."""

import subprocess
from urllib.parse import urlsplit

import pytest
from pymongo import MongoClient

from moneyflow.storage import mongo
from moneyflow.storage.gcloud_token import GcloudToken

SIGNED_OUT = "gcloud isn't signed in, run: gcloud auth login"
OIDC = "mongodb://x.firestore.goog:443/moneyflow?authMechanism=MONGODB-OIDC&tls=true"


@pytest.fixture
def path(tmp_path, monkeypatch):
    """An empty directory that is the whole PATH."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", str(folder))
    return folder


def _gcloud(folder, body):
    script = folder / "gcloud"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)


def _refusal():
    with pytest.raises(mongo.SignInFailed) as raised:
        GcloudToken().fetch(None)
    return str(raised.value)


def test_fetch_returns_the_token_without_the_newline(path, tmp_path):
    asked = tmp_path / "asked"
    _gcloud(path, f'echo "$@" > "{asked}"\necho made-up-token')
    assert GcloudToken().fetch(None).access_token == "made-up-token"
    assert asked.read_text() == "auth print-access-token\n"


def test_a_missing_gcloud_is_said(path):
    assert _refusal() == "gcloud isn't installed"


def test_a_signed_out_gcloud_is_said_without_its_stderr(path):
    _gcloud(path, "echo zzgcloudstderr >&2\necho made-up-token\nexit 1")
    assert _refusal() == SIGNED_OUT


def test_no_output_is_signed_out(path):
    _gcloud(path, "echo")
    assert _refusal() == SIGNED_OUT


def test_a_hanging_gcloud_is_given_up_after_30_seconds(path, monkeypatch):
    _gcloud(path, "exec /bin/sleep 40")
    asked = []
    run = subprocess.run

    def soon(*args, **kwargs):
        asked.append(kwargs.get("timeout"))
        return run(*args, **{**kwargs, "timeout": 0.5})

    monkeypatch.setattr(subprocess, "run", soon)
    _refusal()
    assert asked == [30]


@pytest.fixture
def opened(monkeypatch):
    """The keyword arguments of the client `_client` builds; no real client is made."""
    seen = []
    monkeypatch.setattr(mongo, "MongoClient", lambda url, **kwargs: seen.append(kwargs))

    def open_client(url):
        mongo._client.__wrapped__(url)
        return seen[-1].get("authMechanismProperties", {})

    return open_client


def test_oidc_without_environment_gets_the_callback(opened):
    assert isinstance(opened(OIDC).get("OIDC_CALLBACK"), GcloudToken)


def test_oidc_with_environment_gets_no_callback(opened):
    assert "OIDC_CALLBACK" not in opened(OIDC + "&authMechanismProperties=ENVIRONMENT:gcp,TOKEN_RESOURCE:FIRESTORE")


def test_a_local_url_gets_no_callback(opened):
    assert "OIDC_CALLBACK" not in opened("mongodb://127.0.0.1:1/unused_test?directConnection=true")


@pytest.mark.parametrize("url", [
    "mongodb://db.example.com/moneyflow?authMechanism=MONGODB-OIDC&tls=true",
    "mongodb://x.firestore.goog:443,db.example.com/moneyflow?authMechanism=MONGODB-OIDC&tls=true",
    "mongodb://x.firestore.goog:443/moneyflow?authMechanism=MONGODB-OIDC",
    "mongodb://x.firestore.goog:443/moneyflow?authMechanism=MONGODB-OIDC&tls=false",
], ids=["another host", "one more host", "no tls", "tls off"])
def test_the_token_goes_only_to_firestore_over_tls(opened, url):
    with pytest.raises(mongo.SignInFailed, match="only to a Firestore address with tls=true"):
        opened(url)


def test_a_real_client_passes_the_refusal_on(path, store_url):
    _gcloud(path, "exit 1")
    parts = urlsplit(store_url)  # this sign-in refuses a URL with a password, and the Firestore test URL has one
    url = parts._replace(netloc=parts.netloc.rpartition("@")[2]).geturl()
    client = MongoClient(url, authMechanism="MONGODB-OIDC", authMechanismProperties={"OIDC_CALLBACK": GcloudToken()})
    with client, pytest.raises(mongo.SignInFailed, match="gcloud auth login"):
        client.admin.command("ping")
