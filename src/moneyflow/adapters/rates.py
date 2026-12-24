"""The NBU official USD rate of one day."""

import json
import urllib.request
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from http.client import HTTPException

from moneyflow.core.model import FxRate

_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&date={:%Y%m%d}&json"
_TIMEOUT_S = 30


class NoRate(ValueError):
    """No official rate of a day could be read; the message carries the date only."""

    def __init__(self, day: date) -> None:
        super().__init__(f"no official USD rate for {day.isoformat()}")


def fetch_url(url: str) -> bytes:
    """The one place that opens a connection."""
    with urllib.request.urlopen(url, timeout=_TIMEOUT_S) as response:
        return response.read()


def official_usd(day: date, fetch: Callable[[str], bytes] = fetch_url) -> FxRate:
    """The official USD rate of `day` as the row to store."""
    try:
        # NaN and Infinity stay floats, so only a written number is a Decimal
        answer = json.loads(fetch(_URL.format(day)), parse_float=Decimal, parse_int=Decimal)
    except (OSError, HTTPException, ValueError) as error:
        raise NoRate(day) from error
    rate = _usd_rate(answer, day)
    if rate is None:
        raise NoRate(day)
    return FxRate(f"official-{day.isoformat()}", day, rate, "official", "nbu")


def _usd_rate(answer: object, day: date) -> Decimal | None:
    """The positive rate of the USD row; a row that names another date is not one."""
    asked = f"{day:%d.%m.%Y}"
    for row in answer if isinstance(answer, list) else ():
        if isinstance(row, dict) and row.get("cc") == "USD" and row.get("exchangedate", asked) == asked:
            rate = row.get("rate")
            if isinstance(rate, Decimal) and rate > 0:
                return rate
    return None
