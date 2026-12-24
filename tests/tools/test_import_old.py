"""Synthetic old-repo trees built in tmp_path; no real data."""

import json
import re
import textwrap
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from moneyflow.services import not_counted, queries
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import TODAY
from tests.services.not_counted_seed import documents, entry_of, marks
from tests.store_rows import insert_row, read_rows
from tools.adopt_overrides.__main__ import run as adopt
from tools.import_old import __main__ as import_main
from tools.import_old.__main__ import main, run
from tools.import_old.read import (
    read_accounts,
    read_balances,
    read_categories,
    read_owners,
    read_raw,
    read_rules,
)

_HEADER = "date,time,amount,currency,direction,mcc,description,comment,category,id"
_HEADER_UAH = "date,time,amount_uah,direction,mcc,description,comment,category,id"


_OWNERS = {"o": {"display": "Owner O", "counterparty_strings": ["o-card", "o-name"]}}

_CASH_SOURCE = """from datetime import date
from decimal import Decimal

CASH_CUTOVER = date(2026, 11, 1)
CASH_OPENING = Decimal("250.50")
CASH_ACCOUNT = "cash-test"
"""

_FX_SOURCE = """FOP_USD_ACCOUNT = "fop-test"
"""

_FX_HEADER = "row_id,supersedes,date,rate,kind,method,source_ids,observed_at,note"

_REFUNDS_SOURCE = """REFUND_PREFIX = "Скасування."
"""

_INVESTMENT_SOURCE = """import re

INVESTMENT_WITHDRAWAL = re.compile(r"інжур", re.IGNORECASE)
"""

_PERSON_RETURNS_SOURCE = """PERSON_RETURNS: dict[str, tuple[str, str]] = {
    "From: alice": ("food", "alice-return"),
    "From: bob": ("misc", "bob-return"),
}
"""

_EXCLUSIONS_SOURCE = """import re

_REPAYMENT_PREFIX = "Погашення "

_CASHBACK = re.compile(r"(кешбек|кешбэк|округленн?я\\s+балансу)", re.IGNORECASE)
_CREDIT_DRAWDOWN = re.compile(
    r"розстрочка\\s+на\\s+картку|кредит\\s+до\\s+завтра|кредит\\s+готівкою", re.IGNORECASE)
_EXCEPTED_INSTALMENT_IDS = frozenset({"inst-1"})
_INSTALMENT_DRAWDOWN = re.compile(r"розстрочка\\s+на\\s+картку", re.IGNORECASE)
_MILES = re.compile(r"виведення\\s+миль", re.IGNORECASE)
"""


def _accounts_yaml(*accounts: tuple[str, str, bool], owners: dict | None = None, budget_owner: str = "o") -> str:
    return yaml.safe_dump(
        {
            "budget_owner": budget_owner,
            "owners": owners or _OWNERS,
            "accounts": [
                {"id": i, "name": f"name-{i}", "currency": c, "owner": "o", "role": "spending", "include": inc}
                for i, c, inc in accounts
            ]
        }
    )


def _row(tid: str, amount: str = "10.50", direction: str = "expense", day: int = 5, currency: str = "UAH") -> str:
    return f"2026-01-{day:02d},2026-01-{day:02d}T12:00:00+02:00,{amount},{currency},{direction},5411,shop,note,,{tid}"


def _old_repo(
    tmp_path: Path,
    *,
    accounts=(("acc1", "UAH", True),),
    rules: list | None = None,
    overrides: dict | None = None,
    files: dict[str, str] | None = None,
    owners: dict | None = None,
    budget_owner: str = "o",
    manual: dict | None = None,
    exclusions_source: str = _EXCLUSIONS_SOURCE,
    with_cash_account: bool = True,
    fx_rows: tuple[str, ...] = (),
) -> Path:
    if with_cash_account and "cash-test" not in {a[0] for a in accounts}:
        accounts = (*accounts, ("cash-test", "UAH", True))
    data = tmp_path / "old" / "data"
    (data / "monobank_import" / "categorized").mkdir(parents=True)
    finance = tmp_path / "old" / "scripts" / "python" / "finance"
    finance.mkdir(parents=True)
    (finance / "cash.py").write_text(_CASH_SOURCE)
    (finance / "fx.py").write_text(_FX_SOURCE)
    (data / "history").mkdir()
    (data / "history" / "usd_rate.csv").write_text("\n".join([_FX_HEADER, *fx_rows]) + "\n")
    (finance / "exclusions.py").write_text(exclusions_source)
    (finance / "refunds.py").write_text(_REFUNDS_SOURCE)
    (finance / "investment_withdrawals.py").write_text(_INVESTMENT_SOURCE)
    (finance / "person_returns.py").write_text(_PERSON_RETURNS_SOURCE)
    (data / "accounts.yaml").write_text(_accounts_yaml(*accounts, owners=owners, budget_owner=budget_owner))
    (data / "categories.yaml").write_text(
        yaml.safe_dump({"categories": [{"name": "food"}, {"name": "misc"}]})
    )
    (data / "rules.yaml").write_text(yaml.safe_dump({"rules": rules or []}))
    (data / "manual.yaml").write_text(yaml.safe_dump({"overrides": overrides or {}, **(manual or {})}))
    for name, body in (files or {}).items():
        (data / "monobank_import" / name).write_text(body)
    return tmp_path / "old"


def _csv(*rows: str, header: str = _HEADER) -> str:
    return "\n".join([header, *rows]) + "\n"


def test_rules_keep_file_order_as_ordinal(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        textwrap.dedent(
            """
            rules:
              - {name: second, priority: 10, match: {description_contains: a}, category: food}
              - {name: first, priority: 10, match: {mcc: 5411, amount_lt: 500}, category: misc, subcategory: x}
            """
        )
    )
    rules = read_rules(path)
    assert [(r.id, r.ordinal, r.priority, r.kind, r.active) for r in rules] == [
        ("second", 0, 10, "categorize", True),
        ("first", 1, 10, "categorize", True),
    ]
    assert rules[0].result == {"category": "food", "subcategory": None}
    assert rules[1].result == {"category": "misc", "subcategory": "x"}
    assert rules[1].match == {"mcc": 5411, "amount_lt": "500"}


def test_account_from_filename_and_currency_from_registry(tmp_path):
    repo = _old_repo(
        tmp_path,
        accounts=(("my_acc", "USD", True),),
        files={"my_acc_2026-01-01_2026-01-31.csv": _csv(_row("t1", currency="USD"))},
    )
    accounts = read_accounts(repo / "data" / "accounts.yaml")
    (t,) = read_raw(repo / "data" / "monobank_import", accounts)
    assert (t.account_id, t.currency) == ("my_acc", "USD")
    assert (t.amount, t.direction, t.mcc) == (Decimal("10.50"), "expense", 5411)
    assert t.date.isoformat() == "2026-01-05"
    assert t.time.isoformat() == "2026-01-05T10:00:00"  # naive UTC


def test_dedupe_last_file_wins_and_differing_copies_reported(tmp_path, capsys):
    repo = _old_repo(
        tmp_path,
        files={
            "acc1_2026-01-01_2026-01-10.csv": _csv(_row("t1", "1.00"), _row("t2", "2.00")),
            "acc1_2026-01-05_2026-01-31.csv": _csv(_row("t1", "9.00"), _row("t2", "2.00")),
        },
    )
    accounts = read_accounts(repo / "data" / "accounts.yaml")
    txs = read_raw(repo / "data" / "monobank_import", accounts)
    assert {t.id: t.amount for t in txs} == {"t1": Decimal("9.00"), "t2": Decimal("2.00")}
    out = capsys.readouterr().out
    assert "differing duplicates: 1" in out
    assert "t1" in out


