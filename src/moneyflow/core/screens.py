"""Screen numbers (MF-10/T1, spec 3.1): one definition of spent, income, plan and state for every screen.

Pure: stdlib and moneyflow.core only. Money leaves this module unrounded.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, cast

from moneyflow.core.cash_edits import INCOME
from moneyflow.core.cycles import is_salary
from moneyflow.core.due import due_date, payout_date
from moneyflow.core.fx import latest_official_day, official_rate_for, to_uah
from moneyflow.core.model import BuildRefused, FxRate, LedgerEntry, PlanLine, Settings
from moneyflow.core.reports import CycleDays
from moneyflow.core.totals import TotalCell, counts_as_spent

View = Literal["UAH", "USD", "ALL"]
State = Literal["unplanned", "over", "near", "ok"]
Key = tuple[str, str | None]
Cells = tuple[TotalCell, ...]
ZERO = Decimal(0)
_CENTS = Decimal("0.01")
_NEAR = Decimal("0.9")
_AVERAGE_CYCLES = 6
_PIE_SLICES = 5
_PAID_SHORT = Decimal(2)  # less than this short of the plan still counts as paid, as the "paid" chip does

@dataclass(frozen=True)
class Budget:
    """What the money numbers of any cycle are computed from, besides its cells."""

    summaries: tuple[CycleDays, ...]
    plan_lines: tuple[PlanLine, ...]
    fx_rates: tuple[FxRate, ...]
    today: date
    base_currency: str


@dataclass(frozen=True)
class StoredRow:
    """A ledger entry with the copies a page shows next to it, so no page has to read the inputs."""

    entry: LedgerEntry
    description: str
    comment: str
    mcc: int | None
    whole_row: bool  # the entry is all of its transaction, not one part of a split
    ruling_owner: str | None  # created_by of the transaction's category ruling, if any


@dataclass(frozen=True)
class TxRow:
    transaction_id: str
    part: int
    date: date
    description: str
    account: str
    category: str | None
    subcategory: str | None
    amount: Decimal
    currency: str
    amount_uah: Decimal | None
    mcc: str | None
    editable: bool
    ruled: bool
    salary: bool

@dataclass(frozen=True)
class WaitingSalary:
    transaction_id: str
    date: date
    amount: Decimal
    currency: str
    amount_uah: Decimal | None
    description: str


@dataclass(frozen=True)
class Headline:
    month: str
    start: date
    end: date | None
    open: bool
    day: int | None
    days_total: int | None
    days_left: int | None

@dataclass(frozen=True)
class Stats:
    income: Decimal
    income_count: int
    plan: Decimal
    plan_categories: int
    spent: Decimal
    spent_pct_of_plan: int | None
    left: Decimal
    per_day_left: Decimal | None

@dataclass(frozen=True)
class SubLine:
    subcategory: str | None
    plan: Decimal
    spent: Decimal
    left: Decimal
    state: State
    count: int
    closed: bool = False

@dataclass(frozen=True)
class CategoryLine:
    category: str
    plan: Decimal
    spent: Decimal
    left: Decimal
    state: State
    count: int
    subcategories: tuple[SubLine, ...]

@dataclass(frozen=True)
class PieSlice:
    label: str
    spent: Decimal
    share_pct: int
    rest: bool = False  # the slice added for the categories that got none of their own

@dataclass(frozen=True)
class ComingUp:
    category: str
    subcategory: str | None
    plan: Decimal
    spent: Decimal
    left: Decimal
    due: date
    days: int

@dataclass(frozen=True)
class CycleScreen:
    headline: Headline
    stats: Stats
    categories: tuple[CategoryLine, ...]
    pie: tuple[PieSlice, ...]
    coming_up: tuple[ComingUp, ...]
    due_left: Decimal
    due_set: bool
    bank_to: date | None
    to_review: tuple[TxRow, ...]

@dataclass(frozen=True)
class Averages:
    income: Decimal
    plan: Decimal
    spent: Decimal
    balance: Decimal
    cycles_counted: int

@dataclass(frozen=True)
class OverviewRow:
    month: str
    open: bool
    income: Decimal
    plan: Decimal
    spent: Decimal
    balance: Decimal
    days_left: int | None

@dataclass(frozen=True)
class HistoryCell:
    month: str
    spent: Decimal
    plan: Decimal
    count: int

@dataclass(frozen=True)
class HistoryRow:
    category: str
    cells: tuple[HistoryCell, ...]

@dataclass(frozen=True)
class History:
    months: tuple[str, ...]
    rows: tuple[HistoryRow, ...]

@dataclass(frozen=True)
class MonthsScreen:
    averages: Averages
    overview: tuple[OverviewRow, ...]
    history: History

@dataclass(frozen=True)
class TxGroup:
    category: str | None
    subcategory: str | None
    count: int
    total: Decimal
    rows: tuple[TxRow, ...]

@dataclass(frozen=True)
class MarkedRow:
    """A ledger entry the operator marked as not counted, with what a page shows of it."""

    entry: LedgerEntry
    description: str
    comment: str
    note: str
    category: str | None  # the stored category ruling's, the entry itself has none


@dataclass(frozen=True)
class NotCountedRow:
    transaction_id: str
    date: date
    description: str
    account: str
    amount: Decimal
    currency: str
    note: str


@dataclass(frozen=True)
class TransactionsScreen:
    month: str
    to_review: tuple[TxRow, ...]
    groups: tuple[TxGroup, ...]
    not_counted: tuple[NotCountedRow, ...]


@dataclass(frozen=True)
class PlanCell:
    month: str
    amount: Decimal
    currency: str | None = None
    native: Decimal | None = None
    due_day: int | None = None  # set on subcategory cells only
    change: Decimal | None = None
    due_prev_month: bool = False  # Income cells only
    payout_date: date | None = None  # Income cells only

@dataclass(frozen=True)
class PlanSub:
    subcategory: str | None
    cells: tuple[PlanCell, ...]

@dataclass(frozen=True)
class PlanCategory:
    category: str
    cells: tuple[PlanCell, ...]
    subcategories: tuple[PlanSub, ...]

@dataclass(frozen=True)
class PlanRate:
    day: date
    rate: Decimal

@dataclass(frozen=True)
class PlanScreen:
    months: tuple[str, ...]
    categories: tuple[PlanCategory, ...]
    total: tuple[PlanCell, ...]
    income: tuple[PlanSub, ...]
    income_total: tuple[PlanCell, ...]
    left: tuple[PlanCell, ...]  # empty until a shown month has expected income
    rate: PlanRate | None = None
    open_month: str | None = None

@dataclass(frozen=True)
class CatEntry:
    category: str
    subcategories: tuple[str | None, ...]

@dataclass(frozen=True)
class CategoriesScreen:
    categories: tuple[CatEntry, ...]

@dataclass(frozen=True)
class Meta:
    months: tuple[str, ...]
    open_month: str | None
    categories: tuple[str, ...]
    category_colours: dict[str, str]
    to_review_count: int
    today: date
    waiting_salaries: tuple["WaitingSalary", ...]
    base_currency: str
    currencies: tuple[str, ...]
    months_by: str


def value(entry: LedgerEntry, view: View) -> Decimal | None:
    if view == "ALL":
        if entry.amount_uah is None:
            raise BuildRefused("not converted to UAH", entry.transaction_id)
        return entry.amount_uah
    return entry.amount if entry.currency == view else None


def plan_value(
    line: PlanLine, view: View, rate_day: date, fx_rates: tuple[FxRate, ...], *, base_currency: str
) -> Decimal | None:
    if view != "ALL":
        return line.amount if line.currency == view else None
    if line.currency == base_currency:
        return line.amount
    # the rates are to UAH: with another base no line of another currency has one
    found = official_rate_for(rate_day, fx_rates) if base_currency == "UAH" else None
    if found is None:
        raise BuildRefused(
            f"no official rate on or before {rate_day}", None, refusal="no_rate", params={"day": rate_day.isoformat()})
    return to_uah(line.amount, found[0], _CENTS)


def plan_cells(
    lines: Iterable[PlanLine], month: str, view: View, rate_day: date, fx_rates: tuple[FxRate, ...], *,
    base_currency: str,
) -> dict[Key, Decimal]:
    cells: dict[Key, Decimal] = {}
    for line in lines:
        if line.budget_month != month:
            continue
        amount = plan_value(line, view, rate_day, fx_rates, base_currency=base_currency)
        if amount is not None:
            key = (line.category, line.subcategory or None)
            cells[key] = cells.get(key, ZERO) + amount
    return cells


def plan_total(
    lines: Iterable[PlanLine], month: str, view: View, cycle_start: date, fx_rates: tuple[FxRate, ...], *,
    base_currency: str,
) -> Decimal:
    return sum(plan_cells(lines, month, view, cycle_start, fx_rates, base_currency=base_currency).values(), ZERO)


def state(plan: Decimal, spent: Decimal) -> State:
    if plan == 0:
        return "unplanned" if spent > 0 else "ok"
    if spent > plan:
        return "over"
    return "near" if spent >= _NEAR * plan else "ok"


def percent(part: Decimal, whole: Decimal) -> int | None:
    if whole == 0:
        return None
    return int((100 * part / whole).to_integral_value(rounding=ROUND_HALF_UP))


def per_day_left(left: Decimal, days_left: int | None) -> Decimal | None:
    if not days_left:
        return None
    return (left / days_left).quantize(_CENTS, rounding=ROUND_HALF_UP)


class NoSuchMonth(LookupError):
    pass


def _open_month(summaries: tuple[CycleDays, ...]) -> str | None:
    return next((s.budget_month for s in summaries if s.cycle_open), None)


def resolve_month(summaries: tuple[CycleDays, ...], month: str | None) -> str:
    target = _open_month(summaries) if month is None else month
    if target not in {s.budget_month for s in summaries}:
        raise NoSuchMonth(f"no such month: {target}")
    return cast(str, target)


def summary_of(summaries: tuple[CycleDays, ...], month: str) -> CycleDays:
    return next(s for s in summaries if s.budget_month == month)


# ---------------------------------------------------------------- per (category, subcategory) figures


@dataclass(frozen=True)
class _Cell:
    plan: Decimal
    spent: Decimal
    count: int

    def __add__(self, other: "_Cell") -> "_Cell":
        return _Cell(self.plan + other.plan, self.spent + other.spent, self.count + other.count)


_EMPTY = _Cell(ZERO, ZERO, 0)


def _total(cells: Iterable[_Cell]) -> _Cell:
    return sum(cells, _EMPTY)


def _name_key(name: str | None) -> tuple[bool, str]:
    return (name is not None, name or "")


def _in_view(cells: Cells, view: View) -> list[tuple[TotalCell, Decimal, Decimal]]:
    """(cell, spent, income) as the view reads them: every cell in the base currency for ALL, else the cells of that currency."""
    if view == "ALL":
        return [(c, c.spent_uah, c.income_uah) for c in cells]
    return [(c, c.spent, c.income) for c in cells if c.currency == view]


def _spent_cells(cells: Cells, view: View) -> dict[Key, _Cell]:
    out: dict[Key, _Cell] = {}
    for c, spent, _ in _in_view(cells, view):
        if c.spent_count > 0:  # rows that add up to 0 are still spending, a cell with none of them is not
            key = (cast(str, c.category), c.subcategory)
            out[key] = out.get(key, _EMPTY) + _Cell(ZERO, -spent, c.spent_count)
    return out


def _merge(plan: dict[Key, Decimal], spent: dict[Key, _Cell]) -> dict[Key, _Cell]:
    return {k: _Cell(plan.get(k, ZERO), spent.get(k, _EMPTY).spent, spent.get(k, _EMPTY).count) for k in plan | spent}


def _by_category(cells: dict[Key, _Cell]) -> dict[str, dict[str | None, _Cell]]:
    grouped: dict[str, dict[str | None, _Cell]] = {}
    for (category, sub), cell in cells.items():
        grouped.setdefault(category, {})[sub] = cell
    return grouped


def _spending_lines(budget: Budget) -> tuple[PlanLine, ...]:
    """A plan line in Income is expected money in, so no spending number counts it."""
    return tuple(l for l in budget.plan_lines if l.category != INCOME)


def _plan_of(budget: Budget, s: CycleDays, view: View) -> dict[Key, Decimal]:
    return plan_cells(_spending_lines(budget), s.budget_month, view, _rate_day(budget, s.budget_month), budget.fx_rates,
                      base_currency=budget.base_currency)


def _income(cells: Cells, view: View) -> tuple[Decimal, int]:
    own = _in_view(cells, view)
    return sum((income for _, _, income in own), ZERO), sum(c.income_count for c, _, _ in own)


# ---------------------------------------------------------------- rows


def category_flags(whole_row: bool, status: str, decided_by: str | None, owner: str | None) -> tuple[bool, bool]:
    """(editable, ruled) of one ledger entry; `owner` is the created_by of its transaction's category ruling, if any.

    Editable: the entry is the whole row, not excluded, no import ruling owns the category, and it is unresolved,
    decided by a rule, or decided by an operator ruling. Ruled: decided by an operator ruling (the page can offer undo).
    An excluded entry is neither, even when an operator category ruling is stored for it: the build ignores that ruling.
    """
    if status == "excluded":
        return False, False
    decided = decided_by or ""
    ruled = decided.startswith("ruling:") and owner == "operator"
    editable = whole_row and owner != "import" and (ruled or decided.startswith("rule:") or (status == "unresolved" and not decided))
    return editable, ruled


def _tx_row(row: StoredRow, account_names: Mapping[str, str], income_accounts: Collection[str]) -> TxRow:
    e = row.entry
    editable, ruled = category_flags(row.whole_row, e.status, e.decided_by, row.ruling_owner)
    return TxRow(
        transaction_id=e.transaction_id, part=e.part, date=e.date, description=row.description,
        account=account_names[e.account_id], category=e.category, subcategory=e.subcategory,
        amount=e.amount, currency=e.currency, amount_uah=e.amount_uah,
        mcc=None if row.mcc is None else str(row.mcc), editable=editable, ruled=ruled, salary=is_salary(e, income_accounts),
    )


def _row_order(e: LedgerEntry) -> tuple[int, str, int]:
    return (-e.date.toordinal(), e.transaction_id, e.part)


def _to_review(
    rows: Iterable[StoredRow], account_names: Mapping[str, str], income_accounts: Collection[str]
) -> tuple[TxRow, ...]:
    unresolved = sorted((r for r in rows if r.entry.status == "unresolved"), key=lambda r: _row_order(r.entry))
    return tuple(_tx_row(r, account_names, income_accounts) for r in unresolved)


def waiting_salaries(rows: Iterable[StoredRow]) -> tuple[WaitingSalary, ...]:
    """The rows of the salaries that wait for their month, oldest first."""
    ordered = sorted(rows, key=lambda r: (r.entry.date, r.entry.transaction_id))
    return tuple(
        WaitingSalary(
            transaction_id=e.transaction_id, date=e.date, amount=e.amount, currency=e.currency,
            amount_uah=e.amount_uah, description=r.description,
        )
        for r in ordered
        for e in (r.entry,)
    )


def meta(
    summaries: tuple[CycleDays, ...], *, categories: Iterable[str], category_colours: Mapping[str, str],
    to_review_count: int, today: date, waiting_salaries: tuple[WaitingSalary, ...], settings: Settings,
) -> Meta:
    return Meta(
        months=tuple(sorted((s.budget_month for s in summaries), reverse=True)),
        open_month=_open_month(summaries),
        categories=tuple(sorted(categories)),
        category_colours=dict(category_colours),
        to_review_count=to_review_count,
        today=today,
        waiting_salaries=waiting_salaries,
        base_currency=settings.base_currency,
        currencies=settings.currencies,
        months_by=settings.months,
    )


# ---------------------------------------------------------------- This cycle


def _headline(s: CycleDays) -> Headline:
    known = s.days_total is not None and s.days_left is not None
    day = cast(int, s.days_total) - cast(int, s.days_left) if known else None
    return Headline(month=s.budget_month, start=s.cycle_start, end=s.cycle_end, open=s.cycle_open, day=day,
                    days_total=s.days_total, days_left=s.days_left)


def _closed_keys(budget: Budget, month: str) -> set[Key]:
    """The keys closed by hand in the month: any of their lines is marked, in any currency, whatever the view."""
    return {(l.category, l.subcategory or None) for l in budget.plan_lines if l.budget_month == month and l.closed}


def _sub_line(sub: str | None, c: _Cell, closed: bool) -> SubLine:
    """A closed line has no rest left to spend; what it is over its plan stays."""
    left = c.plan - c.spent
    if closed:
        left = min(left, ZERO)
    return SubLine(sub, c.plan, c.spent, left, state(c.plan, c.spent), c.count, closed)


def _category_line(category: str, subs: dict[str | None, _Cell], closed: set[Key]) -> CategoryLine:
    c = _total(subs.values())
    lines = sorted((_sub_line(sub, cell, (category, sub) in closed) for sub, cell in subs.items()),
                   key=lambda l: (-l.spent, *_name_key(l.subcategory)))
    left = sum((l.left for l in lines), ZERO)
    return CategoryLine(category, c.plan, c.spent, left, state(c.plan, c.spent), c.count, tuple(lines))


def _category_lines(cells: dict[Key, _Cell], closed: set[Key]) -> tuple[CategoryLine, ...]:
    lines = [_category_line(category, subs, closed) for category, subs in _by_category(cells).items()]
    return tuple(sorted(lines, key=lambda l: (-l.spent, l.category)))


def _pie(lines: Iterable[CategoryLine]) -> tuple[PieSlice, ...]:
    positive = [(c.category, c.spent) for c in lines if c.spent > 0]
    total = sum((spent for _, spent in positive), ZERO)
    rest = positive[_PIE_SLICES:]
    slices = [(label, spent, False) for label, spent in positive[:_PIE_SLICES]]
    if rest:
        slices.append(("Other", sum((spent for _, spent in rest), ZERO), True))
    return tuple(PieSlice(label, spent, cast(int, percent(spent, total)), added) for label, spent, added in slices)


def _due_dates(budget: Budget, s: CycleDays, view: View) -> dict[Key, date]:
    """The keys with a dated plan line counted in the view, each with its earliest due date in this cycle."""
    due: dict[Key, date] = {}
    for line in _spending_lines(budget):
        if line.budget_month == s.budget_month and line.due_day is not None and view in ("ALL", line.currency):
            key = (line.category, line.subcategory or None)
            due[key] = min(due_date(s.cycle_start, line.due_day), due.get(key, date.max))
    return due


def _paid_keys(budget: Budget, s: CycleDays, cells: Cells, keys: Iterable[Key]) -> set[Key]:
    """Paid is decided on the ALL figures. Only these keys are converted, so an undated USD line never needs a rate."""
    wanted = set(keys)
    only = replace(budget, plan_lines=tuple(l for l in budget.plan_lines if (l.category, l.subcategory or None) in wanted))
    plan = _plan_of(only, s, "ALL")
    spent = _spent_cells(tuple(c for c in cells if (c.category, c.subcategory) in wanted), "ALL")
    return {k for k, c in spent.items() if c.spent > 0 and plan[k] - c.spent < _PAID_SHORT}


def _coming_up(
    budget: Budget, s: CycleDays, cells: Cells, view: View, plan: dict[Key, Decimal], spent: dict[Key, _Cell],
    closed: set[Key],
) -> tuple[ComingUp, ...]:
    if not s.cycle_open:
        return ()
    due = _due_dates(budget, s, view)
    paid = _paid_keys(budget, s, cells, due)
    items = []
    for key, day in sorted(due.items(), key=lambda kv: (kv[1], kv[0][0], _name_key(kv[0][1]))):
        planned, done = plan.get(key, ZERO), spent.get(key, _EMPTY).spent
        if planned > 0 and key not in paid and key not in closed:
            items.append(ComingUp(*key, planned, done, planned - done, day, (day - budget.today).days))
    return tuple(items)


def _stats(
    s: CycleDays, plan: Decimal, plan_categories: int, spent: Decimal, left: Decimal, income: tuple[Decimal, int]
) -> Stats:
    return Stats(income=income[0], income_count=income[1], plan=plan, plan_categories=plan_categories, spent=spent,
                 spent_pct_of_plan=percent(spent, plan), left=left, per_day_left=per_day_left(left, s.days_left))


def cycle_screen(
    budget: Budget, cells: Cells, month: str, view: View, *, unresolved: Iterable[StoredRow],
    account_names: Mapping[str, str], bank_to: date | None, income_accounts: Collection[str],
) -> CycleScreen:
    month = resolve_month(budget.summaries, month)
    s = summary_of(budget.summaries, month)
    plan, spent = _plan_of(budget, s, view), _spent_cells(cells, view)
    closed = _closed_keys(budget, month)
    lines = _category_lines(_merge(plan, spent), closed)
    stats = _stats(s, sum(plan.values(), ZERO), len({category for category, _ in plan}),
                   sum((c.spent for c in lines), ZERO), sum((c.left for c in lines), ZERO), _income(cells, view))
    coming = _coming_up(budget, s, cells, view, plan, spent, closed)
    return CycleScreen(headline=_headline(s), stats=stats, categories=lines, pie=_pie(lines),
                       coming_up=coming, due_left=sum((c.left for c in coming), ZERO),
                       due_set=any(l.budget_month == month and l.due_day is not None for l in _spending_lines(budget)),
                       bank_to=bank_to, to_review=_to_review(unresolved, account_names, income_accounts))


# ---------------------------------------------------------------- Months


def _overview_row(s: CycleDays, cells: dict[Key, _Cell], income: Decimal) -> OverviewRow:
    c = _total(cells.values())
    return OverviewRow(month=s.budget_month, open=s.cycle_open, income=income, plan=c.plan, spent=c.spent,
                       balance=income - c.spent, days_left=s.days_left)


def _averages(rows: list[OverviewRow]) -> Averages:
    n = Decimal(len(rows) or 1)
    return Averages(
        income=sum((r.income for r in rows), ZERO) / n, plan=sum((r.plan for r in rows), ZERO) / n,
        spent=sum((r.spent for r in rows), ZERO) / n, balance=sum((r.balance for r in rows), ZERO) / n,
        cycles_counted=len(rows),
    )


def _history(cells_by_month: dict[str, dict[Key, _Cell]]) -> History:
    per = {m: {c: _total(subs.values()) for c, subs in _by_category(cells).items()} for m, cells in cells_by_month.items()}
    months = tuple(sorted(per))
    names = sorted({c for totals in per.values() for c in totals})
    rows = tuple(
        HistoryRow(name, tuple(HistoryCell(m, t.spent, t.plan, t.count) for m in months
                               for t in (per[m].get(name, _EMPTY),)))
        for name in names
    )
    return History(months=months, rows=rows)


def months_screen(budget: Budget, totals: Mapping[str | None, Cells], view: View) -> MonthsScreen:
    newest_first = sorted(budget.summaries, key=lambda s: s.budget_month, reverse=True)
    own = {s.budget_month: totals.get(s.budget_month, ()) for s in newest_first}
    cells = {s.budget_month: _merge(_plan_of(budget, s, view), _spent_cells(own[s.budget_month], view)) for s in newest_first}
    overview = tuple(
        _overview_row(s, cells[s.budget_month], _income(own[s.budget_month], view)[0]) for s in newest_first)
    opened = _open_month(budget.summaries)
    # the cycles before the open one are those that ended before today
    closed = [r for r in overview if opened is None or r.month < opened][:_AVERAGE_CYCLES]
    return MonthsScreen(averages=_averages(closed), overview=overview, history=_history(cells))


# ---------------------------------------------------------------- Transactions


def _wanted(row: StoredRow | MarkedRow, has: str | None, category: str | None, text: str | None) -> bool:
    """Does a row with the category `has` pass the page's category and text filters."""
    if category is not None and has != category:
        return False
    if text is None:
        return True
    return text.lower() in f"{row.description} {row.comment}".lower()


