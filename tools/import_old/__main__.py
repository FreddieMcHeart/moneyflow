"""python -m tools.import_old --old-repo PATH --db URL"""

import argparse
import os
import sys
from dataclasses import replace
from pathlib import Path

from moneyflow.core.model import Account, Ruling
from moneyflow.core.names import apply_changes
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tools.import_old.read import (
    read_accounts,
    read_attribute_rulings,
    read_balances,
    read_cash,
    read_categories,
    read_category_colours,
    read_counted_on_rulings,
    read_debt_rulings,
    read_exclude_rules,
    read_exclude_rulings,
    read_fx_floor_steps,
    read_fx_rates,
    read_manual_transactions,
    read_owners,
    read_debt_accounts,
    read_raw,
    read_reclassify_rules,
    read_reimbursement_rulings,
    read_rules,
    read_split_rulings,
    read_white_card_rulings,
)


def _report_absent(label: str, rulings: tuple[Ruling, ...], known: set[str]) -> tuple[Ruling, ...]:
    kept = tuple(g for g in rulings if g.transaction_id in known)
    dropped = [g for g in rulings if g.transaction_id not in known]
    print(f"not imported: {len(dropped)} {label} for transactions outside phase 0 input")
    for g in dropped:
        print(f"  {g.transaction_id}")
    return kept


def _refuse_absent(label: str, rulings: tuple[Ruling, ...], known: set[str]) -> None:
    absent = [g.transaction_id for g in rulings if g.transaction_id not in known]
    if absent:
        raise ValueError(f"{label} entries for {len(absent)} transactions not in the raw files: {', '.join(absent)}")


def _debt_accounts(
    incoming: tuple[Account, ...], stored: tuple[Account, ...], imported: tuple[Account, ...]
) -> tuple[Account, ...]:
    """Fork 2 A: debt accounts to hand the store. A stored one goes back as it is, so it is never updated or deleted;
    an entry whose id is a stored or imported account of another kind is refused (exit 2)."""
    stored_by_id = {a.id: a for a in stored}
    taken = {a.id for a in imported} | {a.id for a in stored if a.kind != "debt"}
    out = {a.id: a for a in stored if a.kind == "debt"}
    for a in incoming:
        if a.id in taken:
            print(f"debt_people {a.id}: the id is an account of another kind", file=sys.stderr)
            raise SystemExit(2)
        if a.id not in stored_by_id:
            out[a.id] = a
        elif (stored_by_id[a.id].name, stored_by_id[a.id].opening_balance) != (a.name, a.opening_balance):
            print(f"debt_people {a.id}: differs from the stored debt account, not applied")
    return tuple(out.values())


def _import_balances(path: Path, conn: store.Connection) -> None:
    """The bank balances side file. A broken one is reported, not fatal: a non-zero exit would stop the rebuild."""
    if not path.exists():
        print("balances: no file")
        return
    try:
        balances, rates = read_balances(path)
    except ValueError as refused:
        print(f"balances: REFUSED {refused}")
        return
    try:
        skipped = store.save_balances(conn, balances, rates)
    except StoreRefused as refused:
        print(f"balances: REFUSED {refused}")
        return
    if skipped:
        print(f"balances: skipped {', '.join(skipped)}")


