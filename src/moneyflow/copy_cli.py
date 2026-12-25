"""The `save-copy`, `load-copy` and `not-live` commands: their arguments and what they print."""

import argparse
from datetime import datetime
from pathlib import Path

from moneyflow.storage import store


def add_parsers(commands, default_db: str | None) -> None:
    save = commands.add_parser("save-copy", help="save an encrypted copy of the store")
    load = commands.add_parser("load-copy", help="load an encrypted copy into an empty store")
    mark = commands.add_parser("not-live", help="close the store to changes")
    for parser in (save, load):
        parser.add_argument("file", metavar="FILE", type=Path)
    for parser in (save, load, mark):
        parser.add_argument("--db", default=default_db)
    how = load.add_mutually_exclusive_group()
    how.add_argument("--live", action="store_true", help="don't mark the loaded store as a copy")
    how.add_argument("--check", action="store_true", help="write nothing, compare the store with the file")
    what = mark.add_mutually_exclusive_group()
    what.add_argument("--address", metavar="URL", help="the https address of the live app")
    what.add_argument("--undo", action="store_true", help="open the store to changes")


def run(conn: store.Connection, args: argparse.Namespace, *, now: datetime) -> int:
    return 0
