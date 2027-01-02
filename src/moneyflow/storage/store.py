"""One storage API over MongoDB: connect picks the store from the URL scheme."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal

from pymongo.client_session import ClientSession

from moneyflow.core.cycles import Cycle
from moneyflow.core.model import (
    Account, BalanceRate, BankBalance, CashEdit, EntryChange, FxRate, Inputs, Ledger, PlanLine, RulingChange,
    Settings, StoredDocument, Transaction, Transfer,
)
from moneyflow.core.names import NameChange
from moneyflow.core.reports import MonthSummary
from moneyflow.core.screens import Cells, MarkedRow, StoredRow
from moneyflow.core.totals import AccountTotal
from moneyflow.storage import access, language, marks, mongo, result_docs
from moneyflow.storage.marks import NotLive
from moneyflow.storage.mongo import (
    BankLoad, BankLoadGoing, CannotLeaveOut, Counted, Counts, ImportCollision, ImportedRuling,
    LoadLost, NoRuling, NoSuchTransaction, NotCategorizable, NotHeld, Results, SignInFailed, VersionMoved, is_cloud,
)

__all__ = [
    "CannotLeaveOut", "Connection", "Counted", "Counts", "ImportCollision", "ImportedRuling", "NoRuling", "NoSuchTransaction", "NotCategorizable",
    "LOAD_LEASE", "START_LEASE", "BankLoad", "BankLoadGoing", "LoadLost", "NotHeld", "NotLive", "Results",
    "SignInFailed", "VersionMoved",
    "is_cloud",
]

Connection = mongo.MongoStore
LOAD_LEASE = mongo.LOAD_LEASE
START_LEASE = mongo.START_LEASE
COLLECTIONS = mongo.COLLECTIONS
CLOUD_REFUSED = mongo.CLOUD_REFUSED
RESULTS = mongo.RESULTS
OLD_RESULTS = mongo.OLD_RESULTS

_MONGO = frozenset({"mongodb", "mongodb+srv"})


def _backend(url: str):
    scheme, separator, _ = url.partition("://")
    if scheme in _MONGO and separator:
        return mongo
    raise ValueError(f"unsupported storage scheme {scheme if separator else ''!r}")


def connect(url: str, who: str = "command line"):
    return _backend(url).connect(url, who)


def migrate(url: str) -> None:
    _backend(url).migrate(url)


def load_ledger(conn) -> Ledger:
    return mongo.load_ledger(conn)


def load_version(conn) -> int:
    return mongo.load_version(conn)


def load_results(conn) -> Results:
    return mongo.load_results(conn)


def same_results(stored: Results, derived: Results) -> bool:
    return mongo.same_results(stored, derived)


def references(inputs: Inputs) -> dict[str, set[str]]:
    return mongo.references(inputs)


def result_documents(ledger: Ledger, *, summaries: Iterable[MonthSummary], inputs: Inputs) -> Results:
    return result_docs.result_documents(ledger, summaries=summaries, inputs=inputs)


def save[T](
    conn, *, version: int, write: Callable[[ClientSession], T], stored: Results, derived: Results
) -> T:
    """See `mongo.save`."""
    return mongo.save(conn, version=version, write=write, stored=stored, derived=derived)


def save_balances(conn, balances: Iterable[BankBalance], rates: Iterable[BalanceRate]) -> tuple[str, ...]:
    """Upsert bank balances and rates; the ids of the skipped accounts."""
    return mongo.save_balances(conn, balances, rates)


def load_balances(conn) -> tuple[dict[str, BankBalance], dict[str, BalanceRate]]:
    """Balances by account id and rates by currency."""
    return mongo.load_balances(conn)


def counts(conn) -> dict[str, int]:
    """Row counts per collection."""
    return mongo.counts(conn)


def settings_document(settings: Settings) -> dict:
    return mongo.settings_document(settings)


def put_settings(conn, settings: Settings, *, session: ClientSession) -> None:
    mongo.put_settings(conn, settings, session=session)


def load_settings(conn) -> Settings:
    return mongo.load_settings(conn)


def load_inputs(conn, *, today: date) -> Inputs:
    return mongo.load_inputs(conn, today=today)


def load_category_colours(conn) -> dict[str, str]:
    return mongo.load_category_colours(conn)


def load_category_names(conn) -> frozenset[str]:
    return mongo.load_category_names(conn)


def set_category_colour(conn, name: str, colour: str) -> None:
    return mongo.set_category_colour(conn, name, colour)


def set_plan_amount(conn, month: str, category: str, subcategory: str, currency: str, amount: Decimal) -> PlanLine:
    return mongo.set_plan_amount(conn, month, category, subcategory, currency, amount)


def set_due_day(
    conn, month: str, category: str, subcategory: str, due_day: int | None, forward: bool, prev_month: bool = False
) -> int:
    return mongo.set_due_day(conn, month, category, subcategory, due_day, forward, prev_month)


def set_line_closed(conn, month: str, category: str, subcategory: str, closed: bool) -> int:
    return mongo.set_line_closed(conn, month, category, subcategory, closed)


def load_plan_lines(conn, *, first: str | None = None, last: str | None = None) -> tuple[PlanLine, ...]:
    return mongo.load_plan_lines(conn, first=first, last=last)


def load_cycles(conn) -> tuple[Cycle, ...]:
    return mongo.load_cycles(conn)


def refuse_old_results(conn) -> None:
    mongo.refuse_old_results(conn)


def load_account_totals(conn) -> dict[str, AccountTotal]:
    """By account id."""
    return mongo.load_account_totals(conn)


def load_owner_names(conn) -> dict[str, str]:
    return mongo.load_owner_names(conn)


def load_transfers(conn) -> tuple[Transfer, ...]:
    return mongo.load_transfers(conn)


def load_cash_edits(conn) -> tuple[CashEdit, ...]:
    return mongo.load_cash_edits(conn)


def load_category_entries(conn, category: str) -> Ledger:
    return mongo.load_category_entries(conn, category)


def load_month_cells(conn, month: str) -> Cells:
    return mongo.load_month_cells(conn, month)


def load_all_cells(conn) -> dict[str | None, Cells]:
    return mongo.load_all_cells(conn)


def load_rows(conn, month: str, statuses: tuple[str, ...]) -> tuple[StoredRow, ...]:
    return mongo.load_rows(conn, month, statuses)


def count_unresolved(conn) -> int:
    return mongo.count_unresolved(conn)


def load_official_rates(conn) -> tuple[FxRate, ...]:
    return mongo.load_official_rates(conn)


def load_account_names(conn) -> dict[str, str]:
    return mongo.load_account_names(conn)


def load_not_live(conn) -> dict | None:
    """`live_at` and `since` of the "not live" mark, None without it."""
    return marks.load_not_live(conn)


def latest_bank_day(conn) -> date | None:
    return mongo.latest_bank_day(conn)


def find_transactions(conn, **kw) -> list[dict]:
    """Facts joined to ledger entries, newest first; see `mongo.find_transactions`, the keyword arguments are the same."""
    return mongo.find_transactions(conn, **kw)


def stale_transaction_ids(conn, source_ids: Iterable[str]) -> list[str]:
    return mongo.stale_transaction_ids(conn, source_ids)


def replace_imported(conn, **incoming) -> dict[str, Counts]:
    """The importer's one write: see `mongo.replace_imported`; the keyword arguments are the same."""
    return mongo.replace_imported(conn, **incoming)


