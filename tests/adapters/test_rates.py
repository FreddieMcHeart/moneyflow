"""The NBU official USD rate of one day. No test here opens a connection: the fetch is a fake, urllib is blocked.

Rates and answers are synthetic.
"""

import io
import json
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal
from http.client import IncompleteRead

import pytest

from moneyflow.adapters import rates
from moneyflow.core.model import FxRate

DAY = date(2026, 2, 10)
URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&date=20260210&json"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)


def nbu_row(rate="41.4567", cc="USD", day="10.02.2026") -> str:
    """One row of the answer; `rate` is the JSON text of the number."""
    return f'{{"r030": 840, "txt": "x", "rate": {rate}, "cc": "{cc}", "exchangedate": "{day}"}}'


def answer(*rows: str):
    """A fake fetch and the URLs it was asked for."""
    asked: list[str] = []

    def fetch(url: str) -> bytes:
        asked.append(url)
        return f"[{', '.join(rows)}]".encode()

    return fetch, asked


def test_the_row_of_the_day_is_read_from_the_nbu_address():
    fetch, asked = answer(nbu_row())
    found = rates.official_usd(DAY, fetch)
    assert found == FxRate("official-2026-02-10", DAY, Decimal("41.4567"), "official", "nbu")
    assert asked == [URL]


def test_the_usd_row_is_taken_among_others():
    fetch, _ = answer(nbu_row("45.0", cc="EUR"), nbu_row("41.5"))
    assert rates.official_usd(DAY, fetch).rate == Decimal("41.5")


def test_the_number_never_goes_through_float():
    fetch, _ = answer(nbu_row("41.123456789012345678"))
    assert str(rates.official_usd(DAY, fetch).rate) == "41.123456789012345678"


def test_a_whole_number_is_a_rate():
    fetch, _ = answer(nbu_row("41"))
    found = rates.official_usd(DAY, fetch).rate
    assert (type(found), found) == (Decimal, Decimal(41))


def assert_no_rate(fetch):
    with pytest.raises(rates.NoRate) as refused:
        rates.official_usd(DAY, fetch)
    assert "2026-02-10" in str(refused.value)


@pytest.mark.parametrize("body", [
    b"", b"not json", b"[", b"<html>busy</html>", b"\xff\xfe", b"[]", b"{}", b'{"message": "Wrong parameters"}',
    b"null", b"[1]", b"[null]",
], ids=repr)
def test_an_answer_with_no_row_is_no_rate(body):
    assert_no_rate(lambda url: body)


@pytest.mark.parametrize("row", [
    nbu_row(cc="EUR"),
    json.dumps({"cc": "USD", "exchangedate": "10.02.2026"}),
    nbu_row("null"), nbu_row('"41.5"'), nbu_row("true"), nbu_row("0"), nbu_row("0.0"), nbu_row("-41.5"),
    nbu_row("NaN"), nbu_row("Infinity"), nbu_row("-Infinity"),
    nbu_row(day="09.02.2026"), nbu_row(day="11.02.2026"),
], ids=["other-currency", "no-rate", "null", "text", "true", "zero", "zero-point", "negative", "nan", "infinity",
        "minus-infinity", "day-before", "day-after"])
def test_a_bad_row_is_no_rate(row):
    fetch, _ = answer(row)
    assert_no_rate(fetch)


@pytest.mark.parametrize("error", [
    OSError("down"), TimeoutError(), urllib.error.URLError("no route"),
    urllib.error.HTTPError(URL, 503, "busy", None, None), IncompleteRead(b""),
], ids=lambda e: type(e).__name__)
def test_a_network_error_is_no_rate(error):
    def fetch(url: str) -> bytes:
        raise error

    assert_no_rate(fetch)


def test_the_default_fetch_reads_with_a_30_s_timeout(monkeypatch):
    opened = []

    def urlopen(url, data=None, timeout=None, **kwargs):
        opened.append((getattr(url, "full_url", url), timeout))
        return io.BytesIO(f"[{nbu_row()}]".encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert rates.official_usd(DAY).rate == Decimal("41.4567")
    assert opened == [(URL, 30)]


def test_the_default_fetch_with_no_network_is_no_rate(monkeypatch):
    def urlopen(*args, **kwargs):
        raise urllib.error.URLError("blocked")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(rates.NoRate, match="2026-02-10"):
        rates.official_usd(DAY)
