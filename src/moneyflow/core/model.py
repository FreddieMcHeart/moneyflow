"""Core data model: frozen dataclasses, every field required, no defaults."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True)
class Owner:
    id: str
    display: str
    counterparty_strings: tuple[str, ...]
    budget: bool


@dataclass(frozen=True)
class Account:
    id: str
    name: str
    currency: str
    owner: str
    role: str
    include: bool
    cash_from: date | None  # the cash account's cutover date; set if and only if kind is "cash"
    fx_income_floor_step: Decimal  # floor step for a USD income row on this account (5 unless the FOP account)
    cash_opening: Decimal | None  # opening cash balance; set only on the account whose cash_from is set
    kind: Literal["bank", "cash", "debt", "investment"]
    opening_balance: Decimal | None = None  # set only on debt and investment accounts
    note: str | None = None  # a debt or investment account's note
    pull: Literal["always", "on-demand", "never"] = "never"
    token_env: str | None = None


@dataclass(frozen=True)
class FxRate:
    id: str
    date: date
    rate: Decimal
    kind: Literal["sell", "official", "effective", "midpoint"]
    method: str


@dataclass(frozen=True)
class PlanLine:
    id: str
    budget_month: str
    category: str
    subcategory: str
    currency: str
    amount: Decimal
    source: str | None
    handed_over: bool
    due_day: int | None = None  # 1..31, the day of the month the payment is due; None: no fixed day
    closed: bool = False  # closed by hand: nothing more is expected on the line this month
    due_prev_month: bool = False  # Income only: due_day is a day of the month before the budget month


@dataclass(frozen=True)
class Transaction:
    id: str
    account_id: str
    date: date
    time: datetime
    amount: Decimal  # positive, as in the bank export
    currency: str
    direction: Literal["income", "expense"]
    mcc: int | None
    description: str
    comment: str
    source: Literal["bank", "manual"]


@dataclass(frozen=True)
class Rule:
    id: str
    kind: Literal[
        "categorize", "exclude", "credit_repayment", "cancellation", "person_return", "investment_withdrawal"
    ]
    priority: int
    ordinal: int  # position in the source file
    match: Mapping[str, object]
    result: Mapping[str, str | bool | None]  # categorize: category, subcategory; exclude: reason, optional paired
    active: bool
    created_by: str


@dataclass(frozen=True)
class Ruling:
    id: str
    transaction_id: str
    kind: Literal["category", "exclude", "white_card", "split", "reimbursement", "debt", "attribute", "counted_on"]
    payload: Mapping[str, str | None]  # category: category, subcategory, note; reimbursement: subcategory optional; exclude: reason, note; white_card: empty; counted_on: date (YYYY-MM-DD), part (None: the whole row)
    created_by: str


@dataclass(frozen=True)
class LedgerEntry:
    transaction_id: str
    part: int
    date: date
    account_id: str
    category: str | None
    subcategory: str | None
    amount: Decimal  # signed: expense -, income and reimbursement +
    currency: str
    status: Literal["kept", "excluded", "unresolved", "outside_cycle", "waiting"]
    reason: str | None
    decided_by: str | None
    direction: Literal["income", "expense", "reimbursement"]  # set by ingest, changed only by reclassify
    via: str | None  # the reclassify rule or ruling that changed the row: rule:<id> / ruling:<id>
    budget_month: str | None  # "YYYY-MM" of the cycle the row falls in
    amount_uah: Decimal | None  # signed value in the base currency; None until converted
    rate: Decimal | None  # UAH per unit for a converted foreign-currency row
    rate_kind: str | None


@dataclass(frozen=True)
class Transfer:
    id: str
    date: date
    time: datetime
    from_account: str
    to_account: str
    amount: Decimal
    currency: str
    note: str | None
    created_at: datetime


@dataclass(frozen=True)
class CashEdit:
    id: str
    date: date
    time: datetime
    kind: Literal["spending", "income", "correction"]
    difference: Decimal  # signed, counted minus the app's number, never 0
    counted: Decimal
    category: str | None
    subcategory: str | None
    created_at: datetime


@dataclass(frozen=True)
class BankBalance:
    """What the bank said an account holds at `read_at`; not part of the build's inputs."""

    account_id: str
    amount: Decimal
    currency: str
    read_at: datetime
    credit_limit: Decimal | None


@dataclass(frozen=True)
class BalanceRate:
    currency: str
    rate: Decimal
    date: date


@dataclass(frozen=True)
class Settings:
    base_currency: str
    months: Literal["salary", "calendar"]
    first_month: str | None  # YYYY-MM, set if and only if months is "calendar"
    usd_floor_step: Decimal  # for USD rows that aren't income

    @property
    def currencies(self) -> tuple[str, ...]:
        """What can be counted."""
        return ("UAH", "USD") if self.base_currency == "UAH" else (self.base_currency,)


NO_SETTINGS = Settings("UAH", "salary", None, Decimal(5))  # a database without the document


@dataclass(frozen=True)
class Inputs:
    owners: tuple[Owner, ...]
    accounts: tuple[Account, ...]
    transactions: tuple[Transaction, ...]
    rules: tuple[Rule, ...]
    rulings: tuple[Ruling, ...]
    categories: frozenset[str]
    fx_rates: tuple[FxRate, ...]
    today: date  # filled by services from the clock; core never reads one
    transfers: tuple[Transfer, ...]
    cash_edits: tuple[CashEdit, ...]
    settings: Settings


@dataclass(frozen=True)
class RulingChange:
    seq: int
    transaction_id: str
    old: dict | None
    new: dict | None
    source: str
    created_at: datetime
    who: str | None


@dataclass(frozen=True)
class StoredDocument:
    """One document as it is stored, with the collection it is in."""

    collection: str
    document: dict


@dataclass(frozen=True)
class EntryChange:
    """One change of an entry made by the command: the stored documents before and after it."""

    seq: int
    kind: str
    key: str
    before: tuple[StoredDocument, ...]
    after: tuple[StoredDocument, ...]
    created_at: datetime


Ledger = tuple[LedgerEntry, ...]


class CodedRefusal(Exception):
    """A refusal that carries its own code and params for the API (MF-58); the text is the detail."""

    def __init__(self, detail: str, code: str, **params: object) -> None:
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.params = params


class BuildRefused(Exception):
    def __init__(
        self, reason: str, transaction_id: str | None, *, code: str | None = None, group: tuple[str, ...] = (),
        refusal: str | None = None, params: Mapping[str, object] | None = None,
    ):
        super().__init__(reason if transaction_id is None else f"{reason} (transaction {transaction_id})")
        self.reason = reason
        self.transaction_id = transaction_id
        self.code = code
        self.group = group
        # the code the API sends when `code` has none: `code` also feeds held rows and the state of a load
        self.refusal = refusal
        self.params = dict(params or {})