def add_category(conn, name: str) -> None:
    return mongo.add_category(conn, name)


def rename_category(conn, old: str, new: str) -> None:
    return mongo.rename_category(conn, old, new)


def remove_category(conn, name: str) -> None:
    return mongo.remove_category(conn, name)


def add_subcategory(conn, category: str, name: str) -> None:
    return mongo.add_subcategory(conn, category, name)


def rename_subcategory(conn, category: str, old: str, new: str) -> None:
    return mongo.rename_subcategory(conn, category, old, new)


def refuse_used_subcategory(conn, category: str, name: str) -> None:
    mongo.refuse_used_subcategory(conn, category, name)


def remove_subcategory(conn, category: str, name: str) -> None:
    return mongo.remove_subcategory(conn, category, name)


def load_subcategories(conn) -> tuple[tuple[str, str, datetime], ...]:
    return mongo.load_subcategories(conn)


def imported_override_count(conn) -> int:
    """Rulings with created_by "import" whose id starts "override:"."""
    return mongo.imported_override_count(conn)


def adopt_imported_overrides(conn) -> int:
    """Flip exactly those rulings to created_by "operator" in one transaction; the modified count."""
    return mongo.adopt_imported_overrides(conn)


def stored_accounts(conn) -> tuple[Account, ...]:
    """The stored accounts, sorted by id."""
    return mongo.stored_accounts(conn)


def set_category_ruling(
    conn, transaction_id: str, category: str, subcategory: str | None, *, session: ClientSession
) -> RulingChange:
    return mongo.set_category_ruling(conn, transaction_id, category, subcategory, session=session)


def clear_category_ruling(conn, transaction_id: str, *, session: ClientSession) -> RulingChange:
    return mongo.clear_category_ruling(conn, transaction_id, session=session)


def set_salary_month(
    conn, transaction_id: str, month: str, start: date | None, *, session: ClientSession
) -> RulingChange | None:
    return mongo.set_salary_month(conn, transaction_id, month, start, session=session)


def clear_salary_month(conn, transaction_id: str, *, session: ClientSession) -> RulingChange:
    return mongo.clear_salary_month(conn, transaction_id, session=session)


def load_transaction_rows(conn, transaction_id: str) -> tuple[StoredRow, ...]:
    return mongo.load_transaction_rows(conn, transaction_id)


def load_waiting_rows(conn) -> tuple[StoredRow, ...]:
    return mongo.load_waiting_rows(conn)


def load_income_account_ids(conn) -> frozenset[str]:
    return mongo.load_income_account_ids(conn)


def load_salary_answer(conn, transaction_id: str) -> tuple[str, date | None] | None:
    return mongo.load_salary_answer(conn, transaction_id)


