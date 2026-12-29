"""The settings the tests of MF-50/T3 share, and how one is put into a store."""

from decimal import Decimal

from moneyflow.core.model import Settings
from moneyflow.storage import store

CALENDAR_MESSAGE = "months follow the calendar here, a row can't be given a month"


def in_currency(base: str, *, step: str = "5") -> Settings:
    return Settings(base, "salary", None, Decimal(step))


def by_calendar(first_month: str, base: str = "UAH") -> Settings:
    return Settings(base, "calendar", first_month, Decimal(5))


def put_settings(conn, settings: Settings) -> None:
    conn.db.build_state.replace_one({"_id": "settings"}, store.settings_document(settings), upsert=True)