def test_subdirectory_csvs_ignored(tmp_path):
    repo = _old_repo(tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))})
    raw = repo / "data" / "monobank_import"
    (raw / "categorized" / "ghost_2026-01-01_2026-01-31.csv").write_text(_csv(_row("t9")))
    (raw / "README.md").write_text("notes")
    txs = read_raw(raw, read_accounts(repo / "data" / "accounts.yaml"))
    assert [t.id for t in txs] == ["t1"]


def test_unknown_account_file_raises(tmp_path):
    repo = _old_repo(tmp_path, files={"nobody_2026-01-01_2026-01-31.csv": _csv(_row("t1"))})
    with pytest.raises(ValueError, match="nobody"):
        read_raw(repo / "data" / "monobank_import", read_accounts(repo / "data" / "accounts.yaml"))


def test_amount_uah_header_is_read(tmp_path):
    plain = _csv(_row("t1", "123.40"))
    uah = _csv("2026-01-05,2026-01-05T12:00:00+02:00,123.40,expense,5411,shop,note,,t1", header=_HEADER_UAH)
    repo = _old_repo(tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": plain})
    other = _old_repo(tmp_path / "x", files={"acc1_2026-01-01_2026-01-31.csv": uah})
    got = read_raw(repo / "data" / "monobank_import", read_accounts(repo / "data" / "accounts.yaml"))
    got_uah = read_raw(other / "data" / "monobank_import", read_accounts(other / "data" / "accounts.yaml"))
    assert got_uah == got
    assert got_uah[0].amount == Decimal("123.40")


def test_unknown_direction_raises_with_id(tmp_path):
    repo = _old_repo(
        tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("bad-id-7", direction="reimbursement"))}
    )
    with pytest.raises(ValueError, match="bad-id-7"):
        read_raw(repo / "data" / "monobank_import", read_accounts(repo / "data" / "accounts.yaml"))


def test_negative_amount_raises_with_id(tmp_path):
    repo = _old_repo(tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("neg-1", amount="-5.00"))})
    with pytest.raises(ValueError, match="neg-1"):
        read_raw(repo / "data" / "monobank_import", read_accounts(repo / "data" / "accounts.yaml"))


def test_row_currency_differing_from_account_raises_with_id(tmp_path):
    """The old loader refuses this too: a USD row in a UAH account must never be summed as UAH."""
    repo = _old_repo(tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("usd-1", currency="USD"))})
    with pytest.raises(ValueError, match="usd-1"):
        read_raw(repo / "data" / "monobank_import", read_accounts(repo / "data" / "accounts.yaml"))


def test_categories_and_accounts_read(tmp_path):
    repo = _old_repo(tmp_path, accounts=(("a", "UAH", True), ("b", "USD", False)), with_cash_account=False)
    assert read_categories(repo / "data" / "categories.yaml") == frozenset({"food", "misc"})
    accounts = read_accounts(repo / "data" / "accounts.yaml")
    assert [(a.id, a.currency, a.include) for a in accounts] == [("a", "UAH", True), ("b", "USD", False)]


_DB_SPLIT = {"t1": {"note": "n", "parts": [
    {"amount": "2.00", "category": "food"},
    {"amount": "3.00", "category": "misc", "subcategory": "s"},
]}}


def _db_repo(tmp_path):
    return _old_repo(
        tmp_path,
        manual={"splits": _DB_SPLIT},
        rules=[{"name": "r1", "priority": 1, "match": {"description_contains": "shop"}, "category": "food"}],
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"), _row("t2", "3.00", "income"))},
    )


def test_reimport_is_idempotent_and_keeps_non_import_rows(store_conn, tmp_path):
    repo = _db_repo(tmp_path)
    first = run(repo, store_conn)
    insert_row(store_conn, "rulings", {
        "id": "op1", "transaction_id": "t1", "kind": "category",
        "payload": {"category": "misc", "subcategory": None}, "created_by": "operator", "created_at": datetime(2026, 1, 1)})
    second = run(repo, store_conn)
    assert {t: c.inserted for t, c in first.items()} == {
        "owners": 1, "accounts": 2, "transactions": 2, "rules": 13, "rulings": 2, "categories": 2,
        "fx_rates": 0}
    assert second == {t: (0, 0, 0, c.inserted) for t, c in first.items()}  # the operator ruling is not counted
    assert {r.id for r in store.load_inputs(store_conn, today=TODAY).rulings} == {"op1", "split:t1:1", "split:t1:2"}


def test_stored_transaction_gone_from_source_is_reported_not_deleted(store_conn, tmp_path, capsys):
    repo = _db_repo(tmp_path)
    run(repo, store_conn)
    (repo / "data" / "monobank_import" / "acc1_2026-01-01_2026-01-31.csv").write_text(_csv(_row("t1")))
    capsys.readouterr()
    counts = run(repo, store_conn)
    out = capsys.readouterr().out
    assert "not in source: 1 stored transactions\n  t2\n" in out
    assert counts["transactions"] == (0, 0, 0, 1)  # t1 only; t2 is stale, untouched
    assert [t.id for t in store.load_inputs(store_conn, today=TODAY).transactions] == ["t1", "t2"]


def test_stale_transaction_ruling_survives_import_cli(store_conn, tmp_path):
    repo = _old_repo(
        tmp_path, manual={"white_card_spending": {"t1": "wc"}},
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"), _row("t2", "3.00", "income"))},
    )
    run(repo, store_conn)
    (repo / "data" / "monobank_import" / "acc1_2026-01-01_2026-01-31.csv").write_text(_csv(_row("t2", "3.00", "income")))
    run(repo, store_conn)
    assert {r.id for r in store.load_inputs(store_conn, today=TODAY).rulings} == {"white_card:t1"}


def test_a_not_counted_mark_and_the_months_numbers_survive_another_import(store_conn, tmp_path):
    repo = _old_repo(
        tmp_path, accounts=(("acc1", "UAH", True), ("inc", "UAH", True)), manual={"attribution": {"salary": "2026-01"}},
        files={
            "acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1", day=10), _row("t2", "3.00", day=11)),
            "inc_2026-01-01_2026-01-31.csv": _csv(_row("salary", "500.00", "income")),
        })
    accounts = yaml.safe_load((repo / "data" / "accounts.yaml").read_text())
    next(a for a in accounts["accounts"] if a["id"] == "inc")["role"] = "income"
    (repo / "data" / "accounts.yaml").write_text(yaml.safe_dump(accounts))
    run(repo, store_conn)
    rebuild(store_conn, today=TODAY)
    before = queries.month_summary(store_conn, "2026-01", today=TODAY).total_actual["UAH"]

    not_counted.leave_out(store_conn, "t1", "mine", today=TODAY)
    mark, results = marks(store_conn), documents(store_conn, *store.RESULTS)
    assert len(mark) == 1
    assert queries.month_summary(store_conn, "2026-01", today=TODAY).total_actual["UAH"] == before + Decimal("10.50")

    run(repo, store_conn)
    rebuild(store_conn, today=TODAY)
    assert marks(store_conn) == mark
    assert entry_of(store_conn, "t1").status == "excluded"
    assert documents(store_conn, *store.RESULTS) == results


