"""python -m tools.move_files --db URL --old-repo PATH"""

import argparse
import os
import sys
from pathlib import Path
from typing import NoReturn

import yaml

from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tools.import_old.__main__ import run
from tools.rebuild_after import rebuild_or_exit

_PREFIX = "move_files"
_PULL = {"True": "always", "False": "never", "on-demand": "on-demand"}


def _refuse(reason: object) -> NoReturn:
    print(f"{_PREFIX}: {reason}", file=sys.stderr)
    raise SystemExit(2)


def _fields(account: dict) -> tuple[str, str | None]:
    """`type` is not kept: a null token says that an account is not at the bank."""
    if account.get("type") == "manual":
        return "never", None
    pull = _PULL.get(str(account.get("pull", True)))
    if pull is None:
        _refuse(f"account {account['id']}: unknown pull value")
    return pull, account.get("token_env", "MONOBANK_TOKEN")


def read_pull_fields(path: Path) -> dict[str, tuple[str, str | None]]:
    """(pull, token_env) by account id from the old accounts.yaml."""
    accounts = yaml.safe_load(path.read_text(encoding="utf-8"))["accounts"]
    return {str(a["id"]): _fields(a) for a in accounts}


def _move(old_repo: Path, conn: store.Connection) -> int:
    # before any file is read: after the move the files may be gone or stale
    if store.files_moved_at(conn) is not None:
        _refuse("the files were moved already")
    fields = read_pull_fields(old_repo / "data" / "accounts.yaml")
    run(old_repo, conn)
    rebuild_or_exit(conn, _PREFIX)
    try:
        return store.move_files(conn, fields)
    except (store.FilesMoved, store.AccountRefused, StoreRefused) as refusal:
        _refuse(f"imported and rebuilt, but not moved: {refusal}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.move_files")
    parser.add_argument("--old-repo", required=True, type=Path)
    parser.add_argument("--db", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    with store.connect(args.db) as conn:
        moved = _move(args.old_repo, conn)
    print(f"{_PREFIX}: files moved, {moved} accounts")


if __name__ == "__main__":
    main()
