"""New bank rows, the rates they need and the entries they can't be built without, saved in one change."""

import re
import sys
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from functools import cache
from pathlib import Path

from pymongo.client_session import ClientSession

from moneyflow.adapters import bank_files, rates
from moneyflow.core.cross_owner import waiting
from moneyflow.core.cycles import counted_days
from moneyflow.core.model import Account, BuildRefused, FxRate, Inputs, Transaction
from moneyflow.core.rate_dates import needed_dates
from moneyflow.services import entries
from moneyflow.services.change import Proposed, apply_change, no_check
from moneyflow.services.entry_checks import Documents, EntryRefused
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused

_NOTE = "bank-import"
_HOLDS = 20  # builds after the first one, each with more rows held aside


@dataclass(frozen=True)
class Options:
    """What the operator says about rows of the pull, by transaction id."""

    months: Mapping[str, str] = field(default_factory=dict)  # YYYY-MM
    counted_on: Mapping[str, str] = field(default_factory=dict)  # YYYY-MM-DD
    exclude: Mapping[str, str] = field(default_factory=dict)  # a reason
    white_cards: Mapping[str, tuple[str, str | None]] = field(default_factory=dict)  # category, subcategory
    replace: bool = False  # --exclude and --white-card take the place of the other answer
    note: str = _NOTE  # of what --exclude writes
    take_back: frozenset[str] = frozenset()  # transfers whose white-card goes; only `save_rows` sets it


@dataclass(frozen=True)
class Imported:
    """What one run saved."""

    added: tuple[str, ...]  # transaction ids, sorted
    changed: tuple[str, ...]
    rates: tuple[FxRate, ...]
    entries: tuple[int, ...]  # their numbers in the log
    no_sell_rate: bool  # Monobank gave no rate for today; the run went on


@dataclass(frozen=True)
class Held:
    """A row the ledger refused, kept out of the save."""

    row: Transaction
    reason: str


@dataclass(frozen=True)
class Changed:
    """A transfer whose answer a save took back, and where it was counted."""

    row: Transaction
    category: str | None
    subcategory: str | None


@dataclass(frozen=True)
class Saved:
    """What one load saved and what it held aside."""

    imported: Imported
    held: tuple[Held, ...]
    changed: tuple[Changed, ...] = ()


@dataclass(frozen=True)
class _Plan:
    """What the files and the options change on one reading of the inputs."""

    inputs: Inputs  # with the rows and the entries in them
    before: Documents  # the stored rows that change
    after: Documents  # the rows to store
    entries: tuple[entries.Replacement, ...]

    @property
    def changed(self) -> tuple[str, ...]:
        return tuple(sorted(d.document["_id"] for d in self.before))

    @property
    def added(self) -> tuple[str, ...]:
        return tuple(sorted({d.document["_id"] for d in self.after} - set(self.changed)))


def _read_files(directory: Path, accounts: tuple[Account, ...]) -> tuple[Transaction, ...]:
    """The rows of the CSVs; a refusal names a file or an account, never what a cell holds."""
    if not directory.is_dir():
        raise EntryRefused(f"no directory: {directory}")
    bank = tuple(a for a in accounts if a.kind == "bank")
    known = {a.id for a in bank}
    for path in sorted(directory.glob("*.csv")):
        account_id = bank_files.account_of(path.name, known)
        if account_id not in known:
            raise EntryRefused(f"{path.name}: no bank account {account_id}")
    try:
        return bank_files.read_raw(directory, bank)
    except bank_files.BadFile as bad:
        raise EntryRefused(str(bad)) from bad
    except OSError as error:
        raise EntryRefused(f"{Path(error.filename or directory).name}: the file can't be read") from error


def _row_changes(conn: store.Connection, rows: tuple[Transaction, ...]) -> tuple[Documents, Documents]:
    """The stored rows that change and the rows to store: the new and the changed, compared as documents."""
    documents = [store.to_document("transactions", asdict(row)) for row in rows]
    found = store.stored_documents(conn, [("transactions", {"_id": {"$in": [row.id for row in rows]}})])
    stored = {d.document["_id"]: d for d in found}
    manual = sorted(i for i, d in stored.items() if d.document["source"] == "manual")
    if manual:
        raise EntryRefused(f"a bank row has the id of a manual transaction: {', '.join(manual)}")
    after = tuple(
        d for d in documents if d.document["_id"] not in stored or stored[d.document["_id"]].document != d.document
    )
    before = tuple(stored[d.document["_id"]] for d in after if d.document["_id"] in stored)
    return before, after