def _times(tmp_path, time: str):
    row = f"2026-01-05,{time},10.50,UAH,expense,5411,shop,note,,t1"
    repo = _old_repo(tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": _csv(row)})
    return read_raw(repo / "data" / "monobank_import", read_accounts(repo / "data" / "accounts.yaml"))


def test_naive_time_read_as_utc(tmp_path):
    (naive,) = _times(tmp_path / "n", "2026-01-05T12:00:00")
    (aware,) = _times(tmp_path / "a", "2026-01-05T14:00:00+02:00")
    assert naive.time == aware.time == datetime(2026, 1, 5, 12, 0, 0)


def test_unparsable_time_refuses(tmp_path):
    with pytest.raises(ValueError):
        _times(tmp_path, "not a time")


def _by_id(store_conn, kind: str) -> dict:
    inputs = store.load_inputs(store_conn, today=TODAY)
    return {x.id: x for x in (inputs.rulings if kind == "rulings" else inputs.rules)}


def test_imports_owners_and_budget_owner(store_conn, tmp_path):
    owners = {
        "o": {"display": "Owner O", "counterparty_strings": ["o-card"]},
        "p": {"display": "Owner P", "counterparty_strings": ["p-card", "p-name"]},
    }
    repo = _old_repo(
        tmp_path, accounts=(("acc1", "UAH", True),), owners=owners, budget_owner="p",
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))},
    )
    run(repo, store_conn)
    stored = {o.id: o for o in store.load_inputs(store_conn, today=TODAY).owners}
    assert [(o.id, o.display, o.counterparty_strings, o.budget) for o in stored.values()] == [
        ("o", "Owner O", ("o-card",), False),
        ("p", "Owner P", ("p-card", "p-name"), True),
    ]


def test_imports_cash_from(store_conn, tmp_path):
    repo = _old_repo(
        tmp_path, accounts=(("acc1", "UAH", True), ("cash-test", "UAH", True)),
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))},
    )
    run(repo, store_conn)
    assert {a.id: a.cash_from for a in store.load_inputs(store_conn, today=TODAY).accounts} == {
        "acc1": None, "cash-test": date(2026, 11, 1),
    }


def _manual_repo(tmp_path, *, overrides=None, manual=None, rows=("t1", "t2", "t3")):
    return _old_repo(
        tmp_path, overrides=overrides, manual=manual,
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(*(_row(t) for t in rows))},
    )


def test_imports_unpaired_and_white_card_rulings(store_conn, tmp_path):
    repo = _manual_repo(
        tmp_path,
        manual={"unpaired_transfers": {"t1": "note a"}, "unpaired_internal": {"t2": "note b"}, "white_card_spending": {"t3": "wc"}},
    )
    run(repo, store_conn)
    rulings = _by_id(store_conn, "rulings")
    assert rulings["exclude:cross-owner-unpaired:t1"].payload == {"reason": "cross-owner-unpaired", "note": "note a"}
    assert rulings["exclude:internal-transfer:t2"].payload == {"reason": "internal-transfer", "note": "note b"}
    assert (rulings["white_card:t3"].kind, dict(rulings["white_card:t3"].payload)) == ("white_card", {})


def test_white_card_alone_gets_one_white_card_ruling(store_conn, tmp_path):
    repo = _manual_repo(tmp_path, manual={"white_card_spending": {"t1": "wc"}})
    run(repo, store_conn)
    stored = [(g.id, g.kind) for g in store.load_inputs(store_conn, today=TODAY).rulings if g.transaction_id == "t1"]
    assert stored == [("white_card:t1", "white_card")]


_SPLIT = {"t1": {"note": "n", "parts": [{"amount": "2.00", "category": "food", "subcategory": "sub"}]}}


def test_white_card_with_split_writes_no_split_pending(store_conn, tmp_path, capsys):
    repo = _manual_repo(tmp_path, manual={"white_card_spending": {"t1": "wc"}, "splits": _SPLIT})
    run(repo, store_conn)
    rulings = _by_id(store_conn, "rulings")
    assert not [i for i in rulings if i.startswith("split_pending")]
    assert (rulings["white_card:t1"].kind, rulings["split:t1:1"].kind) == ("white_card", "split")
    assert "split_pending" not in capsys.readouterr().out


def test_white_card_split_leg_builds_in_rebuild(store_conn, tmp_path):
    owners = {
        "o": {"display": "Owner O", "counterparty_strings": ["o-name"]},
        "p": {"display": "Owner P", "counterparty_strings": ["p-name"]},
    }
    leg = "2026-01-05,2026-01-05T12:00:00+02:00,30.00,UAH,expense,5411,to p-name,,,t1"
    other = "2026-01-05,2026-01-05T13:00:00+02:00,7.00,UAH,expense,5411,shop,,,t9"
    repo = _old_repo(
        tmp_path, accounts=(("acc1", "UAH", True), ("acc2", "UAH", True)), owners=owners,
        rules=[{"name": "to-p", "priority": 1, "match": {"description_contains": "to p-name"}, "category": "misc"}],
        manual={"white_card_spending": {"t1": "wc"}, "splits": _SPLIT},
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(leg), "acc2_2026-01-01_2026-01-31.csv": _csv(other)},
    )
    (repo / "data" / "accounts.yaml").write_text(
        yaml.safe_dump({
            "budget_owner": "o", "owners": owners,
            "accounts": [
                {"id": "acc1", "name": "n1", "currency": "UAH", "owner": "o", "role": "spending", "include": True},
                {"id": "acc2", "name": "n2", "currency": "UAH", "owner": "p", "role": "spending", "include": True},
                {"id": "cash-test", "name": "c", "currency": "UAH", "owner": "o", "role": "spending", "include": True},
            ],
        })
    )
    run(repo, store_conn)
    parts = sorted((e.part, e.status, e.category, e.amount) for e in rebuild(store_conn, today=TODAY) if e.transaction_id == "t1")
    assert parts == [
        (0, "excluded", "misc", Decimal("-30.00")),
        (1, "kept", "food", Decimal("-2.00")),
        (2, "kept", "misc", Decimal("-28.00")),
    ]


def test_split_becomes_split_rulings(store_conn, tmp_path):
    split = {"t1": {"note": "n", "parts": [
        {"amount": "2.00", "category": "food", "subcategory": "sub"},
        {"amount": "3.00", "category": "misc", "description": "lunch", "date": "2026-01-06"},
    ]}}
    run(_manual_repo(tmp_path, manual={"splits": split}), store_conn)
    rulings = _by_id(store_conn, "rulings")
    assert (rulings["split:t1:1"].kind, dict(rulings["split:t1:1"].payload)) == (
        "split", {"amount": "2.00", "category": "food", "subcategory": "sub", "label": None, "date": None},
    )
    assert dict(rulings["split:t1:2"].payload) == {
        "amount": "3.00", "category": "misc", "subcategory": None, "label": "lunch", "date": "2026-01-06",
    }


def test_reimbursements_become_rulings(store_conn, tmp_path):
    run(_manual_repo(tmp_path, manual={"reimbursements": {"t1": "food"}}), store_conn)
    ruling = _by_id(store_conn, "rulings")["reimbursement:t1"]
    assert (ruling.kind, ruling.transaction_id, dict(ruling.payload)) == ("reimbursement", "t1", {"category": "food"})


def test_debts_and_people_imported(store_conn, tmp_path):
    manual = {
        "debt_people": {"alice": {"opening_balance": "10.00", "note": "start"}},
        "debts": {"t1": {"person": "alice", "kind": "lent", "note": "loan"}},
    }
    run(_manual_repo(tmp_path, manual=manual), store_conn)
    (person,) = (a for a in store.load_inputs(store_conn, today=TODAY).accounts if a.kind == "debt")
    assert (person.id, person.name, person.opening_balance) == ("alice", "alice", Decimal("10.00"))
    ruling = _by_id(store_conn, "rulings")["debt:t1"]
    assert (ruling.kind, dict(ruling.payload)) == ("debt", {"person": "alice", "kind": "lent", "note": "loan"})


