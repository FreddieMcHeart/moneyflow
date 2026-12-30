"""The months the pages count: the stored cycles, or the calendar's."""

from datetime import date

from moneyflow.core.cycles import Cycle, calendar_cycles
from moneyflow.storage import store


def cycles(conn: store.Connection, today: date) -> tuple[Cycle, ...]:
    """Old results are refused before anything else is read. With calendar months the stored cycles aren't used:
    a month with no rows has none, and it is there from its 1st day with no build."""
    stored = store.load_cycles(conn)
    settings = store.load_settings(conn)
    return calendar_cycles(settings.first_month, today) if settings.months == "calendar" else stored