def _asked(options: Options) -> Iterator[tuple[str, str, str, dict]]:
    """Each option as (its name, the transaction, the kind of entry, the entry's JSON object)."""
    for key, (category, subcategory) in sorted(options.white_cards.items()):
        yield "--white-card", key, "white-card", {"category": category, "subcategory": subcategory}
    for key, month in sorted(options.months.items()):
        yield "--month", key, "month", {"budget_month": month}
    for key, day in sorted(options.counted_on.items()):
        yield "--counted-on", key, "counted-on", {"date": day}
    for key, reason in sorted(options.exclude.items()):
        yield "--exclude", key, "exclude", {"reason": reason, "note": options.note}


def _replaced(conn: store.Connection, inputs: Inputs, options: Options) -> Iterator[entries.Replacement]:
    """The removal of each answer taken back, and with `replace` of each that --exclude or --white-card takes the
    place of."""
    removed = [("white-card", options.take_back)]
    if options.replace:
        removed += [("white-card", options.exclude), ("exclude", options.white_cards)]
    for kind, keys in removed:
        for key in sorted(keys):
            if one := entries.removal(conn, kind, key, inputs):
                yield one


def _entries(
    conn: store.Connection, inputs: Inputs, options: Options, in_files: set[str]
) -> tuple[Inputs, tuple[entries.Replacement, ...]]:
    """The entries the options remove, add or change, each made on the inputs with the ones before it."""
    absent = sorted(set(options.white_cards) - in_files)
    if absent and not options.replace:
        raise EntryRefused(f"--white-card={absent[0]}: the row is not in the files of this pull")
    found = list(_replaced(conn, inputs, options))
    for one in found:
        inputs = store.with_documents(inputs, one.before, one.after)
    for option, key, kind, raw in _asked(options):
        try:
            one = entries.replacement(conn, kind, {"transaction": key, **raw}, inputs)
        except EntryRefused as refusal:
            raise EntryRefused(f"{option}={key}: {refusal}") from refusal
        if not one.same:
            inputs = store.with_documents(inputs, one.before, one.after)
            found.append(one)
    return inputs, tuple(found)


def _refuse_salaries(inputs: Inputs, months: Mapping[str, str]) -> None:
    """A salary given a month that it would start before the 1st with no word about it."""
    dates = {t.id: t.date for t in inputs.transactions}
    ruled = counted_days(inputs)
    for key, month in sorted(months.items()):
        first = date.fromisoformat(f"{month}-01")
        if dates[key] < first and (key, 0) not in ruled:
            raise EntryRefused(
                f"{key} is dated {dates[key]}, before {month}: with --month={key}={month} add "
                f"--counted-on={key}={first} to start the month on the 1st, or --counted-on={key}={dates[key]} "
                "to start it that day"
            )


def _plan(conn: store.Connection, inputs: Inputs, rows: tuple[Transaction, ...], options: Options) -> _Plan:
    before, after = _row_changes(conn, rows)
    inputs, found = _entries(conn, store.with_documents(inputs, before, after), options, {row.id for row in rows})
    _refuse_salaries(inputs, options.months)
    return _Plan(inputs, before, after, found)


def _rated(inputs: Inputs, found: tuple[FxRate, ...]) -> tuple[Inputs, Documents]:
    """The inputs with the rates they don't have yet, and the documents of those."""
    documents: Documents = ()
    stored = {r.id for r in inputs.fx_rates}
    for rate in found:
        if rate.id not in stored:
            inputs, added = entries.with_rate(inputs, rate)
            documents += added
    return inputs, documents


