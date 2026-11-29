"""Screen numbers (MF-10/T1): STUB. Public names only; every function returns a neutral value and never raises."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from moneyflow.core.model import FxRate, Ledger, LedgerEntry, PlanLine, Transaction
from moneyflow.core.reports import MonthSummary

View = Literal["UAH", "USD", "ALL"]
State = Literal["unplanned", "over", "near", "ok"]
Key = tuple[str, str | None]
ZERO = Decimal(0)
_CENTS = Decimal("0.01")
_NEAR = Decimal("0.9")
_AVERAGE_CYCLES = 6
_PIE_SLICES = 5
_COMING_UP = 5

@dataclass(frozen=True)
class Data:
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


def value(entry: LedgerEntry, view: View) -> Decimal | None:
    return None


def spent_rows(ledger: Ledger, month: str, view: View) -> list[tuple[LedgerEntry, Decimal]]:
    return []


def income_rows(ledger: Ledger, month: str, view: View) -> list[tuple[LedgerEntry, Decimal]]:
    return []


def plan_value(line: PlanLine, view: View, rate_day: date, fx_rates: tuple[FxRate, ...]) -> Decimal | None:
    return None


def plan_cells(
    lines: Iterable[PlanLine], month: str, view: View, rate_day: date, fx_rates: tuple[FxRate, ...]
) -> dict[Key, Decimal]:
    return {}


def plan_total(
    lines: Iterable[PlanLine], month: str, view: View, cycle_start: date, fx_rates: tuple[FxRate, ...]
) -> Decimal:
    return ZERO


def state(plan: Decimal, spent: Decimal) -> State:
    return "ok"


def percent(part: Decimal, whole: Decimal) -> int | None:
    return None


def per_day_left(left: Decimal, days_left: int | None) -> Decimal | None:
    return None


class NoSuchMonth(LookupError):
    pass


def resolve_month(data: Data, month: str | None) -> str:
    return ""


_NO_HEADLINE = Headline(month="", start=date.min, end=None, open=False, day=None, days_total=None, days_left=None)


def cycle_screen(data: Data, month: str, view: View) -> CycleScreen:
    stats = Stats(ZERO, 0, ZERO, 0, ZERO, None, ZERO, None)
    return CycleScreen(headline=_NO_HEADLINE, stats=stats, categories=(), pie=(), coming_up=(), to_review=())


def months_screen(data: Data, view: View) -> MonthsScreen:
    return MonthsScreen(averages=Averages(ZERO, ZERO, ZERO, ZERO, 0), overview=(), history=History(months=(), rows=()))


def transactions_screen(
    data: Data, month: str, view: View, category: str | None, text: str | None
) -> TransactionsScreen:
    return TransactionsScreen(month="", to_review=(), groups=())


def plan_screen(data: Data, view: View) -> PlanScreen:
    return PlanScreen(months=(), categories=(), total=())


def categories_screen(data: Data, month: str, view: View) -> CategoriesScreen:
    return CategoriesScreen(month="", categories=())


def meta(data: Data) -> Meta:
    return Meta(months=(), open_month=None, categories=(), to_review_count=0, today=date.min)
