"""The gate that the environment asks for (MF-47/T1, spec sections 2 and 3). Made-up people, no connection."""

import urllib.request

import pytest

from moneyflow.api.gate import Iap, Local, gate_from_env, google_keys

AUDIENCE = "/projects/1/locations/x/services/y"
PERSON = "someone@example.com"
NO_MODE = "set MONEYFLOW_AUTH to local or iap"
NO_AUDIENCE = "MONEYFLOW_IAP_AUDIENCE is not set"
NO_PEOPLE = "MONEYFLOW_PEOPLE has no email in it"
IAP = {"MONEYFLOW_AUTH": "iap", "MONEYFLOW_IAP_AUDIENCE": AUDIENCE, "MONEYFLOW_PEOPLE": PERSON}


def _without(name):
    return {key: value for key, value in IAP.items() if key != name}


@pytest.mark.parametrize("environ,text", [
    ({}, NO_MODE),
    ({"MONEYFLOW_AUTH": ""}, NO_MODE),
    ({"MONEYFLOW_AUTH": "none"}, NO_MODE),
    ({"MONEYFLOW_AUTH": "LOCAL"}, NO_MODE),
    (_without("MONEYFLOW_IAP_AUDIENCE"), NO_AUDIENCE),
    ({**IAP, "MONEYFLOW_IAP_AUDIENCE": ""}, NO_AUDIENCE),
    ({**IAP, "MONEYFLOW_IAP_AUDIENCE": "   "}, NO_AUDIENCE),
    (_without("MONEYFLOW_PEOPLE"), NO_PEOPLE),
    ({**IAP, "MONEYFLOW_PEOPLE": ""}, NO_PEOPLE),
    ({**IAP, "MONEYFLOW_PEOPLE": " , "}, NO_PEOPLE),
], ids=["mode missing", "mode empty", "mode none", "mode in capitals", "audience missing", "audience empty",
        "audience spaces", "people missing", "people empty", "people only a comma"])
def test_an_incomplete_environment_is_refused_with_its_text(environ, text):
    with pytest.raises(ValueError) as refused:
        gate_from_env(environ)
    assert str(refused.value) == text


def test_local_gives_the_local_gate():
    assert type(gate_from_env({"MONEYFLOW_AUTH": "local"})) is Local


def test_iap_gives_the_proxy_gate_with_the_audience_the_people_and_googles_keys(monkeypatch):
    opened = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: opened.append(args))
    gate = gate_from_env({**IAP, "MONEYFLOW_PEOPLE": " Someone@Example.com , ,other@example.com "})
    assert type(gate) is Iap
    assert gate.audience == AUDIENCE
    assert gate.people == (PERSON, "other@example.com")
    assert gate.keys.load is google_keys
    assert opened == [] and gate.keys.keys == {}


def test_the_people_keep_the_order_of_the_setting_each_once_in_lower_case():
    gate = gate_from_env({**IAP, "MONEYFLOW_PEOPLE": " B@Example.com ,a@example.com, , b@example.com ,C@EXAMPLE.COM"})
    assert gate.people == ("b@example.com", "a@example.com", "c@example.com")