def _group(
    key: Key | tuple[None, str | None], rows: list[tuple[StoredRow, Decimal]], account_names: Mapping[str, str],
    income_accounts: Collection[str],
) -> TxGroup:
    ordered = sorted(rows, key=lambda r: _row_order(r[0].entry))
    # the Income group holds money in, so it shows its rows; every other group shows what was spent
    total = (sum((v for _, v in rows), ZERO) if key[0] == INCOME
             else -sum((v for r, v in rows if counts_as_spent(r.entry)), ZERO))
    return TxGroup(category=key[0], subcategory=key[1], count=len(rows), total=total,
                   rows=tuple(_tx_row(r, account_names, income_accounts) for r, _ in ordered))


def transactions_screen(
    rows: Iterable[StoredRow], month: str, view: View, category: str | None, text: str | None, *,
    account_names: Mapping[str, str], not_counted: tuple[NotCountedRow, ...],
    income_accounts: Collection[str],
) -> TransactionsScreen:
    rows = tuple(rows)
    grouped: dict[tuple[str | None, str | None], list[tuple[StoredRow, Decimal]]] = {}
    for row in rows:
        if row.entry.status == "kept" and _wanted(row, row.entry.category, category, text):
            amount = value(row.entry, view)
            if amount is not None:
                grouped.setdefault((row.entry.category, row.entry.subcategory), []).append((row, amount))
    keys = sorted(grouped, key=lambda k: (_name_key(k[0]), _name_key(k[1])))
    return TransactionsScreen(month=month, to_review=_to_review(rows, account_names, income_accounts),
                              groups=tuple(_group(k, grouped[k], account_names, income_accounts) for k in keys),
                              not_counted=not_counted)


