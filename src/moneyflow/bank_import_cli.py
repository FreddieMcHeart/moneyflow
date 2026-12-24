"""The `bank-import` and `pull-list` commands: their arguments and what they print; the work is in services/.

A refusal is raised, never printed here: __main__ turns it into one line on stderr and exit 1.
"""

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from moneyflow.adapters import rates
from moneyflow.core.model import BuildRefused
from moneyflow.services import bank_import as service
from moneyflow.services.entries import EXCLUDE_REASONS
from moneyflow.services.entry_checks import EntryRefused, refuse_unmoved
from moneyflow.services.pull_list import pull_list
from moneyflow.storage import store

_REASONS = ", ".join(EXCLUDE_REASONS)
_WAYS_OUT = f"--exclude=ID=REASON leaves a row out ({_REASONS}), python -m moneyflow entries changes an entry"


def add_parsers(commands, default_db: str | None) -> None:
    load = commands.add_parser("bank-import", help="load the files of a bank pull and rebuild")
    load.add_argument("--db", default=default_db)
    load.add_argument("--files", metavar="DIR", type=Path, required=True, help="the directory with the CSVs and balances.json")
    for option, value, help in (
        ("--month", "YYYY-MM", "the budget month of a salary"),
        ("--counted-on", "YYYY-MM-DD", "the day a row counts from"),
        ("--exclude", "REASON", f"leave a row out; the reason is one of: {_REASONS}"),
        ("--white-card", "CATEGORY[/SUBCATEGORY]", "a transfer to the other owner's card that is spending"),
    ):
        load.add_argument(option, metavar=f"ID={value}", action="append", default=[],
                          help=f"{help}; write it as {option}=ID={value}, an id can start with -")
    commands.add_parser("pull-list", help="print the accounts for the download scripts as JSON").add_argument(
        "--db", default=default_db)


def _by_id(option: str, values: list[str]) -> dict[str, str]:
    """The ID=VALUE pairs of one option; split at the last "=", an id can hold one."""
    found: dict[str, str] = {}
    for text in values:
        key, _, value = text.rpartition("=")
        if not key or not value:
            raise EntryRefused(f"bad option {option}, write it as {option}=ID=VALUE")
        if key in found:
            raise EntryRefused(f"{option} is given twice for {key}")
        found[key] = value
    return found


def _white_cards(values: list[str]) -> dict[str, tuple[str, str | None]]:
    cards = {}
    for key, value in _by_id("--white-card", values).items():
        category, separator, subcategory = value.partition("/")
        cards[key] = (category, subcategory if separator else None)
    return cards


def _options(args: argparse.Namespace) -> service.Options:
    return service.Options(
        months=_by_id("--month", args.month), counted_on=_by_id("--counted-on", args.counted_on),
        exclude=_by_id("--exclude", args.exclude), white_cards=_white_cards(args.white_card),
    )


def _report(conn: store.Connection, done: service.Imported) -> None:
    """Counts, ids and dates: never an amount or a description."""
    changed = f": {', '.join(done.changed)}" if done.changed else ""
    print(f"rows: added {len(done.added)}, changed {len(done.changed)}{changed}")
    print(f"rates: {', '.join(f'{r.kind} {r.date}' for r in done.rates) or 'none'}")
    print(f"entries: {', '.join(map(str, done.entries)) or 'none'}")
    ledger = store.load_ledger(conn)
    counts = Counter(e.status for e in ledger)
    print(f"kept {counts['kept']}, unresolved {counts['unresolved']}, excluded {counts['excluded']}")
    waiting = sorted({e.transaction_id for e in ledger if e.status == "waiting"})
    print(f"salaries waiting for a month: {', '.join(waiting) or 'none'}")
    if done.no_sell_rate:
        print("warning: no Monobank sell rate for today", file=sys.stderr)


def _load(conn: store.Connection, args: argparse.Namespace, today: date) -> None:
    try:
        done = service.bank_import(conn, args.files, _options(args), today=today, fetch=rates.fetch_url)
    except BuildRefused as refusal:
        raise BuildRefused(f"{refusal.reason}; {_WAYS_OUT}", refusal.transaction_id) from refusal
    _report(conn, done)
    service.import_balances(args.files / "balances.json", conn)


def run(conn: store.Connection, args: argparse.Namespace, *, today: date) -> int:
    if args.command == "pull-list":
        refuse_unmoved(conn)  # no account has its token name before
        print(json.dumps(pull_list(conn), ensure_ascii=False))
    else:
        _load(conn, args, today)
    return 0