def _fetch_rates(inputs: Inputs, fetch: Callable[[str], bytes]) -> tuple[tuple[FxRate, ...], bool]:
    """Today's sell rate and the official rates the rows need; True when Monobank gave none.

    With a base other than UAH nothing is converted and nothing is asked.
    """
    if inputs.settings.base_currency != "UAH":
        return (), False
    found: tuple[FxRate, ...] = ()
    no_sell = False
    if not any(r.kind == "sell" and r.date == inputs.today for r in inputs.fx_rates):
        try:
            found = (rates.monobank_sell(inputs.today, fetch),)
        except rates.NoRate:
            no_sell = True
    days = needed_dates(_rated(inputs, found)[0])
    return found + tuple(rates.official_usd(day, fetch) for day in days), no_sell


def _proposal(
    conn: store.Connection, plan: _Plan, fetched: tuple[FxRate, ...], no_sell: bool,
    guard: Callable[[ClientSession], None],
) -> Proposed[Imported]:
    inputs, rate_documents = _rated(plan.inputs, fetched)
    saved = {d.document["_id"] for d in rate_documents}

    def write(session) -> Imported:
        guard(session)
        before = (*plan.before, *(d for e in plan.entries for d in e.before))
        after = (*plan.after, *rate_documents, *(d for e in plan.entries for d in e.after))
        if before or after:  # a save of stale results alone validates nothing, as `rebuild`
            store.replace_documents(conn, before, after, session=session)
        numbers = tuple(
            store.append_entry_change(
                conn, kind=e.kind, key=e.key, before=e.before, after=e.after, session=session
            ).seq
            for e in plan.entries
        )
        return Imported(plan.added, plan.changed, tuple(r for r in fetched if r.id in saved), numbers, no_sell)

    return Proposed(inputs, write, no_check)


def _without_amounts(refusal: BuildRefused) -> BuildRefused:
    """The refusals of the build that carry amounts, said again without them."""
    key = refusal.transaction_id
    if refusal.reason.startswith("repaid "):
        return BuildRefused("a debt row repays more than is owed", key)
    if not refusal.reason.startswith("cross-owner transfer"):
        return refusal
    if "white-card leg(s) listed" in refusal.reason:
        return BuildRefused("the money reached the other owner's pulled card, it is no white-card spending", key)
    counts = re.search(r"(\d+) detected expense leg\(s\) but (\d+) income partner", refusal.reason)
    if counts and counts[2] != "0":
        return BuildRefused(
            f"{counts[1]} transfer(s) to the other owner's card but {counts[2]} income row(s) there; "
            f"if this one has no pair, add --exclude={key}=cross-owner-unpaired", key
        )
    return BuildRefused(
        "a transfer to the other owner's card that has no income row of its own there; if it is spending, "
        f"add --white-card={key}=CATEGORY[/SUBCATEGORY]", key
    )


def import_rows(
    conn: store.Connection, rows: tuple[Transaction, ...], options: Options, *, today: date,
    fetch: Callable[[str], bytes], guard: Callable[[ClientSession], None], always: bool = False,
) -> Imported:
    """Save `rows`; `guard(session)` runs first inside the save. A BuildRefused comes through as the build made it.

    With nothing to write there is no save and no guard, unless `always`.
    """
    inputs = store.load_inputs(conn, today=today)
    first = _plan(conn, inputs, rows, options)
    fetched, no_sell = _fetch_rates(first.inputs, fetch)  # never inside the change

    def propose(current: Inputs) -> Proposed[Imported]:
        return _proposal(conn, _plan(conn, current, rows, options), fetched, no_sell, guard)

    nothing = not (always or first.after or first.entries or fetched)
    _, saved = apply_change(conn, propose, today=today, only_if_different=nothing)
    return saved or Imported((), (), (), (), no_sell)


def _to_hold(
    conn: store.Connection, refusal: BuildRefused, rows: tuple[Transaction, ...], options: Options
) -> tuple[Held, ...]:
    """The new rows the refusal names, but not those that have an option of their own."""
    named = set(refusal.group or (refusal.transaction_id,))
    found = store.stored_documents(conn, [("transactions", {"_id": {"$in": [row.id for row in rows]}})])
    new = named - {d.document["_id"] for d in found}
    new -= {*options.months, *options.counted_on, *options.exclude, *options.white_cards}
    return tuple(Held(row, refusal.code or "other") for row in rows if row.id in new)


