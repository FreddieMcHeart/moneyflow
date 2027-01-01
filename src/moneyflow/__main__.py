"""Command line: `python -m moneyflow serve --db URL [--host H] [--port N]`, `python -m moneyflow rebuild --db URL`,
`python -m moneyflow check --db URL`, `python -m moneyflow migrate --db URL`, `python -m moneyflow mcp --db URL`,
`python -m moneyflow entries ACTION --db URL` (entries_cli.py), `python -m moneyflow bank-import --db URL --files DIR`,
`python -m moneyflow pull-list --db URL` (bank_import_cli.py), `python -m moneyflow bank-load --db URL`
(bank_load_cli.py), `python -m moneyflow to-review --db URL`,
`python -m moneyflow save-copy FILE`, `load-copy FILE` and `not-live` (copy_cli.py),
`python -m moneyflow access list|set --db URL` (access_cli.py),
`python -m moneyflow setup FILE --db URL` and `python -m moneyflow bank-accounts --token-env NAME` (setup_cli.py).

`serve` is the only way to start the app. It reads MONEYFLOW_AUTH (`local` or `iap`) and, for `iap`,
MONEYFLOW_IAP_AUDIENCE and MONEYFLOW_PEOPLE; a wrong setting is one line on stderr and exit 2.

In Cloud Run an error no command handles is one log line without its message, and exit 1."""

import argparse
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime

from pymongo.errors import OperationFailure

from moneyflow import access_cli, bank_import_cli, bank_load_cli, copy_cli, entries_cli, log, setup_cli
from moneyflow.adapters import rates
from moneyflow.api.gate import Local, gate_from_env
from moneyflow.core.access import AccessRefused, BadAddress
from moneyflow.core.model import BuildRefused
from moneyflow.services.change import Busy
from moneyflow.services.check import Difference, check
from moneyflow.services.demo import load_demo
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.services.rebuild import rebuild
from moneyflow.services.to_review import to_review
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused


_THIS_COMPUTER = ("127.0.0.1", "::1", "localhost")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="moneyflow")
    sub = parser.add_subparsers(dest="command", required=True)
    default = os.environ.get("MONEYFLOW_DATABASE_URL")
    sub.add_parser("rebuild", help="rebuild the stored ledger").add_argument("--db", default=default)
    sub.add_parser("check", help="compare the stored results with the source data").add_argument("--db", default=default)
    migrate = sub.add_parser("migrate", help="create the schema or indexes of the store")
    migrate.add_argument("--db", default=default)
    migrate.add_argument("--demo", action="store_true", help="load made-up data when the store has none")
    sub.add_parser("mcp", help="serve the read-only MCP tools over stdio").add_argument("--db", default=default)
    sub.add_parser("to-review", help="print the rows that wait for a ruling as JSON").add_argument("--db", default=default)
    serve = sub.add_parser("serve", help="serve the app")
    serve.add_argument("--db", default=default)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    entries_cli.add_parser(sub, default)
    bank_import_cli.add_parsers(sub, default)
    copy_cli.add_parsers(sub, default)
    bank_load_cli.add_parsers(sub, default)
    setup_cli.add_parsers(sub, default)
    access_cli.add_parsers(sub, default)
    return parser


def _serve(db_url: str, host: str, port: int) -> int:
    try:
        gate = gate_from_env(os.environ)
        if isinstance(gate, Local) and store.is_cloud(db_url):
            raise ValueError(store.CLOUD_REFUSED)
        if isinstance(gate, Local) and host not in _THIS_COMPUTER:
            raise ValueError("local mode works only on this computer's own address (127.0.0.1), "
                             f"not {host}. Set MONEYFLOW_AUTH=iap to serve it elsewhere")
    except ValueError as refusal:
        print(refusal, file=sys.stderr)
        return 2
    import uvicorn

    from moneyflow.api.web import create_app

    uvicorn.run(create_app(db_url, today=lambda: date.today(), gate=gate), host=host, port=port, access_log=False)
    return 0


def _mcp(db_url: str) -> int:
    if store.is_cloud(db_url):
        print(store.CLOUD_REFUSED, file=sys.stderr)
        return 2
    from moneyflow.api.mcp_server import create_server

    create_server(db_url).run(transport="stdio")
    return 0


