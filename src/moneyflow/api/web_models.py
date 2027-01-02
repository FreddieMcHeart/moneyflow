"""Response models of the web API: the shapes of `core.screens`, with money sent as a string rounded to 0.01."""

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, PlainSerializer

from moneyflow.services.to_review import Money, TxRow

# an exchange rate keeps four decimals
ExchangeRate = Annotated[
    Decimal, PlainSerializer(lambda rate: str(rate.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)), return_type=str)
]
State = Literal["unplanned", "over", "near", "ok"]


class PlanCell(BaseModel):
    month: str
    amount: Money
    currency: str | None = None
    native: Money | None = None
    change: Money | None = None


class NotLiveMark(BaseModel):
    live_at: str | None
    since: datetime


class WaitingSalary(BaseModel):
    transaction_id: str
    date: date
    amount: Money
    currency: str
    amount_uah: Money | None
    description: str


class PersonOut(BaseModel):
    email: str
    role: str
    listed: bool
    you: bool


class MeOut(BaseModel):
    email: str
    role: str
    people: bool
    language: str | None


class LanguageOut(BaseModel):
    language: str


class Meta(BaseModel):
    months: list[str]
    open_month: str | None
    categories: list[str]
    category_colours: dict[str, str]
    to_review_count: int
    today: date
    not_live: NotLiveMark | None
    waiting_salaries: list[WaitingSalary]
    base_currency: str
    currencies: list[str]
    months_by: str
    version: str
    me: MeOut


class SalaryOut(WaitingSalary):
    month: str | None
    start: date | None
    months: list[str]
    suggested_month: str


class PreviousOut(BaseModel):
    month: str | None
    end: date | None


class EffectOut(BaseModel):
    month: str
    start: date | None
    month_start: date | None
    start_changes: bool
    previous: PreviousOut
    moved: int
    counted_month: str | None


class Headline(BaseModel):
    month: str
    start: date
    end: date | None
    open: bool
    day: int | None
    days_total: int | None
    days_left: int | None


class Stats(BaseModel):
    income: Money
    income_count: int
    plan: Money
    plan_categories: int
    spent: Money
    spent_pct_of_plan: int | None
    left: Money
    per_day_left: Money | None


class SubLine(BaseModel):
    subcategory: str | None
    plan: Money
    spent: Money
    left: Money
    state: State
    count: int
    closed: bool


class CategoryLine(BaseModel):
    category: str
    plan: Money
    spent: Money
    left: Money
    state: State
    count: int
    subcategories: list[SubLine]


class PieSlice(BaseModel):
    label: str
    spent: Money
    share_pct: int
    rest: bool


class ComingUp(BaseModel):
    category: str
    subcategory: str | None
    plan: Money
    spent: Money
    left: Money
    due: date
    days: int


class CycleScreen(BaseModel):
    headline: Headline
    stats: Stats
    categories: list[CategoryLine]
    pie: list[PieSlice]
    coming_up: list[ComingUp]
    due_left: Money
    due_set: bool
    bank_to: date | None
    to_review: list[TxRow]


class Averages(BaseModel):
    income: Money
    plan: Money
    spent: Money
    balance: Money
    cycles_counted: int


class OverviewRow(BaseModel):
    month: str
    open: bool
    income: Money
    plan: Money
    spent: Money
    balance: Money
    days_left: int | None


class HistoryCell(BaseModel):
    month: str
    spent: Money
    plan: Money
    count: int


class HistoryRow(BaseModel):
    category: str
    cells: list[HistoryCell]


class History(BaseModel):
    months: list[str]
    rows: list[HistoryRow]


class MonthsScreen(BaseModel):
    averages: Averages
    overview: list[OverviewRow]
    history: History


class TxGroup(BaseModel):
    category: str | None
    subcategory: str | None
    count: int
    total: Money
    rows: list[TxRow]


class NotCountedRow(BaseModel):
    transaction_id: str
    date: date
    description: str
    account: str
    amount: Money
    currency: str
    note: str


class NotCountedOut(BaseModel):
    transaction_id: str
    note: str | None


