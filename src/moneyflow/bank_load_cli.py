"""The `bank-load` command: its options, its settings and its exit codes; the work is in services/bank_load.py.

`ask_bank` and `CLOCK` are read from this module when the command runs.
"""

import argparse
import os
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime

from moneyflow import log
from moneyflow.adapters import rates
from moneyflow.adapters.monobank import ask_bank  # the bank of this command
from moneyflow.bank_import_cli import by_id, white_cards
from moneyflow.core.bank_plan import balances, from_bank
from moneyflow.core.model import Account
from moneyflow.services.bank_import import Options
from moneyflow.services.bank_load import Clock, LoadFailed, LoadGoing, LoadLost, Wanted, load, missing
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.storage import store

CLOCK = Clock(now=lambda: datetime.now(UTC), sleep=time.sleep)


def add_parsers(commands, default_db: str | None) -> None:
    load = commands.add_parser("bank-load", help="ask the bank, save the rows and the balances")
    load.add_argument("--db", default=default_db)
    load.add_argument("--held-only", action="store_true", help="ask the bank nothing, only the rows held aside")
    load.add_argument("--answer-within", metavar="SECONDS", type=float, default=30,
                      help="how long one answer of the bank may take")
    for option, value, help in (
        ("--from", "YYYY-MM-DD", "ask an account from this day"),
        ("--exclude", "REASON", "leave a row out"),
        ("--white-card", "CATEGORY[/SUBCATEGORY]", "a transfer to the other owner's card that is spending"),
        ("--counted-on", "YYYY-MM-DD", "the day a row counts from"),
    ):
        load.add_argument(option, metavar=f"ID={value}", action="append", default=[], help=help,
                          dest="since" if option == "--from" else option[2:].replace("-", "_"))


def _days(values: list[str]) -> dict[str, date]:
    """The --from options, by account id."""
    found = by_id("--from", values)
    try:
        return {key: date.fromisoformat(value) for key, value in found.items()}
    except ValueError as error:
        raise EntryRefused("bad option --from, write it as --from=ID=YYYY-MM-DD") from error


def _wanted(args: argparse.Namespace) -> Wanted:
    options = Options(
        counted_on=by_id("--counted-on", args.counted_on), exclude=by_id("--exclude", args.exclude),
        white_cards=white_cards(args.white_card), replace=args.held_only,
    )
    return Wanted(_days(args.since), args.held_only, options, args.answer_within)


def _refuse_unknown(asked: Mapping[str, date], accounts: Sequence[Account]) -> None:
    unknown = sorted(set(asked) - {a.id for a in accounts if from_bank(a)})
    if unknown:
        raise EntryRefused(f"--from: the bank has no account {unknown[0]}")


def _tokens(accounts: Sequence[Account]) -> dict[str, str]:
    """The settings the accounts name, without spaces and line ends; EntryRefused when one is empty."""
    found = {one.token_env: os.environ.get(one.token_env, "").strip() for one in balances(accounts)}
    absent = missing(accounts, found)
    if absent:
        raise EntryRefused(f"missing setting: {', '.join(absent)}")
    return found


def _say(**fields: object) -> None:
    log.line(fields.pop("severity", "INFO"), **fields)


def _load(conn: store.Connection, tokens: Mapping[str, str], wanted: Wanted) -> int:
    try:
        load(conn, tokens, wanted, clock=CLOCK, fetch=rates.fetch_url, ask=ask_bank, say=_say)
    except LoadGoing:
        _say(severity="WARNING", code="load_going")
        return 3
    except LoadFailed:  # the run has logged it
        return 1
    except LoadLost:
        _say(severity="ERROR", code="load_lost")
        return 1
    return 0


def run(conn: store.Connection, args: argparse.Namespace) -> int:
    """0 saved, 1 the load failed, 2 wrong options or a missing setting, 3 another load is going."""
    try:
        wanted = _wanted(args)
        accounts = store.load_inputs(conn, today=CLOCK.now().date()).accounts
        _refuse_unknown(wanted.asked, accounts)
        tokens = {} if wanted.held_only else _tokens(accounts)
    except EntryRefused as refusal:
        print(refusal, file=sys.stderr)
        return 2
    return _load(conn, tokens, wanted)
