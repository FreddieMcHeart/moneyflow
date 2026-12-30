"""The `setup` and `bank-accounts` commands; the work is in services/setup.py and adapters/monobank.py.

`ask_bank` and `SLEEP` are read from this module when the command runs.
"""

import argparse
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

from moneyflow.adapters.monobank import BankError, ask_bank, read_accounts  # ask_bank: the bank of this command
from moneyflow.services import setup
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.storage import store

SLEEP = time.sleep


def add_parsers(commands, default_db: str | None) -> None:
    filling = commands.add_parser("setup", help="fill an empty database from a file")
    filling.add_argument("file", metavar="FILE")
    filling.add_argument("--db", default=default_db)
    filling.add_argument("--dry-run", action="store_true", help="print what would be written, write nothing")
    accounts = commands.add_parser("bank-accounts", help="print the accounts of a Monobank token")
    accounts.add_argument("--token-env", metavar="NAME", required=True, help="the setting that holds the token")


def _text(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise EntryRefused("the file is not UTF-8 text") from error


def run(conn: store.Connection, args: argparse.Namespace, *, today: date, now: datetime) -> int:
    """0 done, 2 a file that can't be read; a refusal is raised."""
    try:
        text = _text(args.file)
    except OSError as error:
        print(f"can't read {args.file}: {error.strerror}", file=sys.stderr)
        return 2
    wanted = setup.parse(text, today=today)
    setup.fill(conn, wanted, today=today, now=now, dry_run=args.dry_run)
    for line in setup.lines(wanted):
        print(line)
    return 0


def bank_accounts(args: argparse.Namespace) -> int:
    """0 printed, 1 the bank gave nothing, 2 a missing setting or a wrong option. Needs no database."""
    if not setup.is_setting_name(args.token_env):  # not repeated: it may be a token
        print("--token-env takes the name of a setting, for example MONOBANK_TOKEN", file=sys.stderr)
        return 2
    token = os.environ.get(args.token_env, "").strip()
    if not token:
        print(f"missing setting: {args.token_env}", file=sys.stderr)
        return 2
    try:
        accounts = read_accounts(token, sleep=SLEEP, ask=ask_bank)
    except BankError as error:
        print(error, file=sys.stderr)
        return 1
    for one in accounts:
        print(f"{one.id}  {one.type}  {one.currency}")
    return 0
