"""Screen numbers (MF-10 spec 3.1): pure functions from a ledger snapshot to what the five screens print.

One definition of "spent" and "income" for every screen. Money leaves this module unrounded; the API rounds.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from moneyflow.core.fx import official_rate_for, to_uah
from moneyflow.core.model import BuildRefused, FxRate, Ledger, LedgerEntry, PlanLine, Transaction
from moneyflow.core.reports import MonthSummary

View = Literal["UAH", "USD", "ALL"]
State = Literal["unplanned", "over", "near", "ok"]
Key = tuple[str, str | None]  # (category, subcategory)

ZERO = Decimal(0)
_CENTS = Decimal("0.01")
_NEAR = Decimal("0.9")
_AVERAGE_CYCLES = 6
_PIE_SLICES = 5
_COMING_UP = 5


@dataclass(frozen=True)
class Data:
    """Everything the screens read, loaded once by the services layer. `summaries` are in cycle order."""

    ledger: Ledger
    plan_lines: tuple[PlanLine, ...]
    fx_rates: tuple[FxRate, ...]
    transactions: Mapping[str, Transaction]
    account_names: Mapping[str, str]
    summaries: tuple[MonthSummary, ...]
    categories: tuple[str, ...]
    today: date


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


@dataclass(frozen=True)
class ComingUp:
    category: str
    subcategory: str | None
    plan: Decimal
    spent: Decimal
    left: Decimal


@dataclass(frozen=True)
class CycleScreen:
    headline: Headline
    stats: Stats
    categories: tuple[CategoryLine, ...]
    pie: tuple[PieSlice, ...]
    coming_up: tuple[ComingUp, ...]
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
class TransactionsScreen:
    month: str
    to_review: tuple[TxRow, ...]
    groups: tuple[TxGroup, ...]


@dataclass(frozen=True)
class PlanCell:
    month: str
    amount: Decimal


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
class PlanScreen:
    months: tuple[str, ...]
    categories: tuple[PlanCategory, ...]
    total: tuple[PlanCell, ...]


@dataclass(frozen=True)
class CatSub:
    subcategory: str | None
    spent: Decimal
    plan: Decimal
    count: int


@dataclass(frozen=True)
class CatLine:
    category: str
    subcategory_count: int
    spent: Decimal
    plan: Decimal
    count: int
    subcategories: tuple[CatSub, ...]


@dataclass(frozen=True)
class CategoriesScreen:
    month: str
    categories: tuple[CatLine, ...]


@dataclass(frozen=True)
class Meta:
    months: tuple[str, ...]
    open_month: str | None
    categories: tuple[str, ...]
    to_review_count: int
    today: date


# ---- the numbers -------------------------------------------------------------------------------------------


def value(entry: LedgerEntry, view: View) -> Decimal | None:
    """The row's signed value in the view, or None when the row is not in it."""
    if view == "ALL":
        if entry.amount_uah is None:
            raise BuildRefused("not converted to UAH", entry.transaction_id)
        return entry.amount_uah
    return entry.amount if entry.currency == view else None


def _in_view(entries: Iterable[LedgerEntry], view: View) -> list[tuple[LedgerEntry, Decimal]]:
    pairs = ((e, value(e, view)) for e in entries)
    return [(e, v) for e, v in pairs if v is not None]


def _is_spent(e: LedgerEntry, month: str) -> bool:
    return e.budget_month == month and e.status == "kept" and e.direction != "income" and e.category is not None


def _is_shown(e: LedgerEntry, month: str, view: View) -> bool:
    return e.status == "kept" and e.budget_month == month and (view == "ALL" or e.currency == view)


def _wanted(data: Data, e: LedgerEntry, month: str, view: View, category: str | None, text: str | None) -> bool:
    return _is_shown(e, month, view) and _matches(e, data.transactions[e.transaction_id], category, text)


def _is_income(e: LedgerEntry, month: str) -> bool:
    return e.budget_month == month and e.direction == "income" and e.status in ("kept", "unresolved")


def spent_rows(ledger: Ledger, month: str, view: View) -> list[tuple[LedgerEntry, Decimal]]:
    """The rows spending is summed over, each with its signed value in the view."""
    return _in_view((e for e in ledger if _is_spent(e, month)), view)


def income_rows(ledger: Ledger, month: str, view: View) -> list[tuple[LedgerEntry, Decimal]]:
    return _in_view((e for e in ledger if _is_income(e, month)), view)


def plan_value(line: PlanLine, view: View, rate_day: date, fx_rates: tuple[FxRate, ...]) -> Decimal | None:
    """The plan line's value in the view; a USD line in ALL is converted at the official rate of `rate_day`."""
    if view != "ALL":
        return line.amount if line.currency == view else None
    if line.currency == "UAH":
        return line.amount
    rate = official_rate_for(rate_day, fx_rates)
    if rate is None:
        raise BuildRefused(f"no official rate on or before {rate_day}", None)
    return to_uah(line.amount, rate[0], _CENTS)


