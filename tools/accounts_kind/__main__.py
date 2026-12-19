"""python -m tools.accounts_kind --db URL: the one-off move from people to debt accounts (MF-36).

Runs against the store as it is before the move, so it reads raw documents and imports nothing that needs `kind`.
"""

import argparse
import os
import sys

from bson.decimal128 import Decimal128

from moneyflow.storage import mongo, store


def _refuse(message: str) -> None:
    print(f"accounts_kind: {message}", file=sys.stderr)
    raise SystemExit(2)


def _plan(db, session) -> tuple[list[tuple[str, str]], list[dict]]:
    """(account id, kind) to set, and the debt account documents to insert; refuses before anything is written."""
    accounts = list(db.accounts.find(session=session))
    people = list(db.people.find(session=session))
    clash = sorted({p["_id"] for p in people} & {a["_id"] for a in accounts})
    if clash:
        _refuse(f"a person id is an account id: {', '.join(clash)}")
    if sum(1 for a in accounts if a.get("cash_from") is not None) > 1:
        _refuse("more than one account has cash_from")
    budget = [o["_id"] for o in db.owners.find({"budget": True}, session=session)]
    if len(budget) != 1:
        _refuse(f"expected exactly one budget owner, found {len(budget)}")
    kinds = [(a["_id"], "cash" if a.get("cash_from") is not None else "bank") for a in accounts if a.get("kind") is None]
    debts = [
        {
            "_id": p["_id"], "id": p["_id"], "name": p["display"], "currency": "UAH", "owner": budget[0], "role": "debt",
            "include": False, "cash_from": None, "fx_income_floor_step": Decimal128("1.00"), "cash_opening": None,
            "kind": "debt", "opening_balance": p["opening_balance"], "note": p.get("note"),
        }
        for p in people
    ]
    return kinds, debts


def run(conn: store.Connection) -> dict[str, int]:
    """One transaction; returns the count per step."""
    db = conn.db
    with conn.client.start_session() as session, session.start_transaction():
        kinds, debts = _plan(db, session)
        for account_id, kind in kinds:
            db.accounts.update_one({"_id": account_id}, {"$set": {"kind": kind, "opening_balance": None}}, session=session)
        if debts:
            db.accounts.insert_many(debts, session=session)
        removed = db.people.delete_many({}, session=session).deleted_count
        mongo.check_stored_inputs(conn, session)
    return {"kinds set": len(kinds), "debt accounts inserted": len(debts), "people deleted": removed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.accounts_kind")
    parser.add_argument("--db", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    with store.connect(args.db) as conn:
        for step, count in run(conn).items():
            print(f"{step}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