def run(old_repo: Path, conn: store.Connection) -> dict[str, int]:
    """Import the old repo into the database.

    A10's old regex read the description only; the new `description_contains` rule reads description and
    comment. 0 live rows differ and no new match key was added (see `read_exclude_rules`).
    """
    if store.files_moved_at(conn) is not None:
        # the files lost: an import now would put back what was edited in the app
        print("the files were moved to the store: they are not imported any more", file=sys.stderr)
        raise SystemExit(2)
    pending = store.imported_override_count(conn)
    if pending:
        print(f"imported overrides still in the store: run tools.adopt_overrides first ({pending})", file=sys.stderr)
        raise SystemExit(2)
    data = Path(old_repo) / "data"
    source = Path(old_repo) / "scripts" / "python" / "finance"
    cash_account, cash_from, cash_opening = read_cash(source / "cash.py")
    read = read_accounts(data / "accounts.yaml")
    if cash_account not in {a.id for a in read}:
        raise ValueError(f"cash account {cash_account!r} is not among the imported accounts")
    steps = read_fx_floor_steps(source / "fx.py", read)
    accounts = tuple(
        replace(a, fx_income_floor_step=steps[a.id], **({"cash_from": cash_from, "cash_opening": cash_opening, "kind": "cash"} if a.id == cash_account else {}))
        for a in read
    )
    manual = data / "manual.yaml"
    owners = read_owners(data / "accounts.yaml")
    budget_owner = next(o.id for o in owners if o.budget)
    stored = store.stored_accounts(conn)
    imported_ids = {a.id for a in accounts}
    for a in stored:
        if a.kind in ("debt", "investment") and a.id in imported_ids:
            print(f"accounts.yaml {a.id}: the id is a stored {a.kind} account", file=sys.stderr)
            raise SystemExit(2)
    debts = _debt_accounts(read_debt_accounts(manual, budget_owner), stored, accounts)
    manual_transactions, manual_rulings = read_manual_transactions(manual, accounts)
    transactions = read_raw(data / "monobank_import", accounts) + manual_transactions
    known = {t.id for t in transactions}
    groups = (
        ("exclude rulings", read_exclude_rulings(manual, source / "exclusions.py")),
        ("white_card rulings", read_white_card_rulings(manual)),
        ("split rulings", read_split_rulings(manual)),
        ("reimbursement rulings", read_reimbursement_rulings(manual)),
        ("debt rulings", read_debt_rulings(manual)),
        ("manual rulings", manual_rulings),
    )
    rulings: tuple[Ruling, ...] = ()
    for label, group in groups:
        rulings += _report_absent(label, group, known)
    attribution = read_attribute_rulings(manual)
    _refuse_absent("attribution", attribution, known)
    counted_on = read_counted_on_rulings(manual)
    _refuse_absent("counted_on", counted_on, known)
    rulings += attribution + counted_on
    stale = store.stale_transaction_ids(conn, known)
    print(f"not in source: {len(stale)} stored transactions")
    for tid in stale:
        print(f"  {tid}")
    exclude_rules = read_exclude_rules(source / "exclusions.py")
    reclassify_rules = read_reclassify_rules(source)
    translated = apply_changes(
        store.load_name_changes(conn),
        categories=frozenset(read_categories(data / "categories.yaml")),
        category_colours=read_category_colours(data / "categories.yaml"),
        rules=tuple(read_rules(data / "rules.yaml") + exclude_rules + reclassify_rules),
        rulings=tuple(rulings),
        plan_lines=None,
    )
    counts = store.replace_imported(
        conn,
        owners=owners,
        accounts=accounts + debts,
        transactions=transactions,
        rules=translated.rules,
        rulings=translated.rulings,
        categories=sorted(translated.categories),
        category_colours=translated.category_colours,
        fx_rates=read_fx_rates(data / "history" / "usd_rate.csv"),
        plan_lines=None,
    )
    for table, c in counts.items():
        print(f"{table}: {c.inserted} inserted, {c.updated} updated, {c.deleted} deleted, {c.unchanged} unchanged")
    print(f"name changes applied: {len(translated.applied)}")
    for change, n in translated.applied:
        name = change.category + (f" / {change.subcategory}" if change.subcategory else "")
        target = (change.new_subcategory if change.subcategory else change.new_category) or "removed"
        print(f"name change {change.seq}: {name} -> {target} ({n})")
    print(f"imported exclude rules: {len(exclude_rules)}")
    print(f"imported reclassify rules: {len(reclassify_rules)}")
    for kind, group in groups[1:]:
        print(f"imported {kind}: {sum(1 for g in group if g.transaction_id in known)}")
    print(f"imported attribute rulings: {len(attribution)}")
    print(f"imported counted_on rulings: {len(counted_on)}")
    _import_balances(data / "balances.json", conn)
    print("plan_lines: kept (the plan lives in the app)")
    return counts


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.import_old")
    parser.add_argument("--old-repo", required=True, type=Path)
    parser.add_argument("--db", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    with store.connect(args.db) as conn:
        run(args.old_repo, conn)


if __name__ == "__main__":
    main()
