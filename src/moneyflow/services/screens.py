"""Screen read service (MF-10/T1): read what one page shows and hand it to the pure screen builders in core."""

from datetime import UTC, date

from moneyflow.core import screens
from moneyflow.core.reports import CycleDays, cycle_days
from moneyflow.services.months import cycles as page_cycles
from moneyflow.storage import store

NoSuchMonth = screens.NoSuchMonth


def _summaries(conn: store.Connection, today: date) -> tuple[CycleDays, ...]:
    """The cycles as of today. Every page starts here: old results are refused before anything else is read."""
    return cycle_days(page_cycles(conn, today), today)


def _income_accounts(conn: store.Connection) -> frozenset[str]:
    """None with calendar months: no row is a salary there."""
    return frozenset() if store.load_settings(conn).months == "calendar" else store.load_income_account_ids(conn)


def _budget(
    conn: store.Connection, summaries: tuple[CycleDays, ...], today: date, *, first: str | None, last: str | None,
) -> screens.Budget:
    """The money inputs with the plan lines of the months from `first` to `last`; None is no limit on that side."""
    return screens.Budget(
        summaries=summaries, plan_lines=store.load_plan_lines(conn, first=first, last=last),
        fx_rates=store.load_official_rates(conn), today=today,
        base_currency=store.load_settings(conn).base_currency)


def _subcategories(conn: store.Connection) -> tuple[tuple[str, str, date], ...]:
    """The declared subcategories with the local day each was created."""
    return tuple((c, s, created.replace(tzinfo=UTC).astimezone().date()) for c, s, created in store.load_subcategories(conn))


def meta(conn: store.Connection, *, today: date) -> screens.Meta:
    summaries = _summaries(conn, today)
    return screens.meta(
        summaries, categories=tuple(sorted(store.load_category_names(conn))),
        category_colours=store.load_category_colours(conn), to_review_count=store.count_unresolved(conn), today=today,
        waiting_salaries=screens.waiting_salaries(store.load_waiting_rows(conn)), settings=store.load_settings(conn))


def cycle(conn: store.Connection, *, today: date, month: str | None, view: screens.View) -> screens.CycleScreen:
    summaries = _summaries(conn, today)
    month = screens.resolve_month(summaries, month)
    return screens.cycle_screen(
        _budget(conn, summaries, today, first=month, last=month), store.load_month_cells(conn, month), month, view,
        unresolved=store.load_rows(conn, month, ("unresolved",)),
        account_names=store.load_account_names(conn), income_accounts=_income_accounts(conn),
        bank_to=store.latest_bank_day(conn))


def months(conn: store.Connection, *, today: date, view: screens.View) -> screens.MonthsScreen:
    summaries = _summaries(conn, today)
    # up to the newest cycle, not the open one: a cycle that starts later has a row too
    newest = max((s.budget_month for s in summaries), default=None)
    return screens.months_screen(
        _budget(conn, summaries, today, first=None, last=newest), store.load_all_cells(conn), view)


def transactions(
    conn: store.Connection, *, today: date, month: str | None, view: screens.View, category: str | None,
    text: str | None,
) -> screens.TransactionsScreen:
    summaries = _summaries(conn, today)
    month = screens.resolve_month(summaries, month)
    account_names = store.load_account_names(conn)
    not_counted = screens.not_counted_rows(
        store.load_marked_rows(conn), screens.summary_of(summaries, month), view, category, text,
        account_names=account_names)
    return screens.transactions_screen(
        store.load_rows(conn, month, ("kept", "unresolved")), month, view, category, text,
        account_names=account_names, not_counted=not_counted,
        income_accounts=_income_accounts(conn))


def plan(conn: store.Connection, *, today: date, view: screens.View) -> screens.PlanScreen:
    return screens.plan_screen(_budget(conn, _summaries(conn, today), today, first=None, last=None), view)


def known_subcategories(conn: store.Connection) -> dict[str, set[str | None]]:
    """The subcategories each category knows, from the stored totals, plan lines and declared ones."""
    store.load_cycles(conn)  # nothing here depends on the cycles, but old results have to be refused
    return screens.known_subcategories(
        store.load_all_cells(conn), plan_lines=store.load_plan_lines(conn),
        categories=store.load_category_names(conn), subcategories=_subcategories(conn))


def categories(conn: store.Connection, *, today: date) -> screens.CategoriesScreen:
    # no amount of the plan is converted here, so no rates are read
    budget = screens.Budget(
        summaries=_summaries(conn, today), plan_lines=store.load_plan_lines(conn), fx_rates=(), today=today,
        base_currency=store.load_settings(conn).base_currency)
    return screens.categories_screen(
        budget, store.load_all_cells(conn), categories=store.load_category_names(conn),
        subcategories=_subcategories(conn))