def _norm(subcategory: str | None) -> str | None:
    return subcategory or None


def plan_cells(
    lines: Iterable[PlanLine], month: str, view: View, rate_day: date, fx_rates: tuple[FxRate, ...]
) -> dict[Key, Decimal]:
    cells: dict[Key, Decimal] = {}
    for line in lines:
        v = plan_value(line, view, rate_day, fx_rates) if line.budget_month == month else None
        if v is not None:
            key = (line.category, _norm(line.subcategory))
            cells[key] = cells.get(key, ZERO) + v
    return cells


def plan_total(
    lines: Iterable[PlanLine], month: str, view: View, cycle_start: date, fx_rates: tuple[FxRate, ...]
) -> Decimal:
    return sum(plan_cells(lines, month, view, cycle_start, fx_rates).values(), ZERO)


def state(plan: Decimal, spent: Decimal) -> State:
    if plan == 0 and spent > 0:
        return "unplanned"
    if spent > plan:
        return "over"
    if plan > 0 and spent >= _NEAR * plan:
        return "near"
    return "ok"


def percent(part: Decimal, whole: Decimal) -> int | None:
    """100 * part / whole as an int, half up; None when the whole is zero."""
    return None if whole == 0 else _percent(part, whole)


def _percent(part: Decimal, whole: Decimal) -> int:
    return int((100 * part / whole).to_integral_value(ROUND_HALF_UP))


def per_day_left(left: Decimal, days_left: int | None) -> Decimal | None:
    if not days_left:
        return None
    return (left / days_left).quantize(_CENTS, ROUND_HALF_UP)


# ---- one month in one view ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Line:
    key: Key
    plan: Decimal
    spent: Decimal
    count: int


@dataclass(frozen=True)
class _Month:
    lines: tuple[_Line, ...]
    plan_keys: frozenset[Key]
    income: Decimal
    income_count: int

    @property
    def plan(self) -> Decimal:
        return sum((x.plan for x in self.lines), ZERO)

    @property
    def spent(self) -> Decimal:
        return sum((x.spent for x in self.lines), ZERO)


def _find(data: Data, month: str) -> MonthSummary | None:
    return next((s for s in data.summaries if s.budget_month == month), None)


def _reference(data: Data) -> MonthSummary | None:
    """The open cycle's summary; the latest one when none is open; None with no cycles."""
    opened = [s for s in data.summaries if s.cycle_open]
    return opened[0] if opened else (data.summaries[-1] if data.summaries else None)


class NoSuchMonth(LookupError):
    """An unknown month was asked for. Its own type, so the API can answer 404 for this and for nothing else."""


def _summary(data: Data, month: str) -> MonthSummary:
    found = _find(data, month)
    if found is None:
        raise NoSuchMonth("no such month")
    return found


def resolve_month(data: Data, month: str | None) -> str:
    """`month`, or the open month when None; NoSuchMonth for an unknown one."""
    if month is not None:
        return _summary(data, month).budget_month
    ref = _reference(data)
    if ref is None or not ref.cycle_open:
        raise NoSuchMonth("no such month")
    return ref.budget_month


def _rate_day(data: Data, month: str) -> date:
    """A month's own cycle start; a month with no cycle (plan ahead) is priced on the reference cycle's start."""
    found = _find(data, month) or _reference(data)
    assert found is not None
    return found.cycle_start


def _spent_cells(rows: list[tuple[LedgerEntry, Decimal]]) -> dict[Key, tuple[Decimal, int]]:
    cells: dict[Key, tuple[Decimal, int]] = {}
    for e, v in rows:
        key = (str(e.category), _norm(e.subcategory))
        spent, count = cells.get(key, (ZERO, 0))
        cells[key] = (spent - v, count + 1)
    return cells


def _month(data: Data, month: str, view: View) -> _Month:
    plan = plan_cells(data.plan_lines, month, view, _rate_day(data, month), data.fx_rates)
    spent = _spent_cells(spent_rows(data.ledger, month, view))
    income = income_rows(data.ledger, month, view)
    lines = tuple(_Line(k, plan.get(k, ZERO), *spent.get(k, (ZERO, 0))) for k in plan.keys() | spent.keys())
    return _Month(lines, frozenset(plan), sum((v for _, v in income), ZERO), len(income))


def _sub_key(subcategory: str | None) -> tuple[bool, str]:
    return (subcategory is not None, subcategory or "")


def _by_category(lines: Iterable[_Line]) -> dict[str, list[_Line]]:
    grouped: dict[str, list[_Line]] = {}
    for x in lines:
        grouped.setdefault(x.key[0], []).append(x)
    return grouped


