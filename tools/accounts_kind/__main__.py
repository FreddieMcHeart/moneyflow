"""python -m tools.accounts_kind --db URL: the one-off move from people to debt accounts (MF-36)."""

import argparse
import os
import sys

from moneyflow.storage import store
from tools.signed_in import one_line_sign_in


def _refuse(message: str) -> None:
    print(f"accounts_kind: {message}", file=sys.stderr)
    raise SystemExit(2)


@one_line_sign_in
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.accounts_kind")
    parser.add_argument("--db", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    with store.connect(args.db) as conn:
        try:
            moved = store.move_people_to_accounts(conn)
        except store.AccountRefused as refusal:
            _refuse(str(refusal))
        except store.NotLive as refusal:
            print(f"accounts_kind: {refusal}", file=sys.stderr)
            return 1
        for step, count in moved.items():
            print(f"{step}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