def not_counted_rows(
    marked: Iterable[MarkedRow], cycle: CycleDays, view: View, category: str | None, text: str | None, *,
    account_names: Mapping[str, str],
) -> tuple[NotCountedRow, ...]:
    """The marked rows dated inside the cycle, both ends in, in the currency of the view; All shows both."""
    end = cycle.cycle_end or date.max
    shown = [
        r for r in marked
        if cycle.cycle_start <= r.entry.date <= end and view in ("ALL", r.entry.currency)
        and _wanted(r, r.category, category, text)
    ]
    return tuple(
        NotCountedRow(
            transaction_id=e.transaction_id, date=e.date, description=r.description,
            account=account_names[e.account_id], amount=e.amount, currency=e.currency, note=r.note,
        )
        for r in sorted(shown, key=lambda r: _row_order(r.entry))
        for e in (r.entry,)
    )


# ---------------------------------------------------------------- Plan ahead


def _plan_months(budget: Budget) -> tuple[str, ...]:
    months = sorted({line.budget_month for line in budget.plan_lines})
    opened = _open_month(budget.summaries)
    later = [m for m in months if opened is not None and m >= opened]
    return tuple(later or months[-1:])


def _unmoved_day(budget: Budget, month: str) -> date:
    starts = {s.budget_month: s.cycle_start for s in budget.summaries}
    return starts.get(month) or date(int(month[:4]), int(month[5:7]), 1)