def _sum_lines(lines: list[_Line]) -> tuple[Decimal, Decimal, int]:
    return sum((x.plan for x in lines), ZERO), sum((x.spent for x in lines), ZERO), sum(x.count for x in lines)


# ---- rows --------------------------------------------------------------------------------------------------


def _tx_row(data: Data, e: LedgerEntry) -> TxRow:
    t = data.transactions[e.transaction_id]
    mcc = None if t.mcc is None else str(t.mcc)
    return TxRow(
        e.transaction_id, e.part, e.date, t.description, data.account_names[e.account_id], e.category,
        e.subcategory, e.amount, e.currency, e.amount_uah, mcc,
    )


def _row_order(e: LedgerEntry) -> tuple[int, str, int]:
    return (-e.date.toordinal(), e.transaction_id, e.part)


def _to_review(data: Data, month: str) -> tuple[TxRow, ...]:
    rows = [e for e in data.ledger if e.status == "unresolved" and e.budget_month == month]
    return tuple(_tx_row(data, e) for e in sorted(rows, key=_row_order))


# ---- This cycle --------------------------------------------------------------------------------------------


def _sub_line(x: _Line) -> SubLine:
    return SubLine(x.key[1], x.plan, x.spent, x.plan - x.spent, state(x.plan, x.spent), x.count)


def _category_line(category: str, lines: list[_Line]) -> CategoryLine:
    plan, spent, count = _sum_lines(lines)
    ordered = sorted(lines, key=lambda x: (-x.spent, *_sub_key(x.key[1])))
    return CategoryLine(category, plan, spent, plan - spent, state(plan, spent), count, tuple(_sub_line(x) for x in ordered))


def _category_lines(month: _Month) -> tuple[CategoryLine, ...]:
    built = [_category_line(c, ls) for c, ls in _by_category(month.lines).items()]
    return tuple(sorted(built, key=lambda c: (-c.spent, c.category)))


def _pie(categories: tuple[CategoryLine, ...]) -> tuple[PieSlice, ...]:
    positive = [c for c in categories if c.spent > 0]  # already ordered by spent desc, then name
    total = sum((c.spent for c in positive), ZERO)
    slices = [PieSlice(c.category, c.spent, _percent(c.spent, total)) for c in positive[:_PIE_SLICES]]
    rest = sum((c.spent for c in positive[_PIE_SLICES:]), ZERO)
    if len(positive) > _PIE_SLICES:
        slices.append(PieSlice("Other", rest, _percent(rest, total)))
    return tuple(slices)


def _coming_up(month: _Month) -> tuple[ComingUp, ...]:
    open_lines = [x for x in month.lines if x.key in month.plan_keys and x.plan - x.spent > 0]
    ordered = sorted(open_lines, key=lambda x: (x.spent - x.plan, x.key[0], *_sub_key(x.key[1])))
    return tuple(ComingUp(x.key[0], x.key[1], x.plan, x.spent, x.plan - x.spent) for x in ordered[:_COMING_UP])


def _headline(data: Data, s: MonthSummary) -> Headline:
    day = max(1, (data.today - s.cycle_start).days + 1) if s.cycle_open else None
    return Headline(s.budget_month, s.cycle_start, s.cycle_end, s.cycle_open, day, s.days_total, s.days_left)


def _stats(m: _Month, s: MonthSummary) -> Stats:
    left = m.plan - m.spent
    return Stats(
        m.income, m.income_count, m.plan, len({k[0] for k in m.plan_keys}), m.spent, percent(m.spent, m.plan), left,
        per_day_left(left, s.days_left),
    )


def cycle_screen(data: Data, month: str, view: View) -> CycleScreen:
    s = _summary(data, month)
    m = _month(data, month, view)
    categories = _category_lines(m)
    return CycleScreen(_headline(data, s), _stats(m, s), categories, _pie(categories), _coming_up(m), _to_review(data, month))


# ---- Months ------------------------------------------------------------------------------------------------


def _overview_row(data: Data, s: MonthSummary, view: View) -> OverviewRow:
    m = _month(data, s.budget_month, view)
    return OverviewRow(s.budget_month, s.cycle_open, m.income, m.plan, m.spent, m.income - m.spent, s.days_left)


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, ZERO) / len(values) if values else ZERO


def _averages(rows: list[OverviewRow]) -> Averages:
    closed = [r for r in rows if not r.open][:_AVERAGE_CYCLES]  # rows are newest first
    return Averages(
        _mean([r.income for r in closed]), _mean([r.plan for r in closed]), _mean([r.spent for r in closed]),
        _mean([r.balance for r in closed]), len(closed),
    )


