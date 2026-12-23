"""The NBU official USD rate of one day."""

import urllib.request  # noqa: F401  (the real fetch opens its connection through it)
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from moneyflow.core.model import FxRate


class NoRate(ValueError):
    """No official rate of a day could be read; the message carries the date."""


def fetch_url(url: str) -> bytes:
    """The one place that opens a connection."""
    return b""  # stub


def official_usd(day: date, fetch: Callable[[str], bytes] = fetch_url) -> FxRate:
    """The official USD rate of `day` as the row to store."""
    return FxRate("", day, Decimal(0), "official", "nbu")  # stub
