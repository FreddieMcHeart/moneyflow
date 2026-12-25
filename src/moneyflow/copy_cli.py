"""The `save-copy`, `load-copy` and `not-live` commands: their arguments and what they print."""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from pymongo.errors import PyMongoError

from moneyflow.entries_cli import one_line
from moneyflow.services import store_copy
from moneyflow.storage import marks, store, whole

_PASSPHRASE = "MONEYFLOW_COPY_PASSPHRASE"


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


def _refused(reason: object) -> int:
    print(one_line(str(reason)), file=sys.stderr)
    return 1


def _is_https(address: str) -> bool:
    try:
        parts = urlsplit(address)
    except ValueError:
        return False
    return parts.scheme == "https" and bool(parts.netloc)


def _undo(conn: store.Connection) -> int:
    marks.clear_not_live(conn)
    if marks.is_loading(conn):
        return _refused("the store stays closed to changes: a load didn't finish, run load-copy again")
    print("the store is open to changes")
    return 0


def _not_live(conn: store.Connection, args: argparse.Namespace) -> int:
    if args.undo:
        return _undo(conn)
    if args.address is not None and not _is_https(args.address):
        return _refused("the address has to start with https://")
    marks.mark_not_live(conn, args.address)
    print("the store is closed to changes")
    return 0


def _check(conn: store.Connection, path: Path, passphrase: str) -> int:
    found = store_copy.check_copy(conn, path, passphrase)
    different = {name: n for name, n in found.items() if any(n)}
    for name, (missing, extra, changed) in different.items():
        print(f"{name}: missing {missing}, extra {extra}, different {changed}")
    if not different:
        print("no differences")
    return int(bool(different))


def _copy(conn: store.Connection, args: argparse.Namespace, passphrase: str, now: datetime) -> int:
    if args.command == "save-copy":
        counts = store_copy.save_copy(conn, args.file, passphrase, now=now)
        print(f"saved {sum(counts.values())} documents")
    elif args.check:
        return _check(conn, args.file, passphrase)
    else:
        counts = store_copy.load_copy(conn, args.file, passphrase, live=args.live, now=now)
        print(f"loaded {sum(counts.values())} documents")
    return 0


def run(conn: store.Connection, args: argparse.Namespace, *, now: datetime) -> int:
    if args.command == "not-live":
        return _not_live(conn, args)
    passphrase = os.environ.get(_PASSPHRASE)
    if not passphrase:
        print(f"set {_PASSPHRASE} to the passphrase of the copy", file=sys.stderr)
        return 2
    try:
        return _copy(conn, args, passphrase, now)
    except (store_copy.CopyRefused, whole.UnknownCollection, OSError) as refusal:
        return _refused(refusal)
    except PyMongoError as error:  # its text can hold a whole document
        return _refused(f"the database failed: {type(error).__name__}, code {getattr(error, 'code', None)}")