def load_ruling_changes(conn, transaction_id: str) -> tuple[RulingChange, ...]:
    return mongo.load_ruling_changes(conn, transaction_id)


def load_access(conn) -> dict[str, str]:
    """The stored role of each address."""
    return access.load_access(conn)


def set_access(conn, email: str, role: str, *, listed: Sequence[str] | None, actor: str | None) -> str | None:
    """See `access.set_access`."""
    return access.set_access(conn, email, role, listed=listed, actor=actor)


def language_of(conn, email: str) -> str | None:
    """See `language.language_of`."""
    return language.language_of(conn, email)


def set_language(conn, email: str, chosen: str) -> None:
    """See `language.set_language`."""
    language.set_language(conn, email, chosen)


def load_bank_load(conn) -> BankLoad | None:
    return mongo.load_bank_load(conn)


def take_bank_load(conn, *, run: str, now: datetime) -> BankLoad | None:
    return mongo.take_bank_load(conn, run=run, now=now)


def start_bank_load(conn, *, run: str, now: datetime) -> BankLoad | None:
    return mongo.start_bank_load(conn, run=run, now=now)


def refuse_bank_start(conn, run: str, *, now: datetime) -> None:
    mongo.refuse_bank_start(conn, run, now=now)


def load_token_person(conn, token_env: str) -> str | None:
    return mongo.load_token_person(conn, token_env)


def step_bank_load(conn, run: str, fields: Mapping[str, object], *, session: ClientSession | None = None) -> None:
    mongo.step_bank_load(conn, run, fields, session=session)


def find_held(conn, transaction_id: str, *, now: datetime) -> Transaction:
    return mongo.find_held(conn, transaction_id, now=now)


def take_from_held(conn, transaction_id: str, new: object, *, now: datetime, session: ClientSession) -> None:
    mongo.take_from_held(conn, transaction_id, new, now=now, session=session)


def take_answer_changed(conn, transaction_id: str, *, now: datetime) -> None:
    mongo.take_answer_changed(conn, transaction_id, now=now)


def now_ms() -> datetime:
    return mongo.now_ms()


def to_document(collection: str, row: dict) -> StoredDocument:
    return mongo.to_document(collection, row)


def stored_documents(
    conn, wanted: Iterable[tuple[str, dict]], *, session: ClientSession | None = None
) -> tuple[StoredDocument, ...]:
    return mongo.stored_documents(conn, wanted, session=session)


def with_documents(inputs: Inputs, before: Iterable[StoredDocument], after: Iterable[StoredDocument]) -> Inputs:
    return mongo.with_documents(inputs, before, after)


def replace_documents(
    conn, before: Iterable[StoredDocument], after: Iterable[StoredDocument], *, session: ClientSession
) -> None:
    mongo.replace_documents(conn, before, after, session=session)


def append_entry_change(
    conn, *, kind: str, key: str, before: Iterable[StoredDocument], after: Iterable[StoredDocument],
    session: ClientSession,
) -> EntryChange:
    return mongo.append_entry_change(conn, kind=kind, key=key, before=before, after=after, session=session)


def load_entry_changes(conn) -> list[EntryChange]:
    return mongo.load_entry_changes(conn)


def refuse_not_counted(conn, transaction_id: str) -> None:
    mongo.refuse_not_counted(conn, transaction_id)


def refuse_counted_again(conn, transaction_id: str) -> None:
    mongo.refuse_counted_again(conn, transaction_id)


def set_not_counted(conn, transaction_id: str, note: str, *, session: ClientSession) -> RulingChange:
    return mongo.set_not_counted(conn, transaction_id, note, session=session)


def clear_not_counted(conn, transaction_id: str, *, session: ClientSession) -> RulingChange:
    return mongo.clear_not_counted(conn, transaction_id, session=session)


def load_marked_rows(conn) -> tuple[MarkedRow, ...]:
    return mongo.load_marked_rows(conn)


def refuse_category_edit(conn, transaction_id: str) -> None:
    mongo.refuse_category_edit(conn, transaction_id)


def refuse_unknown_names(conn, category: str, subcategory: str | None) -> None:
    mongo.refuse_unknown_names(conn, category, subcategory)


def transaction_exists(conn, transaction_id: str) -> bool:
    return mongo.transaction_exists(conn, transaction_id)


def load_name_changes(conn) -> tuple[NameChange, ...]:
    return mongo.load_name_changes(conn)


def insert_transfer(conn, transfer: Transfer, *, session: ClientSession) -> None:
    mongo.insert_transfer(conn, transfer, session=session)


def delete_transfer(conn, transfer_id: str, *, session: ClientSession) -> None:
    mongo.delete_transfer(conn, transfer_id, session=session)


def insert_cash_edit(conn, edit: CashEdit, *, session: ClientSession) -> None:
    mongo.insert_cash_edit(conn, edit, session=session)


def delete_cash_edit(conn, edit_id: str, *, session: ClientSession) -> None:
    mongo.delete_cash_edit(conn, edit_id, session=session)