def _to_review(conn: store.Connection) -> int:
    print(json.dumps(to_review(conn, today=date.today()), ensure_ascii=False))
    return 0


def _rebuild(conn: store.Connection) -> int:
    counts = Counter(e.status for e in rebuild(conn, today=date.today()))
    print(f"kept {counts['kept']}, unresolved {counts['unresolved']}, excluded {counts['excluded']}")
    return 0


def _migrate(url: str) -> None:
    """Rights given a moment ago take minutes to reach a new Firestore database, so that refusal is tried again."""
    for _ in range(20):
        try:
            return store.migrate(url)
        except OperationFailure as refusal:
            if "insufficient permissions" not in str(refusal):
                raise
        time.sleep(15)
    return store.migrate(url)


def _load_demo(conn: store.Connection) -> int:
    loaded = load_demo(conn, date.today())
    print("made-up data loaded" if loaded else "the store has data, no made-up data loaded")
    return 0


def _print_difference(name: str, found: Difference) -> None:
    print(f"{name}: missing {len(found.missing)}, extra {len(found.extra)}, different {len(found.changed)}")
    for i in found.missing:
        print(f"  missing {i}")
    for i in found.extra:
        print(f"  extra {i}")
    for i, fields in found.changed.items():
        print(f"  {i}: {', '.join(fields)}")


def _check(conn: store.Connection) -> int:
    differences = check(conn, today=date.today())
    for name, found in differences.items():
        _print_difference(name, found)
    return int(any(found.missing or found.extra or found.changed for found in differences.values()))


def _build(command: Callable[[store.Connection], int], url: str) -> int:
    """Run a command that builds the ledger; a refused build or change and a busy database are exit 1 with the reason."""
    try:
        with store.connect(url) as conn:
            return command(conn)
    except BuildRefused as refusal:
        reason = f"refused: {refusal.reason}, transaction {refusal.transaction_id}"
    except (Busy, EntryRefused, StoreRefused, rates.NoRate, store.NotLive, AccessRefused, BadAddress) as refusal:
        reason = str(refusal)
    print(entries_cli.one_line(reason), file=sys.stderr)
    return 1


def _store_command(args: argparse.Namespace) -> int:
    """A command that runs on an open store."""
    if args.command == "setup":
        now = datetime.now(UTC).replace(tzinfo=None)
        return _build(lambda conn: setup_cli.run(conn, args, today=date.today(), now=now), args.db)
    if args.command == "access":
        return _build(lambda conn: access_cli.run(conn, args), args.db)
    if args.command == "to-review":
        return _build(_to_review, args.db)
    if args.command == "entries":
        return _build(lambda conn: entries_cli.run(conn, args, today=date.today()), args.db)
    if args.command in ("bank-import", "pull-list"):
        return _build(lambda conn: bank_import_cli.run(conn, args, today=date.today()), args.db)
    if args.command == "bank-load":
        return _build(lambda conn: bank_load_cli.run(conn, args), args.db)
    if args.command in ("save-copy", "load-copy", "not-live"):
        return _build(lambda conn: copy_cli.run(conn, args, now=datetime.now(UTC).replace(tzinfo=None)), args.db)
    return _build(_check if args.command == "check" else _rebuild, args.db)


def _command(argv: Sequence[str] | None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "bank-accounts":
        return setup_cli.bank_accounts(args)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    try:
        return _run(args)
    except store.SignInFailed as refusal:
        print(refusal, file=sys.stderr)
        return 2


def _run(args: argparse.Namespace) -> int:
    if args.command == "serve":
        return _serve(args.db, args.host, args.port)
    if args.command == "migrate":
        _migrate(args.db)
        print("migrated")
        return _build(_load_demo, args.db) if args.demo else 0
    if args.command == "mcp":
        return _mcp(args.db)
    return _store_command(args)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return _command(argv)
    except Exception as error:
        if "K_SERVICE" not in os.environ and "CLOUD_RUN_JOB" not in os.environ:
            raise
        # a traceback would put the message, which can hold data, into the cloud's logs
        log.line("ERROR", **log.error_fields(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