def _taken_back(inputs: Inputs, refusal: BuildRefused, options: Options) -> tuple[Changed, ...]:
    """The transfers of a late second side whose answers can go; none when the new rows have to be held."""
    if refusal.code != "second_side_late":
        return ()
    found = {key: {r.kind: r.payload for r in inputs.rulings if r.transaction_id == key} for key in refusal.group}
    transfers = {key: kinds for key, kinds in found.items() if "white_card" in kinds}
    named = {*options.months, *options.counted_on, *options.exclude, *options.white_cards}
    if (len(transfers) * 2 != len(found) or named & transfers.keys()
            # a split, a day, a debt or a reimbursement can't stay on a transfer, and only a person removes it
            or any(kinds.keys() - {"white_card", "category"} for kinds in transfers.values())):
        return ()
    rows = {t.id: t for t in inputs.transactions}
    return tuple(
        Changed(rows[key], kinds.get("category", {}).get("category"), kinds.get("category", {}).get("subcategory"))
        for key, kinds in transfers.items())


def _waiting(inputs: Inputs, rows: tuple[Transaction, ...], options: Options) -> tuple[Held, ...]:
    """The new transfers to an owner whose rows don't reach their day yet. Saved now, such a row would stop every
    load from the owner's next row on."""
    stored = {t.id for t in inputs.transactions}
    new = tuple(row for row in rows if row.id not in stored)
    answered = {*options.exclude, *options.white_cards}
    waits = waiting(replace(inputs, transactions=(*inputs.transactions, *new))) - answered
    return tuple(Held(row, "waits_for_rows") for row in new if row.id in waits)


def _without(rows: tuple[Transaction, ...], held: tuple[Held, ...]) -> tuple[Transaction, ...]:
    out = {one.row.id for one in held}
    return tuple(row for row in rows if row.id not in out)


def save_rows(
    conn: store.Connection, rows: tuple[Transaction, ...], options: Options, *, today: date,
    fetch: Callable[[str], bytes], guard: Callable[[ClientSession, tuple[Held, ...], tuple[Changed, ...]], None],
) -> Saved:
    """`import_rows`, holding aside the new rows the build refuses, but a late second side takes back the answers
    of its transfers where it can. `guard` gets the held rows and those answers inside the save."""
    fetch = cache(fetch)  # each build asks for the same rates
    inputs = store.load_inputs(conn, today=today)
    held: tuple[Held, ...] = ()
    changed: tuple[Changed, ...] = ()
    for tries_left in range(_HOLDS, -1, -1):
        while waits := _waiting(inputs, rows, options):  # a held row may be the one another transfer counted on
            held += waits
            rows = _without(rows, waits)
        try:
            return Saved(import_rows(
                conn, rows, options, today=today, fetch=fetch,
                guard=lambda session: guard(session, held, changed)), held, changed)
        except BuildRefused as refusal:
            if tries_left and (back := _taken_back(store.load_inputs(conn, today=today), refusal, options)):
                changed += back
                options = replace(options, take_back=options.take_back | {one.row.id for one in back})
                continue
            found = _to_hold(conn, refusal, rows, options)
            if not (found and tries_left):
                raise
            held += found
            rows = _without(rows, found)
    raise AssertionError("unreachable: the last try raises")


def bank_import(
    conn: store.Connection, directory: Path, options: Options, *, today: date,
    fetch: Callable[[str], bytes] = rates.fetch_url,
) -> Imported:
    """Save the rows of `directory`/*.csv, or raise EntryRefused, BuildRefused, NoRate, StoreRefused or Busy with nothing written."""
    try:
        rows = _read_files(directory, store.load_inputs(conn, today=today).accounts)
        return import_rows(conn, rows, options, today=today, fetch=fetch, guard=lambda session: None)
    except BuildRefused as refusal:
        raise _without_amounts(refusal) from refusal


def import_balances(path: Path, conn: store.Connection) -> None:
    """The bank balances side file. A broken one is reported, not fatal: the rows are already saved."""
    if not path.exists():
        print("balances: no file")
        return
    try:
        balances, balance_rates = bank_files.read_balances(path)
        skipped = store.save_balances(conn, balances, balance_rates)
    except (ValueError, StoreRefused) as refused:
        print(f"balances: REFUSED {refused}", file=sys.stderr)
        return
    if skipped:
        print(f"balances: skipped {', '.join(skipped)}", file=sys.stderr)