def _rate_day(budget: Budget, month: str) -> date:
    """The latest official day up to the cycle's start, or up to today for a cycle not started yet."""
    day = min(_unmoved_day(budget, month), budget.today)
    return latest_official_day(day, budget.fx_rates) or day


def _plan_cells_of(keys: list[Key], months: tuple[str, ...], per_month: dict[str, dict[Key, Decimal]]) -> tuple[PlanCell, ...]:
    return tuple(PlanCell(m, sum((per_month[m].get(k, ZERO) for k in keys), ZERO)) for m in months)


def _with_payout(cell: PlanCell, lines: list[PlanLine]) -> PlanCell:
    dated = [(payout_date(cell.month, l.due_day, l.due_prev_month), l.due_day, l.due_prev_month)
             for l in lines if l.due_day is not None]
    if not dated:
        return cell
    paid, day, prev_month = min(dated)
    return replace(cell, due_day=day, due_prev_month=prev_month, payout_date=paid)


def _plan_sub_cells(
    budget: Budget, key: Key, months: tuple[str, ...], per_month: dict[str, dict[Key, Decimal]]
) -> tuple[PlanCell, ...]:
    """A subcategory's cells, each carrying the currency and native amount of its one stored line (see spec 6)
    and, whatever the view, the lowest due day of its lines; an Income cell takes the day and flag of the line with
    the earliest payout date, and that date."""
    cells = []
    for cell in _plan_cells_of([key], months, per_month):
        lines = [
            l for l in budget.plan_lines
            if l.budget_month == cell.month and (l.category, l.subcategory or None) == key
        ]
        if key[0] == INCOME:
            cell = _with_payout(cell, lines)
        else:
            cell = replace(cell, due_day=min((l.due_day for l in lines if l.due_day is not None), default=None))
        if len(lines) == 1:
            cell = replace(cell, currency=lines[0].currency, native=lines[0].amount)
        elif not lines:
            cell = replace(cell, currency=budget.base_currency)
        cells.append(cell)
    return tuple(cells)


