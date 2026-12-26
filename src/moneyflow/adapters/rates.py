"""The USD rates of one day: the NBU official one and Monobank's sell rate."""

import json
import urllib.request
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from http.client import HTTPException

from moneyflow.core.model import BalanceRate, FxRate

_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&date={:%Y%m%d}&json"
_SELL_URL = "https://api.monobank.ua/bank/currency"
_USD, _UAH = 840, 980  # ISO 4217 numbers, as Monobank names currencies
_TIMEOUT_S = 30


class NoRate(ValueError):
    """No rate of a day could be read; the message carries the date only."""

    def __init__(self, day: date) -> None:
        super().__init__(f"no USD rate for {day.isoformat()}")


def fetch_url(url: str) -> bytes:
    """The one place that opens a connection."""
    with urllib.request.urlopen(url, timeout=_TIMEOUT_S) as response:
        return response.read()


def _read(url: str, day: date, fetch: Callable[[str], bytes]) -> object:
    """The parsed answer of `url`, its numbers as Decimal."""
    try:
        # NaN and Infinity stay floats, so only a written number is a Decimal
        return json.loads(fetch(url), parse_float=Decimal, parse_int=Decimal)
    except (OSError, HTTPException, ValueError) as error:
        raise NoRate(day) from error


def official_usd(day: date, fetch: Callable[[str], bytes] = fetch_url) -> FxRate:
    """The official USD rate of `day` as the row to store."""
    rate = _usd_rate(_read(_URL.format(day), day, fetch), day)
    if rate is None:
        raise NoRate(day)
    return FxRate(f"official-{day.isoformat()}", day, rate, "official", "nbu")


def monobank_sell(day: date, fetch: Callable[[str], bytes] = fetch_url) -> FxRate:
    """Monobank's sell rate of now as the `sell` row of `day`; NoRate when it can't be read."""
    rate = _sell_rate(_read(_SELL_URL, day, fetch))
    if rate is None:
        raise NoRate(day)
    return FxRate(f"sell-{day.isoformat()}", day, rate, "sell", "bank-currency")


def balance_rate(day: date, fetch: Callable[[str], bytes] = fetch_url) -> BalanceRate:
    """The official USD rate of `day` as balances are valued with it, to 4 decimals."""
    return BalanceRate("USD", official_usd(day, fetch).rate.quantize(Decimal("0.0001")), day)


def _rows(answer: object) -> list[dict]:
    return [row for row in answer if isinstance(row, dict)] if isinstance(answer, list) else []


def _positive(value: object) -> Decimal | None:
    return value if isinstance(value, Decimal) and value > 0 else None


def _sell_rate(answer: object) -> Decimal | None:
    """The positive sell rate of the USD to UAH row."""
    for row in _rows(answer):
        if (row.get("currencyCodeA"), row.get("currencyCodeB")) == (_USD, _UAH):
            return _positive(row.get("rateSell"))
    return None


def _usd_rate(answer: object, day: date) -> Decimal | None:
    """The positive rate of the USD row; a row that names another date is not one."""
    asked = f"{day:%d.%m.%Y}"
    for row in _rows(answer):
        if row.get("cc") == "USD" and row.get("exchangedate", asked) == asked:
            rate = _positive(row.get("rate"))
            if rate is not None:
                return rate
    return None