_MANUAL_EXPENSES = {
    "manual-1": {"date": "2026-01-07", "account": "man1", "amount": "12.30", "category": "food",
                 "subcategory": "sub", "new_subcategory": True, "description": "paid cash", "note": "n1"},
    "manual-2": {"date": "2026-01-08", "account": "man1", "amount": "50.00", "category": "Income",
                 "description": "gift", "note": "n2", "direction": "income"},
}


def _manual_expense_repo(tmp_path):
    repo = _old_repo(
        tmp_path, accounts=(("acc1", "UAH", True), ("man1", "UAH", True)), manual={"manual_expenses": _MANUAL_EXPENSES},
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))},
    )
    (repo / "data" / "categories.yaml").write_text(yaml.safe_dump({"categories": [{"name": "food"}, {"name": "Income"}]}))
    return repo


def test_manual_expenses_become_manual_transactions(store_conn, tmp_path):
    run(_manual_expense_repo(tmp_path), store_conn)
    inputs = store.load_inputs(store_conn, today=TODAY)
    manual = {t.id: t for t in inputs.transactions if t.source == "manual"}
    first, second = manual["manual-1"], manual["manual-2"]
    assert (first.account_id, first.date, first.time, first.amount, first.currency, first.direction) == (
        "man1", date(2026, 1, 7), datetime(2026, 1, 7, 12, 0), Decimal("12.30"), "UAH", "expense",
    )
    assert (first.mcc, first.description, first.comment) == (None, "paid cash", "n1")
    assert second.direction == "income" and {t.source for t in inputs.transactions if t.id == "t1"} == {"bank"}
    rulings = _by_id(store_conn, "rulings")
    assert (rulings["manual:manual-1"].kind, dict(rulings["manual:manual-1"].payload)) == (
        "category", {"category": "food", "subcategory": "sub", "note": "n1"},
    )
    assert rulings["manual:manual-2"].payload["subcategory"] is None


def test_manual_transactions_land_kept_in_rebuild_and_survive_reimport(store_conn, tmp_path):
    repo = _manual_expense_repo(tmp_path)
    run(repo, store_conn)
    run(repo, store_conn)
    kept = {e.transaction_id: (e.status, e.category, e.amount) for e in rebuild(store_conn, today=TODAY) if e.transaction_id.startswith("manual-")}
    assert kept == {"manual-1": ("kept", "food", Decimal("-12.30")), "manual-2": ("kept", "Income", Decimal("50.00"))}


def test_reclassify_rules_imported(store_conn, tmp_path, capsys):
    run(_manual_repo(tmp_path), store_conn)
    rules = {r.id: r for r in store.load_inputs(store_conn, today=TODAY).rules if r.kind != "categorize" and r.kind != "exclude"}
    assert sorted((r.kind, r.id, dict(r.match), dict(r.result)) for r in rules.values()) == [
        ("cancellation", "import-cancellation", {"description_prefix": "Скасування."}, {}),
        ("credit_repayment", "import-credit-repayment", {"description_prefix": "Погашення "}, {}),
        ("investment_withdrawal", "import-investment-withdrawal", {"description_contains": "інжур", "direction": "income"}, {}),
        ("person_return", "alice-return", {"description_equals": "From: alice"}, {"person": "alice", "category": "food"}),
        ("person_return", "bob-return", {"description_equals": "From: bob"}, {"person": "bob", "category": "misc"}),
    ]
    assert "imported reclassify rules: 5" in capsys.readouterr().out


def test_atm_cash_rule_is_imported(store_conn, tmp_path):
    rule = {"name": "atm-cash", "priority": 5, "match": {"description_contains": "atm"}, "category": "misc", "subcategory": "Cash"}
    run(_old_repo(tmp_path, rules=[rule], files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))}), store_conn)
    stored = _by_id(store_conn, "rules")["atm-cash"]
    assert (stored.kind, dict(stored.match), dict(stored.result)) == (
        "categorize", {"description_contains": "atm"}, {"category": "misc", "subcategory": "Cash"},
    )


def test_missing_owners_key_raises_import_error(store_conn, tmp_path):
    repo = _manual_repo(tmp_path)
    (repo / "data" / "accounts.yaml").write_text(yaml.safe_dump({"budget_owner": "o", "accounts": []}))
    with pytest.raises(ValueError, match="owners: missing in accounts.yaml"):
        read_owners(repo / "data" / "accounts.yaml")


def test_unknown_cash_account_refuses(store_conn, tmp_path):
    repo = _old_repo(tmp_path, with_cash_account=False, files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))})
    with pytest.raises(ValueError, match="cash account 'cash-test' is not among the imported accounts"):
        run(repo, store_conn)


def test_imports_instalment_exception_ruling(store_conn, tmp_path):
    repo = _manual_repo(tmp_path, rows=("inst-1", "t2"))
    run(repo, store_conn)
    ruling = _by_id(store_conn, "rulings")["exclude:credit-drawdown:inst-1"]
    assert (ruling.kind, ruling.payload["reason"]) == ("exclude", "credit-drawdown")


def test_imports_exclude_rules_per_alternative(store_conn, tmp_path, capsys):
    run(_manual_repo(tmp_path), store_conn)
    rules = {r.id: r for r in store.load_inputs(store_conn, today=TODAY).rules if r.kind == "exclude"}
    assert sorted((r.id, r.match["description_contains"], r.result["reason"]) for r in rules.values()) == [
        ("import-exclude-cashback-roundup-1", "кешбек", "cashback-roundup"),
        ("import-exclude-cashback-roundup-2", "кешбэк", "cashback-roundup"),
        ("import-exclude-cashback-roundup-3", "округлення балансу", "cashback-roundup"),
        ("import-exclude-cashback-roundup-4", "округленя балансу", "cashback-roundup"),
        ("import-exclude-credit-drawdown-1", "кредит до завтра", "credit-drawdown"),
        ("import-exclude-credit-drawdown-2", "кредит готівкою", "credit-drawdown"),
        ("import-exclude-miles-to-charity-1", "виведення миль", "miles-to-charity"),
    ]
    assert "imported exclude rules: 7" in capsys.readouterr().out


def test_instalment_alternative_is_not_a_rule(store_conn, tmp_path):
    run(_manual_repo(tmp_path), store_conn)
    assert not [r for r in store.load_inputs(store_conn, today=TODAY).rules if "розстрочка" in str(r.match.get("description_contains"))]


def test_optional_letter_alternative_expands_to_two_literals(store_conn, tmp_path):
    run(_manual_repo(tmp_path), store_conn)
    literals = {r.match["description_contains"] for r in store.load_inputs(store_conn, today=TODAY).rules if r.kind == "exclude"}
    assert {"округлення балансу", "округленя балансу"} <= literals
    assert not any("?" in str(x) or "\\" in str(x) for x in literals)


def test_regex_metacharacter_alternative_refuses(store_conn, tmp_path):
    source = _EXCLUSIONS_SOURCE.replace("кешбек|", "кеш.бек|")
    repo = _old_repo(tmp_path, exclusions_source=source, files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))})
    with pytest.raises(ValueError, match="metacharacter"):
        run(repo, store_conn)


