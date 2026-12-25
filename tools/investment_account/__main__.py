"""python -m tools.investment_account --db URL --id ID --name NAME --opening AMOUNT [--note TEXT]"""

import argparse
import sys
from decimal import Decimal, InvalidOperation

from moneyflow.core.model import Account
from moneyflow.core.names import BadName, clean_name
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tools.rebuild_after import rebuild_or_exit
from tools.signed_in import one_line_sign_in


def _refuse(message: object) -> None:
    print(f"investment_account: {message}", file=sys.stderr)
    raise SystemExit(2)


def _amount(raw: str) -> Decimal:
    try:
        value = Decimal(raw)
        if value.is_finite() and value >= 0 and value.as_tuple().exponent >= -2:
            return value.quantize(Decimal("0.01"))
    except InvalidOperation:
        pass
    _refuse(f"the opening balance must be a number, not negative, with at most 2 decimals: {raw}")


def _report(name: str, before: Account | None, after: Account) -> None:
    if before is None:
        print(f"added {name}: opening balance {after.opening_balance:.2f}")
    else:
        note = "note kept" if after.note == before.note else "note changed"
        print(f"{name}: opening balance {before.opening_balance:.2f} -> {after.opening_balance:.2f}, {note}")


@one_line_sign_in
def main(argv: list[str] | None = None) -> int | None:
    parser = argparse.ArgumentParser(prog="python -m tools.investment_account")
    for flag in ("--db", "--id", "--name", "--opening"):
        parser.add_argument(flag, required=True)
    parser.add_argument("--note")
    args = parser.parse_args(argv)
    opening = _amount(args.opening)
    try:
        name = clean_name(args.name)
        with store.connect(args.db) as conn:
            before, after = store.set_investment_account(conn, id=args.id, name=name, opening=opening, note=args.note)
            _report(name, before, after)
            rebuild_or_exit(conn, "investment_account")
    except (BadName, store.AccountRefused, StoreRefused) as refusal:
        _refuse(refusal)
    except store.NotLive as refusal:
        print(f"investment_account: {refusal}", file=sys.stderr)
        return 1
    return None


if __name__ == "__main__":
    sys.exit(main())
