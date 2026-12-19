"""Screen read service (MF-10/T1): load one snapshot per request and hand it to the pure screen builders in core."""

from datetime import UTC, date

from moneyflow.core import screens
from moneyflow.core.cycles import build_cycles
from moneyflow.core.reports import month_summaries
from moneyflow.core.transfers import expand
from moneyflow.storage import store

NoSuchMonth = screens.NoSuchMonth


def load(conn: store.Connection, *, today: date) -> screens.Data:
    inputs = expand(store.load_inputs(conn, today=today))
    ledger = store.load_ledger(conn)
    return screens.Data(
        ledger=ledger,
        plan_lines=store.load_plan_lines(conn),
        fx_rates=inputs.fx_rates,
        transactions={t.id: t for t in inputs.transactions},
        account_names={a.id: a.name for a in inputs.accounts},
        summaries=tuple(month_summaries(ledger, build_cycles(list(ledger), inputs), inputs)),
        categories=tuple(sorted(inputs.categories)),
        category_colours=store.load_category_colours(conn),
        subcategories=tuple((c, s, created.replace(tzinfo=UTC).astimezone().date()) for c, s, created in store.load_subcategories(conn)),
        category_ruling_owner=store.load_category_ruling_owner(conn),
        today=today,
    )


def meta(conn: store.Connection, *, today: date) -> screens.Meta:
    return screens.meta(load(conn, today=today))


def cycle(conn: store.Connection, *, today: date, month: str | None, view: screens.View) -> screens.CycleScreen:
    data = load(conn, today=today)
    return screens.cycle_screen(data, screens.resolve_month(data, month), view)


def months(conn: store.Connection, *, today: date, view: screens.View) -> screens.MonthsScreen:
    return screens.months_screen(load(conn, today=today), view)


def transactions(
    conn: store.Connection, *, today: date, month: str | None, view: screens.View, category: str | None,
    text: str | None,
) -> screens.TransactionsScreen:
    data = load(conn, today=today)
    return screens.transactions_screen(data, screens.resolve_month(data, month), view, category, text)


def plan(conn: store.Connection, *, today: date, view: screens.View) -> screens.PlanScreen:
    return screens.plan_screen(load(conn, today=today), view)


def known_subcategories(conn: store.Connection, *, today: date) -> dict[str, set[str | None]]:
    """The subcategories each category knows, read from one snapshot."""
    return screens.known_subcategories(load(conn, today=today))


def categories(conn: store.Connection, *, today: date) -> screens.CategoriesScreen:
    return screens.categories_screen(load(conn, today=today))
