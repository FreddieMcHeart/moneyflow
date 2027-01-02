"""Google's proof in front of /api (MF-47/T1, spec section 2). Made-up people and keys, no connection."""

import asyncio
import base64
import hashlib
import hmac
import io
import json
import logging
import time
import urllib.request
from datetime import datetime

import jwt
import jwt.api_jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from moneyflow.api.gate import GateMiddleware, Iap, Keys, google_keys

AUDIENCE = "/projects/1/locations/x/services/y"
ISSUER = "https://cloud.google.com/iap"
PERSON = "someone@example.com"
STRANGER = "stranger@example.com"
HEADER = "x-goog-iap-jwt-assertion"
KEYS_URL = "https://www.gstatic.com/iap/verify/public_key-jwk"
SIGN_IN = {"detail": "sign in", "code": "sign_in"}
NO_ACCESS = {"detail": "no access", "code": "no_access"}
CANT_CHECK = {"detail": "sign-in can't be checked now", "code": "sign_in_unchecked"}
NOW = int(time.time())
DAY = 86_400
MISSING = object()

KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


@pytest.fixture(autouse=True)
def still_time(monkeypatch):
    """The clock of the proof checks stands at NOW, so the edges of the skew are exact."""

    class Still(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(NOW, tz)

    monkeypatch.setattr(jwt.api_jwt, "datetime", Still)
    monkeypatch.setattr(time, "time", lambda: float(NOW))


@pytest.fixture(autouse=True)
def no_connection(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a connection")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


class Google:
    """The loader and the clock given to `Keys`: counts the loads, gives `keys` or raises `error`."""

    def __init__(self, keys=None, error=None):
        self.keys = {"k1": KEY.public_key()} if keys is None else keys
        self.error, self.loads, self.at = error, 0, 1_000_000.0

    def load(self):
        self.loads += 1
        if self.error:
            raise self.error
        return dict(self.keys)

    def now(self):
        return self.at


def _gate(google):
    return Iap(AUDIENCE, (PERSON,), Keys(google.load, google.now))


def _proof(key=KEY, kid="k1", algorithm="ES256", **changed):
    claims = {"aud": AUDIENCE, "iss": ISSUER, "iat": NOW - 10, "exp": NOW + 600, "email": PERSON} | changed
    claims = {name: value for name, value in claims.items() if value is not MISSING}
    return jwt.encode(claims, key, algorithm=algorithm, headers={} if kid is None else {"kid": kid})


def _hs256_with_the_public_key():
    """Made by hand: PyJWT itself refuses to sign with a PEM as the secret."""

    def part(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=")

    pem = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    claims = {"aud": AUDIENCE, "iss": ISSUER, "iat": NOW - 10, "exp": NOW + 600, "email": PERSON}
    head = part(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "k1"}).encode())
    signed = head + b"." + part(json.dumps(claims).encode())
    return (signed + b"." + part(hmac.new(pem, signed, hashlib.sha256).digest())).decode()


async def _call(gate, headers):
    """One request to /api/meta through the middleware: (status, body, `who` seen by the app)."""
    seen, sent = [], []

    async def app(scope, receive, send):
        seen.append(getattr(Request(scope).state, "who", None))
        await PlainTextResponse("ran")(scope, receive, send)

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    raw = [(b"host", b"app.example")] + [(name.encode(), value.encode()) for name, value in headers]
    scope = {"type": "http", "method": "GET", "scheme": "https", "path": "/api/meta", "raw_path": b"/api/meta",
             "root_path": "", "query_string": b"", "headers": raw}
    await GateMiddleware(app, gate)(scope, receive, send)
    body = b"".join(message.get("body", b"") for message in sent[1:])
    return sent[0]["status"], json.loads(body) if body.startswith(b"{") else body.decode(), seen[0] if seen else None


def _ask(gate, token):
    return asyncio.run(_call(gate, [(HEADER, token)]))


def _in(who=PERSON):
    return 200, "ran", who


REFUSED = (401, SIGN_IN, None)


# ---------------------------------------------------------------- a good proof


@pytest.mark.parametrize("changed", [{}, {"email_verified": True}, {"email": "Someone@Example.com"}],
                         ids=["no-email_verified", "email_verified", "email-in-capitals"])
def test_a_good_proof_passes_as_the_email_in_lower_case(changed):
    assert _ask(_gate(Google()), _proof(**changed)) == _in()


@pytest.mark.parametrize("claim, seconds, answer", [
    ("exp", -29, _in()), ("exp", -31, REFUSED), ("iat", 29, _in()), ("iat", 31, REFUSED),
], ids=["exp-29s-ago", "exp-31s-ago", "iat-29s-ahead", "iat-31s-ahead"])
def test_thirty_seconds_of_clock_skew(claim, seconds, answer):
    assert _ask(_gate(Google()), _proof(**{claim: NOW + seconds})) == answer


# ---------------------------------------------------------------- refused


BAD = {
    "no-header": lambda: [],
    "empty-header": lambda: [(HEADER, "")],
    "junk": lambda: [(HEADER, "zzqx-not.zzqx-a.zzqx-proof")],
    "two-headers-one-good": lambda: [(HEADER, _proof()), (HEADER, "zzqx-not.zzqx-a.zzqx-proof")],
    "two-headers-both-good": lambda: [(HEADER, _proof()), (HEADER, _proof(exp=NOW + 601))],
    "another-key-same-kid": lambda: [(HEADER, _proof(key=OTHER_KEY))],
    "hs256-with-the-public-key": lambda: [(HEADER, _hs256_with_the_public_key())],
    "alg-none": lambda: [(HEADER, _proof(key=None, algorithm="none"))],
    "wrong-aud": lambda: [(HEADER, _proof(aud=AUDIENCE + "z"))],
    "wrong-iss": lambda: [(HEADER, _proof(iss="https://accounts.example.com"))],
    "no-kid": lambda: [(HEADER, _proof(kid=None))],
    "unknown-kid": lambda: [(HEADER, _proof(kid="k9"))],
    "no-aud": lambda: [(HEADER, _proof(aud=MISSING))],
    "no-iss": lambda: [(HEADER, _proof(iss=MISSING))],
    "no-exp": lambda: [(HEADER, _proof(exp=MISSING))],
    "no-iat": lambda: [(HEADER, _proof(iat=MISSING))],
    "no-email": lambda: [(HEADER, _proof(email=MISSING))],
    "email-not-a-string": lambda: [(HEADER, _proof(email=[PERSON]))],
    "empty-email": lambda: [(HEADER, _proof(email=""))],
    "email_verified-false": lambda: [(HEADER, _proof(email_verified=False))],
    "only-the-email-header": lambda: [("x-goog-authenticated-user-email", "accounts.google.com:" + PERSON)],
    "proof-in-authorization": lambda: [("authorization", "Bearer " + _proof())],
    "proof-in-a-cookie": lambda: [("cookie", "GCP_IAP_AUTH_TOKEN=" + _proof())],
}


@pytest.mark.parametrize("case", BAD)
def test_anything_but_a_good_proof_is_asked_to_sign_in(case):
    assert asyncio.run(_call(_gate(Google()), BAD[case]())) == REFUSED


@pytest.mark.parametrize("case", BAD)
def test_the_reason_is_logged_without_the_proof_or_the_email(case, caplog):
    caplog.set_level(logging.DEBUG)
    headers = BAD[case]()
    asyncio.run(_call(_gate(Google()), headers))

    ours = [record for record in caplog.records if record.name == "moneyflow.api.gate"]
    assert len(ours) == 1 and ours[0].getMessage().strip()
    secrets = [PERSON]
    for name, value in headers:
        if name in (HEADER, "authorization", "cookie"):
            token = value.rpartition(" ")[2].rpartition("=")[2]
            secrets += [piece for piece in (token, *token.split(".")) if piece]
    formatter = logging.Formatter()
    logged = "\n".join(formatter.format(record) + repr(record.__dict__) for record in caplog.records).lower()
    assert [secret for secret in secrets if secret.lower() in logged] == []


def _reason(headers, caplog):
    caplog.clear()
    asyncio.run(_call(_gate(Google()), headers))
    [record] = [record for record in caplog.records if record.name == "moneyflow.api.gate"]
    return record.getMessage()


def test_a_wrong_aud_and_an_expired_proof_are_logged_with_different_reasons(caplog):
    wrong_aud = _reason([(HEADER, _proof(aud=AUDIENCE + "z"))], caplog)
    expired = _reason([(HEADER, _proof(exp=NOW - 600))], caplog)

    assert "InvalidAudienceError" in wrong_aud
    assert "ExpiredSignatureError" in expired


def test_the_text_of_an_error_is_not_logged(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    token = _proof()

    def decode(*args, **kwargs):
        raise ValueError(f"{PERSON} {token}")

    monkeypatch.setattr(jwt, "decode", decode)
    assert _ask(_gate(Google()), token) == REFUSED

    formatter = logging.Formatter()
    logged = "\n".join(formatter.format(record) + repr(record.__dict__) for record in caplog.records)
    assert "ValueError" in logged
    assert PERSON not in logged and token not in logged


def test_a_good_proof_of_a_person_not_on_the_list_is_no_access():
    assert _ask(_gate(Google()), _proof(email=STRANGER)) == (403, NO_ACCESS, None)


@pytest.mark.parametrize("changed", [{"key": OTHER_KEY}, {"exp": NOW - 600}, {"aud": "other"}],
                         ids=["wrong-key", "expired", "wrong-aud"])
def test_a_bad_proof_of_a_person_not_on_the_list_is_asked_to_sign_in(changed):
    assert _ask(_gate(Google()), _proof(email=STRANGER, **changed)) == REFUSED


# ---------------------------------------------------------------- Google's keys


def test_the_first_get_loads_once_and_gives_the_key():
    google = Google()
    key = Keys(google.load, google.now).get("k1")
    assert (google.loads, key) == (1, google.keys["k1"])


@pytest.mark.parametrize("later, loads", [(0, 1), (DAY - 1, 1), (DAY + 1, 2)],
                         ids=["at-once", "a-day-less-1s", "a-day-and-1s"])
def test_a_known_kid_loads_again_only_when_the_keys_are_older_than_a_day(later, loads):
    google = Google()
    gate = _gate(google)
    first = _ask(gate, _proof())
    google.at += later
    assert (first, _ask(gate, _proof()), google.loads) == (_in(), _in(), loads)


@pytest.mark.parametrize("later, answer, loads", [(59, REFUSED, 1), (60, _in(), 2)], ids=["59s", "60s"])
def test_an_unknown_kid_loads_again_at_most_once_a_minute(later, answer, loads):
    google = Google()
    gate = _gate(google)
    first = _ask(gate, _proof())
    google.keys["k2"] = OTHER_KEY.public_key()
    google.at += later
    assert (first, _ask(gate, _proof(key=OTHER_KEY, kid="k2")), google.loads) == (_in(), answer, loads)


def test_a_second_unknown_kid_within_a_minute_does_not_load():
    google = Google()
    gate = _gate(google)
    _ask(gate, _proof())
    google.at += 60
    first = _ask(gate, _proof(kid="k8"))
    google.at += 59
    assert (first, _ask(gate, _proof(kid="k9")), google.loads) == (REFUSED, REFUSED, 2)


def test_keys_that_no_longer_hold_a_kid_refuse_it():
    google = Google()
    gate = _gate(google)
    first = _ask(gate, _proof())
    google.keys = {"k2": OTHER_KEY.public_key()}
    google.at += DAY + 1
    assert (first, _ask(gate, _proof()), google.loads) == (_in(), REFUSED, 2)


FAILURES = [OSError("no network"), ValueError("not JSON")]


@pytest.mark.parametrize("error", FAILURES, ids=["network", "bad-json"])
def test_a_failed_load_keeps_the_old_keys_and_counts_for_the_minute(error):
    google = Google()
    gate = _gate(google)
    first = _ask(gate, _proof())
    google.error = error
    google.at += DAY + 1
    failed = _ask(gate, _proof()), google.loads
    google.at += 59
    soon = _ask(gate, _proof()), _ask(gate, _proof(kid="k9")), google.loads
    google.at += 1
    later = _ask(gate, _proof()), google.loads
    assert (first, failed, soon, later) == (_in(), (_in(), 2), (_in(), REFUSED, 2), (_in(), 3))


@pytest.mark.parametrize("error", FAILURES, ids=["network", "bad-json"])
def test_no_keys_at_all_is_503_and_the_next_try_is_a_minute_later(error):
    google = Google(error=error)
    gate = _gate(google)
    cant = (503, CANT_CHECK, None)
    first = _ask(gate, _proof()), google.loads
    google.at += 59
    soon = _ask(gate, _proof()), google.loads
    google.at += 1
    google.error = None
    later = _ask(gate, _proof()), google.loads
    assert (first, soon, later) == ((cant, 1), (cant, 1), (_in(), 2))


def test_many_requests_at_once_with_an_unknown_kid_load_once():
    google = Google()
    gate = _gate(google)
    token = _proof(kid="k9")

    async def together():
        return await asyncio.gather(*(_call(gate, [(HEADER, token)]) for _ in range(20)))

    assert (asyncio.run(together()), google.loads) == ([REFUSED] * 20, 1)


# ---------------------------------------------------------------- the only function that connects


def _answering(monkeypatch, body):
    """urlopen answers with `body`; returns what it was called with: (address, timeout)."""
    opened = []

    def urlopen(url, data=None, timeout=None, **kwargs):
        opened.append((getattr(url, "full_url", url), timeout))
        return io.BytesIO(body)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return opened


def test_google_keys_reads_the_key_set_with_a_timeout(monkeypatch):
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(KEY.public_key()))
    other = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(OTHER_KEY.public_key()))
    body = json.dumps({"keys": [jwk | {"kid": "k1", "alg": "ES256"}, other | {"kid": "k2", "alg": "ES256"}]})
    opened = _answering(monkeypatch, body.encode())

    keys = google_keys()

    assert (opened, sorted(keys)) == ([(KEYS_URL, 5)], ["k1", "k2"])
    for kid, key in (("k1", KEY), ("k2", OTHER_KEY)):
        token = _proof(key=key, kid=kid)
        assert jwt.decode(token, keys[kid], algorithms=["ES256"], audience=AUDIENCE)["email"] == PERSON


@pytest.mark.parametrize("body", [
    b"<html>nope</html>", b"", b"[]", b"{}", b'{"keys": []}', b'{"keys": "x"}', b'{"keys": [1]}',
], ids=["html", "empty", "a-list", "no-keys", "no-key-in-it", "keys-not-a-list", "key-not-an-object"])
def test_an_answer_that_is_not_a_key_set_is_a_value_error(monkeypatch, body):
    _answering(monkeypatch, body)
    with pytest.raises(ValueError):
        google_keys()