def test_drawdown_rule_has_direction_income(store_conn, tmp_path):
    run(_manual_repo(tmp_path), store_conn)
    by_id = _by_id(store_conn, "rules")
    assert by_id["import-exclude-credit-drawdown-2"].match == {"description_contains": "кредит готівкою", "direction": "income"}
    assert by_id["import-exclude-miles-to-charity-1"].match["direction"] == "income"
    assert by_id["import-exclude-miles-to-charity-1"].result["paired"] is True
    assert "direction" not in by_id["import-exclude-cashback-roundup-1"].match


def test_expense_row_with_drawdown_text_not_excluded_after_import_and_rebuild(store_conn, tmp_path):
    drawdown = "2026-01-05,2026-01-05T12:00:00+02:00,{amount},UAH,{direction},5411,кредит готівкою,,,{tid}"
    repo = _old_repo(
        tmp_path,
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(
            drawdown.format(amount="2000.00", direction="income", tid="in1"),
            drawdown.format(amount="500.00", direction="expense", tid="ex1"),
        )},
    )
    run(repo, store_conn)
    entries = {e.transaction_id: e for e in rebuild(store_conn, today=TODAY)}
    assert (entries["in1"].status, entries["in1"].reason, entries["in1"].decided_by) == (
        "excluded", "credit-drawdown", "rule:import-exclude-credit-drawdown-2",
    )
    assert entries["ex1"].status != "excluded"


def test_reimport_of_exclude_inputs_is_idempotent(store_conn, tmp_path):
    repo = _manual_repo(
        tmp_path,
        overrides={"t3": {"category": "food", "note": "n"}},
        manual={"unpaired_transfers": {"t1": "a"}, "white_card_spending": {"t3": "wc"}, "splits": _SPLIT},
    )
    first = run(repo, store_conn)
    stored = {(g.id, g.kind) for g in store.load_inputs(store_conn, today=TODAY).rulings}
    second = run(repo, store_conn)
    assert second == {t: (0, 0, 0, c.inserted) for t, c in first.items()}
    assert {(g.id, g.kind) for g in store.load_inputs(store_conn, today=TODAY).rulings} == stored


_INCOME = "2026-01-{day:02d},2026-01-{day:02d}T12:00:00+02:00,{amount},UAH,income,5411,salary,,,{tid}"


def _attribution_repo(tmp_path, attribution):
    return _old_repo(
        tmp_path,
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1", direction="income"), _row("t2"))},
        manual={"attribution": attribution},
    )


def test_attribution_becomes_attribute_rulings(store_conn, tmp_path):
    run(_attribution_repo(tmp_path, {"t1": "2026-01"}), store_conn)
    got = [r for r in store.load_inputs(store_conn, today=TODAY).rulings if r.kind == "attribute"]
    assert [(r.id, r.transaction_id, r.payload, r.created_by) for r in got] == [
        ("attribute:t1", "t1", {"budget_month": "2026-01"}, "import"),
    ]


def test_attribution_on_unknown_tx_refuses(store_conn, tmp_path):
    with pytest.raises(ValueError, match="attribution.*ghost"):
        run(_attribution_repo(tmp_path, {"t1": "2026-01", "ghost": "2026-02"}), store_conn)


def _fx_repo(tmp_path, *rows):
    return _old_repo(tmp_path, fx_rows=rows)


_RATE_A = "aaaaaaaaaaaa,,2026-01-07,41.0000,official,test-a,s1,,"
_RATE_B = "bbbbbbbbbbbb,,2026-01-07,41.2500,sell,test-b,,2026-01-07T10:00:00,note"


def test_fx_rates_imported_with_row_id(store_conn, tmp_path):
    run(_fx_repo(tmp_path, _RATE_A, _RATE_B), store_conn)
    got = sorted((x.id, x.date, x.rate, x.kind, x.method) for x in store.load_inputs(store_conn, today=TODAY).fx_rates)
    assert got == [
        ("aaaaaaaaaaaa", date(2026, 1, 7), Decimal("41.0000"), "official", "test-a"),
        ("bbbbbbbbbbbb", date(2026, 1, 7), Decimal("41.2500"), "sell", "test-b"),
    ]


def test_duplicate_fx_row_id_refuses(store_conn, tmp_path):
    with pytest.raises(ValueError, match="duplicate.*aaaaaaaaaaaa"):
        run(_fx_repo(tmp_path, _RATE_A, _RATE_A), store_conn)


def test_reimport_replaces_fx_rates(store_conn, tmp_path):
    run(_fx_repo(tmp_path, _RATE_A, _RATE_B), store_conn)
    other = tmp_path / "second"
    other.mkdir()
    run(_fx_repo(other, _RATE_B), store_conn)
    assert [x.id for x in store.load_inputs(store_conn, today=TODAY).fx_rates] == ["bbbbbbbbbbbb"]


def _accounts_after_import(store_conn, tmp_path):
    repo = _old_repo(tmp_path, accounts=(("acc1", "UAH", True), ("fop-test", "USD", True)))
    run(repo, store_conn)
    return {a.id: a for a in store.load_inputs(store_conn, today=TODAY).accounts}


def test_fop_account_gets_floor_step_100(store_conn, tmp_path):
    assert _accounts_after_import(store_conn, tmp_path)["fop-test"].fx_income_floor_step == Decimal("100")


def test_other_accounts_get_floor_step_5(store_conn, tmp_path):
    got = _accounts_after_import(store_conn, tmp_path)
    assert {i: a.fx_income_floor_step for i, a in got.items() if i != "fop-test"} == {"acc1": Decimal("5"), "cash-test": Decimal("5")}


def test_cash_opening_imported_on_cash_account(store_conn, tmp_path):
    got = _accounts_after_import(store_conn, tmp_path)
    assert got["cash-test"].cash_opening == Decimal("250.50")
    assert got["cash-test"].cash_from == date(2026, 11, 1)
    assert got["acc1"].cash_opening is None