def _plan_rate(budget: Budget, view: View, months: tuple[str, ...]) -> PlanRate | None:
    """The rate behind estimated months: only in All with base UAH,
    only when a shown month's day was moved and a USD line sits in one."""
    if view != "ALL" or budget.base_currency != "UAH":
        return None
    moved = [m for m in months if _rate_day(budget, m) != _unmoved_day(budget, m)]
    if not moved or not any(l.currency == "USD" and l.budget_month in months for l in budget.plan_lines):
        return None
    day = _rate_day(budget, moved[0])
    found = official_rate_for(day, budget.fx_rates)
    return PlanRate(day, found[0]) if found else None


def _with_change(keys: list[Key], cells: tuple[PlanCell, ...], was: dict[str, dict[Key, Decimal]]) -> tuple[PlanCell, ...]:
    """`was` holds the previous month's lines at this month's rate, so a moving rate alone is no change of the plan."""
    return tuple(
        replace(c, change=c.amount - sum((was[c.month].get(k, ZERO) for k in keys), ZERO)) if c.month in was else c
        for c in cells
    )


def plan_screen(budget: Budget, view: View) -> PlanScreen:
    months = _plan_months(budget)
    per_month = {
        m: plan_cells(budget.plan_lines, m, view, _rate_day(budget, m), budget.fx_rates, base_currency=budget.base_currency)
        for m in months
    }
    keys = sorted({k for cells in per_month.values() for k in cells}, key=lambda k: (k[0], _name_key(k[1])))
    was = {
        month: plan_cells(
            budget.plan_lines, before, view, _rate_day(budget, month), budget.fx_rates, base_currency=budget.base_currency)
        for before, month in zip(months, months[1:])
    }

    def subs_of(own: list[Key]) -> tuple[PlanSub, ...]:
        return tuple(PlanSub(k[1], _with_change([k], _plan_sub_cells(budget, k, months, per_month), was)) for k in own)

    categories = []
    for category in sorted({k[0] for k in keys} - {INCOME}):
        own = [k for k in keys if k[0] == category]
        cells = _with_change(own, _plan_cells_of(own, months, per_month), was)
        categories.append(PlanCategory(category, cells, subs_of(own)))
    income_keys = [k for k in keys if k[0] == INCOME]
    total = _plan_cells_of([k for k in keys if k[0] != INCOME], months, per_month)
    income_total = _plan_cells_of(income_keys, months, per_month)
    expected = any(l.category == INCOME and l.budget_month in months and l.amount > 0 for l in budget.plan_lines)
    left = tuple(PlanCell(i.month, i.amount - t.amount) for i, t in zip(income_total, total)) if expected else ()
    return PlanScreen(
        months=months, categories=tuple(categories), total=total,
        income=subs_of(income_keys), income_total=income_total, left=left,
        rate=_plan_rate(budget, view, months),
        open_month=_open_month(budget.summaries),
    )