def _history_row(category: str, months: tuple[str, ...], per_month: dict[str, dict[str, list[_Line]]]) -> HistoryRow:
    cells = []
    for month in months:
        plan, spent, count = _sum_lines(per_month[month].get(category, []))
        cells.append(HistoryCell(month, spent, plan, count))
    return HistoryRow(category, tuple(cells))


def _history(data: Data, view: View) -> History:
    months = tuple(s.budget_month for s in data.summaries if not s.cycle_open)  # oldest first
    per_month = {m: _by_category(_month(data, m, view).lines) for m in months}
    categories = sorted({c for grouped in per_month.values() for c in grouped})
    return History(months, tuple(_history_row(c, months, per_month) for c in categories))


def months_screen(data: Data, view: View) -> MonthsScreen:
    overview = [_overview_row(data, s, view) for s in reversed(data.summaries)]
    return MonthsScreen(_averages(overview), tuple(overview), _history(data, view))


# ---- Transactions ------------------------------------------------------------------------------------------


def _matches(e: LedgerEntry, t: Transaction, category: str | None, text: str | None) -> bool:
    if category is not None and e.category != category:
        return False
    return not text or text.lower() in f"{t.description} {t.comment}".lower()


def _group_key(e: LedgerEntry) -> tuple[bool, str, bool, str]:
    return (*_sub_key(e.category), *_sub_key(e.subcategory))


def _group(data: Data, month: str, view: View, rows: list[LedgerEntry]) -> TxGroup:
    total = -sum((value(e, view) or ZERO for e in rows if _is_spent(e, month)), ZERO)
    return TxGroup(rows[0].category, rows[0].subcategory, len(rows), total, tuple(_tx_row(data, e) for e in rows))


def transactions_screen(data: Data, month: str, view: View, category: str | None, text: str | None) -> TransactionsScreen:
    _summary(data, month)
    shown = [e for e in data.ledger if _wanted(data, e, month, view, category, text)]
    grouped: dict[tuple[bool, str, bool, str], list[LedgerEntry]] = {}
    for e in sorted(shown, key=_row_order):
        grouped.setdefault(_group_key(e), []).append(e)
    groups = tuple(_group(data, month, view, grouped[k]) for k in sorted(grouped))
    return TransactionsScreen(month, _to_review(data, month), groups)


# ---- Plan --------------------------------------------------------------------------------------------------


def _cells(months: tuple[str, ...], amounts: Mapping[str, Decimal]) -> tuple[PlanCell, ...]:
    return tuple(PlanCell(m, amounts.get(m, ZERO)) for m in months)


def _later_months(data: Data) -> tuple[str, ...]:
    ref = _reference(data)
    if ref is None:
        return ()
    return tuple(sorted({x.budget_month for x in data.plan_lines if x.budget_month > ref.budget_month}))


def plan_screen(data: Data, view: View) -> PlanScreen:
    months = _later_months(data)
    grid: dict[Key, dict[str, Decimal]] = {}
    for month in months:
        for key, amount in plan_cells(data.plan_lines, month, view, _rate_day(data, month), data.fx_rates).items():
            grid.setdefault(key, {})[month] = amount
    categories = []
    for category in sorted({k[0] for k in grid}):
        subs = sorted((k for k in grid if k[0] == category), key=lambda k: _sub_key(k[1]))
        totals = {m: sum((grid[k].get(m, ZERO) for k in subs), ZERO) for m in months}
        categories.append(PlanCategory(category, _cells(months, totals), tuple(PlanSub(k[1], _cells(months, grid[k])) for k in subs)))
    total = {m: sum((c.amount for x in categories for c in x.cells if c.month == m), ZERO) for m in months}
    return PlanScreen(months, tuple(categories), _cells(months, total))


# ---- Categories --------------------------------------------------------------------------------------------


def _cat_line(category: str, lines: list[_Line]) -> CatLine:
    plan, spent, count = _sum_lines(lines)
    ordered = sorted(lines, key=lambda x: _sub_key(x.key[1]))
    return CatLine(category, len(lines), spent, plan, count, tuple(CatSub(x.key[1], x.spent, x.plan, x.count) for x in ordered))


def categories_screen(data: Data, month: str, view: View) -> CategoriesScreen:
    _summary(data, month)
    grouped = _by_category(_month(data, month, view).lines)
    return CategoriesScreen(month, tuple(_cat_line(c, grouped[c]) for c in sorted(grouped)))


# ---- Meta --------------------------------------------------------------------------------------------------


def meta(data: Data) -> Meta:
    ref = _reference(data)
    open_month = ref.budget_month if ref is not None and ref.cycle_open else None
    to_review = sum(1 for e in data.ledger if open_month is not None and e.status == "unresolved" and e.budget_month == open_month)
    months = tuple(s.budget_month for s in reversed(data.summaries))
    return Meta(months, open_month, tuple(sorted(data.categories)), to_review, data.today)