def test_cli_reads_the_url_from_the_environment(mongo_conn, mongo_db_url, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", mongo_db_url)
    main(["--old-repo", str(_db_repo(tmp_path))])
    assert "imported attribute rulings: 0" in capsys.readouterr().out
    assert len(store.load_inputs(mongo_conn, today=TODAY).rulings) == 2


def test_cli_without_db_and_without_the_variable_exits_with_the_message(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("MONEYFLOW_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit):
        main(["--old-repo", str(tmp_path)])
    assert "--db or MONEYFLOW_DATABASE_URL is required" in capsys.readouterr().err


# ---------------------------------------------------------------- the plan lives in the app (MF-19/T1, spec 5)


def test_run_leaves_an_app_saved_plan_line_unchanged_and_prints_the_kept_line(store_conn, tmp_path, capsys):
    repo = _old_repo(tmp_path)
    run(repo, store_conn)
    store.set_plan_amount(store_conn, "2026-12", "food", "cafe", "UAH", Decimal("42.00"))
    saved = store.load_plan_lines(store_conn)
    assert [(p.id, p.amount, p.source, p.handed_over) for p in saved] == [("2026-12|food|cafe|UAH", Decimal("42.00"), "app", False)]
    capsys.readouterr()
    counts = run(repo, store_conn)
    assert "plan_lines" not in counts
    assert capsys.readouterr().out.rstrip().endswith("plan_lines: kept (the plan lives in the app)")
    assert store.load_plan_lines(store_conn) == saved


def test_read_plan_is_no_longer_importable_from_the_reader():
    import tools.import_old.read as reader

_APP_NAMES = ("name_changes", "subcategories")


@pytest.fixture
def names_conn(mongo_conn):
    for name in _APP_NAMES:
        mongo_conn.db[name].delete_many({})
    yield mongo_conn
    for name in _APP_NAMES:
        mongo_conn.db[name].delete_many({})


def _plant_change(conn, seq: int, category: str, subcategory: str | None, new_category: str | None, new_subcategory: str | None) -> None:
    conn.db.name_changes.insert_one({
        "_id": seq, "category": category, "subcategory": subcategory, "new_category": new_category,
        "new_subcategory": new_subcategory, "created_at": datetime(2026, 1, 1),
    })


def _stored_names(conn) -> dict[str, set]:
    inputs = store.load_inputs(conn, today=TODAY)
    return {
        "categories": set(inputs.categories),
        "rules": {r.result["category"] for r in inputs.rules if r.kind == "categorize"},
        "rulings": {g.payload["category"] for g in inputs.rulings if g.kind == "split"},
        "plan_lines": {p.category for p in store.load_plan_lines(conn)},
    }


def test_an_import_from_an_old_name_ends_with_no_rows_on_it(names_conn, tmp_path):
    _plant_change(names_conn, 1, "food", None, "Groceries", None)
    run(_db_repo(tmp_path), names_conn)
    stored = _stored_names(names_conn)
    assert stored["categories"] == {"Groceries", "misc"}
    assert stored["rules"] == {"Groceries"}
    assert stored["rulings"] == {"Groceries", "misc"}
    assert names_conn.db.categories.count_documents({"name": "food"}) == 0


def test_an_import_translates_a_subcategory(names_conn, tmp_path):
    _plant_change(names_conn, 1, "misc", "s", "misc", "t")
    run(_db_repo(tmp_path), names_conn)
    rulings = {g.id: dict(g.payload) for g in store.load_inputs(names_conn, today=TODAY).rulings}
    assert rulings["split:t1:2"]["subcategory"] == "t"
    assert rulings["split:t1:1"]["subcategory"] is None


def test_a_second_import_after_a_rename_changes_nothing(names_conn, tmp_path):
    _plant_change(names_conn, 1, "food", None, "Groceries", None)
    repo = _db_repo(tmp_path)
    run(repo, names_conn)
    assert "Groceries" in _stored_names(names_conn)["categories"]
    second = run(repo, names_conn)
    assert {t: (c.inserted, c.updated, c.deleted) for t, c in second.items()} == dict.fromkeys(second, (0, 0, 0))
    assert "food" not in _stored_names(names_conn)["categories"]


def test_a_removed_category_is_dropped_from_the_incoming_categories(names_conn, tmp_path):
    _plant_change(names_conn, 1, "misc", None, None, None)
    repo = _old_repo(
        tmp_path, rules=[{"name": "r1", "priority": 1, "match": {"description_contains": "shop"}, "category": "food"}],
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))},
    )
    run(repo, names_conn)
    assert _stored_names(names_conn)["categories"] == {"food"}
    run(repo, names_conn)
    assert _stored_names(names_conn)["categories"] == {"food"}


def test_the_import_prints_what_a_name_change_applied(names_conn, tmp_path, capsys):
    _plant_change(names_conn, 1, "food", None, "Groceries", None)
    run(_db_repo(tmp_path), names_conn)
    lines = capsys.readouterr().out.splitlines()
    assert "name changes applied: 1" in lines
    # the category name, the rules.yaml rule, the person_return rule and one ruling of the fixture repo
    assert [ln for ln in lines if ln.startswith("name change ")] == ["name change 1: food -> Groceries (4)"]


def test_the_name_change_lines_come_after_the_header_line(names_conn, tmp_path, capsys):
    _plant_change(names_conn, 1, "food", None, "Groceries", None)
    run(_db_repo(tmp_path), names_conn)
    lines = capsys.readouterr().out.splitlines()
    assert "name changes applied: 1" in lines
    assert lines.index("name changes applied: 1") + 1 == lines.index("name change 1: food -> Groceries (4)")


def test_the_import_prints_a_subcategory_change_and_a_remove(names_conn, tmp_path, capsys):
    _plant_change(names_conn, 1, "misc", "s", "misc", "t")
    _plant_change(names_conn, 2, "food", None, None, None)
    run(_db_repo(tmp_path), names_conn)
    lines = capsys.readouterr().out.splitlines()
    assert "name changes applied: 2" in lines
    assert [ln for ln in lines if ln.startswith("name change ")] == [
        "name change 1: misc / s -> t (1)", "name change 2: food -> removed (1)",
    ]


def test_a_repo_already_on_the_new_name_prints_zero_and_no_change_line(names_conn, tmp_path, capsys):
    _plant_change(names_conn, 1, "food", None, "Groceries", None)
    repo = _old_repo(
        tmp_path, rules=[{"name": "r1", "priority": 1, "match": {"description_contains": "shop"}, "category": "Groceries"}],
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))},
    )
    (repo / "data" / "categories.yaml").write_text(yaml.safe_dump({"categories": [{"name": "Groceries"}, {"name": "misc"}]}))
    person_returns = repo / "scripts" / "python" / "finance" / "person_returns.py"
    person_returns.write_text(_PERSON_RETURNS_SOURCE.replace('"food"', '"Groceries"'))
    run(repo, names_conn)
    out = capsys.readouterr().out
    assert "name changes applied: 0" in out.splitlines()
    assert not re.search(r"^name change \d+:", out, re.MULTILINE)


def test_an_import_with_no_stored_changes_prints_zero(names_conn, tmp_path, capsys):
    run(_db_repo(tmp_path), names_conn)
    assert "name changes applied: 0" in capsys.readouterr().out.splitlines()


def test_a_rebuild_after_a_rename_leaves_the_ledger_counts_per_name_unchanged(names_conn, tmp_path):
    run(_db_repo(tmp_path), names_conn)
    before = Counter(e.category for e in rebuild(names_conn, today=TODAY))
    assert before["food"] >= 1
    mongo.rename_category(names_conn, "food", "Groceries")
    expected = Counter({("Groceries" if name == "food" else name): n for name, n in before.items()})
    assert Counter(e.category for e in store.load_ledger(names_conn)) == expected
    assert Counter(e.category for e in rebuild(names_conn, today=TODAY)) == expected


def _seed_import_override(store_conn) -> None:
    insert_row(store_conn, "rulings", {
        "id": "override:t1", "transaction_id": "t1", "kind": "category",
        "payload": {"category": "food", "subcategory": None, "note": "n"}, "created_by": "import",
        "created_at": datetime(2026, 1, 1)})


def test_import_refuses_while_overrides_not_adopted(store_conn, tmp_path, capsys, monkeypatch):
    _seed_import_override(store_conn)
    before = read_rows(store_conn, "rulings")
    repo = _db_repo(tmp_path)

    def boom(*args, **kwargs):
        raise AssertionError("read before the refusal")

    for name in [n for n in dir(import_main) if n.startswith("read_")]:
        monkeypatch.setattr(import_main, name, boom)
    with pytest.raises(SystemExit) as exc:
        run(repo, store_conn)
    assert exc.value.code == 2
    assert "(1)" in capsys.readouterr().err
    assert read_rows(store_conn, "rulings") == before


def test_import_does_not_read_overrides(store_conn, tmp_path):
    repo = _old_repo(
        tmp_path, overrides={"t1": {"category": "food", "note": "n"}},
        files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))},
    )
    run(repo, store_conn)
    assert [g for g in store.load_inputs(store_conn, today=TODAY).rulings if g.transaction_id == "t1"] == []


