"""Screen read service (MF-10/T1): load one snapshot per request and hand it to the pure screen builders in core.

STUB: every function returns a neutral value of its declared type; the real bodies follow the tests.
"""

from datetime import date

import psycopg

from moneyflow.core import screens

NoSuchMonth = screens.NoSuchMonth

_NONE = date.min


def load(conn: psycopg.Connection, *, today: date) -> screens.Data:
    return screens.Data(ledger=(), plan_lines=(), fx_rates=(), transactions={}, account_names={}, summaries=(),
                        categories=(), today=_NONE)


def meta(conn: psycopg.Connection, *, today: date) -> screens.Meta:
    return screens.Meta(months=(), open_month=None, categories=(), to_review_count=0, today=_NONE)


def cycle(conn: psycopg.Connection, *, today: date, month: str | None, view: screens.View) -> screens.CycleScreen:
    zero = screens.ZERO
    return screens.CycleScreen(
        headline=screens.Headline("", _NONE, None, False, None, None, None),
        stats=screens.Stats(zero, 0, zero, 0, zero, None, zero, None, ),
        categories=(), pie=(), coming_up=(), to_review=())


def months(conn: psycopg.Connection, *, today: date, view: screens.View) -> screens.MonthsScreen:
    zero = screens.ZERO
    return screens.MonthsScreen(
        averages=screens.Averages(zero, zero, zero, zero, 0), overview=(), history=screens.History((), ()))


def transactions(
    conn: psycopg.Connection, *, today: date, month: str | None, view: screens.View, category: str | None,
    text: str | None,
) -> screens.TransactionsScreen:
    return screens.TransactionsScreen(month="", to_review=(), groups=())


def plan(conn: psycopg.Connection, *, today: date, view: screens.View) -> screens.PlanScreen:
    return screens.PlanScreen(months=(), categories=(), total=())


def categories(
    conn: psycopg.Connection, *, today: date, month: str | None, view: screens.View
) -> screens.CategoriesScreen:
    return screens.CategoriesScreen(month="", categories=())