class TransactionsScreen(BaseModel):
    month: str
    to_review: list[TxRow]
    groups: list[TxGroup]
    not_counted: list[NotCountedRow]


class PlanSubCell(PlanCell):
    due_day: int | None


class PlanSub(BaseModel):
    subcategory: str | None
    cells: list[PlanSubCell]


class IncomeCell(PlanSubCell):
    due_prev_month: bool
    payout_date: date | None


class IncomeSource(BaseModel):
    subcategory: str | None
    cells: list[IncomeCell]


class PlanCategory(BaseModel):
    category: str
    cells: list[PlanCell]
    subcategories: list[PlanSub]


class PlanRate(BaseModel):
    day: date
    rate: Money


class PlanScreen(BaseModel):
    months: list[str]
    categories: list[PlanCategory]
    total: list[PlanCell]
    rate: PlanRate | None = None
    open_month: str | None = None
    income: list[IncomeSource]
    income_total: list[PlanCell]
    left: list[PlanCell]


class CatEntry(BaseModel):
    category: str
    subcategories: list[str | None]


class CategoriesScreen(BaseModel):
    categories: list[CatEntry]


class PlanDueDayOut(BaseModel):
    updated: int


class PlanClosedOut(BaseModel):
    updated: int


class PlanLineOut(BaseModel):
    month: str
    category: str
    subcategory: str
    currency: str
    amount: Money


class RulingChangeOut(BaseModel):
    seq: int
    transaction_id: str
    old: dict | None
    new: dict | None
    source: str
    created_at: datetime
    who: str | None


class ColourOut(BaseModel):
    category: str
    colour: str


class RateOut(BaseModel):
    currency: str
    rate: ExchangeRate
    date: date


class KindTotal(BaseModel):
    kind: str
    amount: Money


class TotalOut(BaseModel):
    amount: Money
    currency: str
    rates: list[RateOut]
    by_kind: list[KindTotal]
    left_out: list[str]


class InvestmentOut(BaseModel):
    opening: Money
    contributed: Money
    withdrawn: Money
    over_withdrawn: Money


class AccountRowOut(BaseModel):
    id: str
    name: str
    kind: str
    owner: str
    currency: str
    balance: Money | None
    balance_uah: Money | None
    read_at: datetime | None
    stale: bool
    available: Money | None
    investment: InvestmentOut | None


class AccountsOut(BaseModel):
    total: TotalOut
    accounts: list[AccountRowOut]


class TransferOut(BaseModel):
    id: str
    date: date
    from_account: str
    to_account: str
    from_name: str
    to_name: str
    amount: Money
    currency: str
    note: str | None
    created_at: datetime
    same_as_bank_row: date | None = None


class CashEditOut(BaseModel):
    id: str
    date: date
    kind: str
    difference: Money
    counted: Money
    category: str | None
    subcategory: str | None
    created_at: datetime


class LoadProgress(BaseModel):
    step: int | None
    steps: int | None
    share: float
    doing: Literal["statement", "balances", "save"] | None
    grew: bool
    minutes_left: int | None


class LoadResult(BaseModel):
    added: int
    changed: int
    balances_ok: bool | None
    differences: int


class LoadError(BaseModel):
    code: str
    person: str | None = None


class HeldRow(BaseModel):
    day: date
    amount: Money
    currency: str
    account: str
    reason: str
    id: str
    description: str
    comment: str


class ChangedAnswer(BaseModel):
    id: str
    description: str
    comment: str
    day: date
    amount: Money
    currency: str
    account: str
    category: str | None
    subcategory: str | None


class BankLoadOut(BaseModel):
    can_load: bool
    state: Literal["never", "starting", "going", "done", "failed"]
    run: str | None
    by: Literal["button", "schedule"] | None
    started_at: datetime | None
    ended_at: datetime | None
    last_ok_at: datetime | None
    progress: LoadProgress | None
    result: LoadResult | None
    error: LoadError | None
    held: list[HeldRow]
    answers_changed: list[ChangedAnswer]