def test_import_after_adoption_keeps_adopted_rulings(store_conn, tmp_path):
    _seed_import_override(store_conn)
    before = {r["id"]: r for r in read_rows(store_conn, "rulings")}
    adopt(store_conn)
    repo = _old_repo(tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": _csv(_row("t1"))})
    counts = run(repo, store_conn)
    after = {r["id"]: r for r in read_rows(store_conn, "rulings")}
    assert after == {"override:t1": before["override:t1"] | {"created_by": "operator"}}
    assert counts["rulings"].deleted == 0


# MF-36/T1: debt_people become debt accounts (Fork 2 A)

def _plant_debt_account(conn, id: str, name: str, opening: str) -> dict:
    """A stored debt account written around the store API (raw document, as the move tool leaves it)."""
    from bson.decimal128 import Decimal128

    doc = {
        "_id": id, "id": id, "name": name, "currency": "UAH", "owner": "o", "role": "debt", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal128("1.00"), "cash_opening": None, "kind": "debt",
        "opening_balance": Decimal128(opening),
    }
    conn.db.accounts.insert_one(doc)
    return doc


def _accounts(conn) -> dict:
    return {a.id: a for a in store.load_inputs(conn, today=TODAY).accounts}


def test_t1_debt_people_inserts_a_new_debt_account(store_conn, tmp_path):
    run(_manual_repo(tmp_path, manual={"debt_people": {"alice": {"opening_balance": "10.00", "note": "start"}}}), store_conn)
    a = _accounts(store_conn).get("alice")
    assert a is not None, "no account alice after the import"
    assert (a.kind, a.name, a.currency, a.owner, a.role, a.include) == ("debt", "alice", "UAH", "o", "debt", False)
    assert (a.cash_from, a.cash_opening, a.fx_income_floor_step, a.opening_balance) == (None, None, Decimal("1"), Decimal("10.00"))


def test_t1_import_reads_kinds_of_the_accounts_it_reads(store_conn, tmp_path):
    run(_manual_repo(tmp_path), store_conn)
    assert {a.id: a.kind for a in _accounts(store_conn).values()} == {"acc1": "bank", "cash-test": "cash"}


def test_t1_import_never_updates_a_stored_debt_account_and_says_not_applied(store_conn, tmp_path, capsys):
    planted = _plant_debt_account(store_conn, "alice", "Alice Stored", "99.00")
    run(_manual_repo(tmp_path, manual={"debt_people": {"alice": {"opening_balance": "10.00"}}}), store_conn)
    assert "debt_people alice: differs from the stored debt account, not applied" in capsys.readouterr().out
    assert store_conn.db.accounts.find_one({"_id": "alice"}) == planted


def test_t1_a_stored_debt_account_survives_an_import_run(store_conn, tmp_path):
    _plant_debt_account(store_conn, "carol", "Carol", "5.00")
    run(_manual_repo(tmp_path), store_conn)
    carol = _accounts(store_conn).get("carol")
    assert carol is not None, "stored debt account carol was deleted by the import"
    assert (carol.kind, carol.opening_balance) == ("debt", Decimal("5.00"))
    assert run(_manual_repo(tmp_path / "again"), store_conn) is not None
    assert _accounts(store_conn)["carol"].kind == "debt"


@pytest.mark.parametrize("clash", ["acc1", "cash-test"])
def test_t1_import_refuses_a_debt_person_with_the_id_of_a_bank_or_cash_account(store_conn, tmp_path, clash):
    repo = _manual_repo(tmp_path, manual={"debt_people": {clash: {"opening_balance": "1.00"}}})
    with pytest.raises(SystemExit) as refusal:
        run(repo, store_conn)
    assert refusal.value.code == 2


def test_t1_debt_people_import_keeps_the_note_of_a_new_person(store_conn, tmp_path):
    run(_manual_repo(tmp_path, manual={"debt_people": {"alice": {"opening_balance": "10.00", "note": "start"}}}), store_conn)
    assert _accounts(store_conn)["alice"].note == "start"


# MF-40/T1: the import keeps investment accounts

def _plant_investment_account(conn, id: str) -> dict:
    """A stored investment account written around the store API."""
    from bson.decimal128 import Decimal128

    doc = {
        "_id": id, "id": id, "name": "Fund", "currency": "UAH", "owner": "o", "role": "investment", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal128("1.00"), "cash_opening": None, "kind": "investment",
        "opening_balance": Decimal128("5.00"), "note": "kept",
    }
    conn.db.accounts.insert_one(doc)
    return doc


def test_t1_a_stored_investment_account_survives_an_import_run(store_conn, tmp_path):
    planted = _plant_investment_account(store_conn, "fund")
    refused = None
    try:
        run(_manual_repo(tmp_path), store_conn)
    except StoreRefused as refusal:
        refused = refusal.constraint
    assert refused is None
    assert store_conn.db.accounts.find_one({"_id": "fund"}) == planted
    run(_manual_repo(tmp_path / "again"), store_conn)
    assert store_conn.db.accounts.find_one({"_id": "fund"}) == planted


def test_t1_import_refuses_an_account_with_the_id_of_a_stored_investment_account(store_conn, tmp_path):
    planted = _plant_investment_account(store_conn, "acc1")
    with pytest.raises(SystemExit) as refusal:
        run(_manual_repo(tmp_path), store_conn)
    assert refusal.value.code == 2
    assert store_conn.db.accounts.find_one({"_id": "acc1"}) == planted


def test_t1_import_refuses_an_account_with_the_id_of_a_stored_debt_account(store_conn, tmp_path):
    planted = _plant_investment_account(store_conn, "acc1") | {"kind": "debt"}
    store_conn.db.accounts.replace_one({"_id": "acc1"}, planted)
    with pytest.raises(SystemExit) as refusal:
        run(_manual_repo(tmp_path), store_conn)
    assert refusal.value.code == 2
    assert store_conn.db.accounts.find_one({"_id": "acc1"}) == planted


def test_t1_import_refuses_a_debt_person_with_the_id_of_a_stored_investment_account(store_conn, tmp_path):
    planted = _plant_investment_account(store_conn, "fund")
    repo = _manual_repo(tmp_path, manual={"debt_people": {"fund": {"opening_balance": "1.00"}}})
    with pytest.raises(SystemExit) as refusal:
        run(repo, store_conn)
    assert refusal.value.code == 2
    assert store_conn.db.accounts.find_one({"_id": "fund"}) == planted


# ---------------------------------------------------------------- MF-39/T2: data/balances.json

_READ_AT = "2026-12-19T18:05:00+00:00"
_AMOUNTS = ("73190", "985")  # must never reach the output


def _entry(own="73190.25", currency="UAH", read_at=_READ_AT):
    return {"own": own, "currency": currency, "read_at": read_at, "raw_balance": 7319025, "raw_credit_limit": 0}


def _balances_file(repo, accounts=None, rates=None, schema=1) -> None:
    (repo / "data" / "balances.json").write_text(json.dumps({
        "schema": schema, "accounts": {"acc1": _entry()} if accounts is None else accounts,
        "rates": {"USD": {"rate": "45.0000", "date": "2026-12-19"}} if rates is None else rates}))


def _stored_amounts(conn):
    balances, rates = store.load_balances(conn)
    return {k: v.amount for k, v in balances.items()}, {k: v.rate for k, v in rates.items()}


def _run_output(repo, conn, capsys):
    capsys.readouterr()
    counts = run(repo, conn)
    assert "transactions" in counts  # run() returned as usual
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert not [a for a in _AMOUNTS if a in text]
    return text.splitlines()


def test_balances_of_an_account_new_in_the_same_run_are_saved_with_the_rate(store_conn, tmp_path, capsys):
    repo = _db_repo(tmp_path)
    _balances_file(repo)
    _run_output(repo, store_conn, capsys)
    assert _stored_amounts(store_conn) == ({"acc1": Decimal("73190.25")}, {"USD": Decimal("45.0000")})
    read_at = store.load_balances(store_conn)[0]["acc1"].read_at
    assert read_at.replace(tzinfo=None) == datetime(2026, 12, 19, 18, 5)


def test_no_balances_file_is_said_and_the_stored_rows_stay(store_conn, tmp_path, capsys):
    repo = _db_repo(tmp_path)
    _balances_file(repo)
    run(repo, store_conn)
    (repo / "data" / "balances.json").unlink()
    assert "balances: no file" in _run_output(repo, store_conn, capsys)
    assert _stored_amounts(store_conn) == ({"acc1": Decimal("73190.25")}, {"USD": Decimal("45.0000")})


def _text(body):
    return lambda repo: (repo / "data" / "balances.json").write_text(body)


def _file(**kw):
    return lambda repo: _balances_file(repo, **kw)


def _without(field):
    return _file(accounts={"cash-test": _entry(), "acc1": {k: v for k, v in _entry().items() if k != field}})


_BROKEN = {
    "not_json": _text('{"schema": 1, "accounts": {"acc1": {"own": "73190.25"'),
    "schema_2": _file(schema=2),
    "no_own": _without("own"),
    "no_currency": _without("currency"),
    "no_read_at": _without("read_at"),
    "bad_amount": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="73190.2.5")}),
    "bad_rate": _file(rates={"USD": {"rate": "45,0", "date": "2026-12-19"}}),
    "no_rate_date": _file(rates={"USD": {"rate": "45.0000"}}),
    "huge_amount": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="1e1000000")}),
    "nan_amount": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="NaN")}),
    "amount_with_three_decimals": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="73190.255")}),
    "zero_rate": _file(rates={"USD": {"rate": "0", "date": "2026-12-19"}}),
    "rate_longer_than_a_stored_number": _file(rates={"USD": {"rate": "45." + "0" * 35 + "1", "date": "2026-12-19"}}),
    "rate_with_five_decimals": _file(rates={"USD": {"rate": "0.00001", "date": "2026-12-19"}}),
    "read_at_without_an_offset": _file(accounts={"cash-test": _entry(), "acc1": _entry(read_at="2026-12-19T18:05:00")}),
    "a_directory": lambda repo: (repo / "data" / "balances.json").mkdir(),
}


