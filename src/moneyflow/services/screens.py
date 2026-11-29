"""Screen numbers for the web API: load one snapshot, hand it to `core.screens`. Nothing is computed here."""

from datetime import date

import psycopg

from moneyflow.core import screens
from moneyflow.core.cycles import build_cycles
from moneyflow.core.reports import month_summaries
from moneyflow.storage import db

NoSuchMonth = screens.NoSuchMonth  # raised by `core.screens`; the API maps exactly this type to 404


def load(conn: psycopg.Connection, *, today: date) -> screens.Data:
    """One read of everything the screens need; the summaries are built the way `queries.month_summary` builds them."""
    inputs = db.load_inputs(conn, today=today)
    ledger = db.load_ledger(conn)
    summaries = month_summaries(ledger, build_cycles(list(ledger), inputs), inputs)
    return screens.Data(
        ledger=ledger, plan_lines=db.load_plan_lines(conn), fx_rates=inputs.fx_rates,
        transactions={t.id: t for t in inputs.transactions}, account_names={a.id: a.name for a in inputs.accounts},
        summaries=tuple(summaries), categories=tuple(sorted(inputs.categories)), today=today)


def meta(conn: psycopg.Connection, *, today: date) -> screens.Meta:
    return screens.meta(load(conn, today=today))


def cycle(conn: psycopg.Connection, *, today: date, month: str | None, view: screens.View) -> screens.CycleScreen:
    data = load(conn, today=today)
    return screens.cycle_screen(data, screens.resolve_month(data, month), view)


def months(conn: psycopg.Connection, *, today: date, view: screens.View) -> screens.MonthsScreen:
    return screens.months_screen(load(conn, today=today), view)


def transactions(
    conn: psycopg.Connection, *, today: date, month: str | None, view: screens.View, category: str | None,
    text: str | None,
) -> screens.TransactionsScreen:
    data = load(conn, today=today)
    return screens.transactions_screen(data, screens.resolve_month(data, month), view, category, text)


def plan(conn: psycopg.Connection, *, today: date, view: screens.View) -> screens.PlanScreen:
    return screens.plan_screen(load(conn, today=today), view)


def categories(
    conn: psycopg.Connection, *, today: date, month: str | None, view: screens.View
) -> screens.CategoriesScreen:
    data = load(conn, today=today)
    return screens.categories_screen(data, screens.resolve_month(data, month), view)
