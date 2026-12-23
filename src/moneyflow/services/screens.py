"""Screen read service (MF-10/T1): load one snapshot per request and hand it to the pure screen builders in core."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date

from moneyflow.core import screens
from moneyflow.core.cycles import build_cycles
from moneyflow.core.model import FxRate, Ledger, LedgerEntry, PlanLine, Transaction
from moneyflow.core.reports import MonthSummary, month_summaries
from moneyflow.core.totals import month_totals
from moneyflow.core.transfers import expand
from moneyflow.storage import store

NoSuchMonth = screens.NoSuchMonth


@dataclass(frozen=True)
class Loaded:
    """Everything the store holds for the pages, read for one request."""

    ledger: Ledger
    plan_lines: tuple[PlanLine, ...]
    fx_rates: tuple[FxRate, ...]
    transactions: Mapping[str, Transaction]
    account_names: Mapping[str, str]
    summaries: tuple[MonthSummary, ...]
    categories: tuple[str, ...]
    category_colours: Mapping[str, str]
    subcategories: tuple[tuple[str, str, date], ...]
    category_ruling_owner: Mapping[str, str]  # transaction id to created_by of its category ruling
    today: date


def load(conn: store.Connection, *, today: date) -> Loaded:
    inputs = expand(store.load_inputs(conn, today=today))
    ledger = store.load_ledger(conn)
    return Loaded(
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


def _budget(data: Loaded) -> screens.Budget:
    return screens.Budget(summaries=data.summaries, plan_lines=data.plan_lines, fx_rates=data.fx_rates, today=data.today)


def _rows(data: Loaded, month: str, statuses: tuple[str, ...]) -> tuple[screens.StoredRow, ...]:
    parts = Counter(e.transaction_id for e in data.ledger)

    def stored(e: LedgerEntry) -> screens.StoredRow:
        t = data.transactions[e.transaction_id]
        return screens.StoredRow(
            entry=e, description=t.description, comment=t.comment, mcc=t.mcc,
            whole_row=parts[e.transaction_id] == 1 and e.part == 0,
            ruling_owner=data.category_ruling_owner.get(e.transaction_id),
        )

    return tuple(stored(e) for e in data.ledger if e.budget_month == month and e.status in statuses)


def meta(conn: store.Connection, *, today: date) -> screens.Meta:
    data = load(conn, today=today)
    return screens.meta(
        data.summaries, categories=data.categories, category_colours=data.category_colours,
        to_review_count=sum(1 for e in data.ledger if e.status == "unresolved"), today=today)


def cycle(conn: store.Connection, *, today: date, month: str | None, view: screens.View) -> screens.CycleScreen:
    data = load(conn, today=today)
    month = screens.resolve_month(data.summaries, month)
    return screens.cycle_screen(
        _budget(data), month_totals(data.ledger).get(month, ()), month, view,  # BRIDGE T3-P1
        unresolved=_rows(data, month, ("unresolved",)),  # BRIDGE T3-P1
        account_names=data.account_names,
        bank_to=max((t.date for t in data.transactions.values() if t.source == "bank"), default=None))


def months(conn: store.Connection, *, today: date, view: screens.View) -> screens.MonthsScreen:
    data = load(conn, today=today)
    return screens.months_screen(_budget(data), month_totals(data.ledger), view)  # BRIDGE T3-P1


def transactions(
    conn: store.Connection, *, today: date, month: str | None, view: screens.View, category: str | None,
    text: str | None,
) -> screens.TransactionsScreen:
    data = load(conn, today=today)
    month = screens.resolve_month(data.summaries, month)
    return screens.transactions_screen(
        _rows(data, month, ("kept", "unresolved")), month, view, category, text,  # BRIDGE T3-P1
        account_names=data.account_names)


def plan(conn: store.Connection, *, today: date, view: screens.View) -> screens.PlanScreen:
    return screens.plan_screen(_budget(load(conn, today=today)), view)


def known_subcategories(conn: store.Connection, *, today: date) -> dict[str, set[str | None]]:
    """The subcategories each category knows, read from one snapshot."""
    data = load(conn, today=today)
    return screens.known_subcategories(
        month_totals(data.ledger), plan_lines=data.plan_lines, categories=data.categories,  # BRIDGE T3-P1
        subcategories=data.subcategories)


def categories(conn: store.Connection, *, today: date) -> screens.CategoriesScreen:
    data = load(conn, today=today)
    return screens.categories_screen(
        _budget(data), month_totals(data.ledger), categories=data.categories,  # BRIDGE T3-P1
        subcategories=data.subcategories)