@pytest.mark.parametrize("breaking", _BROKEN.values(), ids=_BROKEN.keys())
def test_a_broken_balances_file_is_refused_and_nothing_is_saved(store_conn, tmp_path, capsys, breaking):
    repo = _db_repo(tmp_path)
    breaking(repo)
    lines = _run_output(repo, store_conn, capsys)
    assert [line for line in lines if line.startswith("balances: REFUSED ")]
    assert _stored_amounts(store_conn) == ({}, {})


def test_a_skipped_balance_is_named_and_the_others_are_saved(store_conn, tmp_path, capsys):
    repo = _db_repo(tmp_path)
    _balances_file(repo, accounts={"acc1": _entry(), "acc-ghost": _entry(own="985.00")})
    assert "balances: skipped acc-ghost" in _run_output(repo, store_conn, capsys)
    assert _stored_amounts(store_conn)[0] == {"acc1": Decimal("73190.25")}


# ---------------------------------------------------------------- MF-45/T1: the credit limit of a card


def _limit_entry(**changes):
    entry = {k: v for k, v in _entry().items() if k != "raw_credit_limit"}
    return {**entry, **changes}


def _read_limit(tmp_path, entry):
    (tmp_path / "data").mkdir()
    _balances_file(tmp_path, accounts={"card-test": entry})
    balances, _ = read_balances(tmp_path / "data" / "balances.json")
    return balances[0].credit_limit


@pytest.mark.parametrize(("raw", "limit"), [
    (2000000, "20000.00"), (1, "0.01"), (99999999999999, "999999999999.99")])
def test_a_raw_credit_limit_is_read_in_minor_units(tmp_path, raw, limit):
    assert _read_limit(tmp_path, _limit_entry(raw_credit_limit=raw)) == Decimal(limit)


@pytest.mark.parametrize("entry", [_limit_entry(), _limit_entry(raw_credit_limit=0)], ids=["missing", "zero"])
def test_a_missing_or_zero_raw_credit_limit_is_none(tmp_path, entry):
    assert _read_limit(tmp_path, entry) is None


@pytest.mark.parametrize(("raw", "shown"), [
    (None, "None"), ("2000000", "2000000"), (2000000.5, "2000000.5"), (-2000000, "2000000"), (True, "True"),
    (False, "False"), (100000000000000, "100000000000000")],
    ids=["null", "text", "float", "negative", "true", "false", "15-digits"])
def test_a_bad_raw_credit_limit_is_refused_without_its_value(tmp_path, raw, shown):
    with pytest.raises(ValueError) as refusal:
        _read_limit(tmp_path, _limit_entry(raw_credit_limit=raw))
    reason = str(refusal.value)
    assert "card-test" in reason and "raw_credit_limit" in reason
    assert shown.lower() not in reason.lower()


def test_counted_on_becomes_counted_on_rulings(store_conn, tmp_path, capsys):
    block = {"t1": date(2026, 2, 1), "t2": {1: date(2026, 2, 1)}}
    run(_manual_repo(tmp_path, manual={"counted_on": block}), store_conn)
    got = sorted((r for r in store.load_inputs(store_conn, today=TODAY).rulings if r.kind == "counted_on"), key=lambda r: r.id)
    assert [(r.id, r.transaction_id, r.payload, r.created_by) for r in got] == [
        ("counted_on:t1", "t1", {"date": "2026-02-01", "part": None}, "import"),
        ("counted_on:t2:1", "t2", {"date": "2026-02-01", "part": "1"}, "import"),
    ]
    assert "imported counted_on rulings: 2" in capsys.readouterr().out


def test_counted_on_unknown_tx_refuses(store_conn, tmp_path):
    repo = _manual_repo(tmp_path, manual={"counted_on": {"t1": date(2026, 2, 1), "ghost": date(2026, 2, 1)}})
    with pytest.raises(ValueError, match="counted_on.*ghost"):
        run(repo, store_conn)


@pytest.mark.parametrize("entry", ["2026-13-01", "01.02.2026", {1: "soon"}, {0: "2026-02-01"}, {"x": "2026-02-01"}],
                         ids=["no-such-month", "wrong-form", "part", "part-zero", "part-not-a-number"])
def test_counted_on_bad_entry_refuses_and_stores_nothing(store_conn, tmp_path, entry):
    with pytest.raises(ValueError, match="counted_on"):
        run(_manual_repo(tmp_path, manual={"counted_on": {"t1": entry}}), store_conn)
    inputs = store.load_inputs(store_conn, today=TODAY)
    assert (inputs.transactions, inputs.rulings) == ((), ())


# ---------------------------------------------------------------- MF-48/T3: the files moved


def test_after_the_move_the_import_exits_2_before_it_reads_a_file(store_conn, tmp_path):
    run(_manual_repo(tmp_path), store_conn)
    store_conn.db.build_state.insert_one({"_id": "inputs", "files_moved_at": datetime(2026, 1, 1)})
    before = read_rows(store_conn, "transactions"), store.load_version(store_conn)
    try:
        run(tmp_path / "no-such-repo", store_conn)
        outcome = "ran"
    except SystemExit as refusal:
        outcome = refusal.code
    except FileNotFoundError:
        outcome = "read a file"
    assert outcome == 2
    assert (read_rows(store_conn, "transactions"), store.load_version(store_conn)) == before