# ---------------------------------------------------------------- Categories


HIDE_SUBCATEGORY_AFTER_DAYS = 64


def _kept_keys(totals: Mapping[str | None, Cells], since: date) -> set[tuple[str, str | None]]:
    """The keys with a kept row on or after `since`, in any month."""
    return {
        (c.category, c.subcategory)
        for cells in totals.values()
        for c in cells
        if c.category is not None and c.last_kept is not None and c.last_kept >= since
    }


def _in_use(
    totals: Mapping[str | None, Cells], *, summaries: tuple[CycleDays, ...], plan_lines: tuple[PlanLine, ...],
    subcategories: tuple[tuple[str, str, date], ...], today: date,
) -> set[tuple[str, str | None]]:
    cutoff = today - timedelta(days=HIDE_SUBCATEGORY_AFTER_DAYS)
    keys = _kept_keys(totals, cutoff)
    keys |= {(c, s) for c, s, created in subcategories if created >= cutoff}
    open_month = _open_month(summaries)
    if open_month is not None:
        keys |= {
            (p.category, p.subcategory or None)
            for p in plan_lines
            if p.amount > 0 and p.budget_month >= open_month
        }
    return keys


def known_subcategories(
    totals: Mapping[str | None, Cells], *, plan_lines: tuple[PlanLine, ...], categories: Iterable[str],
    subcategories: tuple[tuple[str, str, date], ...],
) -> dict[str, set[str | None]]:
    """Every category with the subcategories it knows (kept rows, plan lines, created ones), before any 64-day filter."""
    subs: dict[str, set[str | None]] = {c: set() for c in categories}
    for category, sub in _kept_keys(totals, date.min):
        subs.setdefault(category, set()).add(sub)
    for p in plan_lines:
        subs.setdefault(p.category, set()).add(p.subcategory or None)
    for c, s, _ in subcategories:
        subs.setdefault(c, set()).add(s)
    return subs


def categories_screen(
    budget: Budget, totals: Mapping[str | None, Cells], *, categories: Iterable[str],
    subcategories: tuple[tuple[str, str, date], ...],
) -> CategoriesScreen:
    subs = known_subcategories(totals, plan_lines=budget.plan_lines, categories=categories, subcategories=subcategories)
    in_use = _in_use(totals, summaries=budget.summaries, plan_lines=budget.plan_lines, subcategories=subcategories,
                     today=budget.today)
    return CategoriesScreen(
        categories=tuple(CatEntry(c, tuple(sorted((s for s in subs[c] if (c, s) in in_use), key=_name_key))) for c in sorted(subs))
    )
