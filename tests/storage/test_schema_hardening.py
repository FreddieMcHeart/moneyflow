"""Schema hardening (MF-8): constraints, foreign keys, indexes and created_at at head, and the L1 convention."""

from datetime import date
from decimal import Decimal

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from moneyflow.core.model import LedgerEntry
from moneyflow.storage import db

_BEFORE = "0006_plan_lines"


def _parents(conn):
    conn.execute("insert into owners (id, display, counterparty_strings, budget) values ('o1', 'O', '{}', true)")
    conn.execute(
        "insert into accounts (id, name, currency, owner, role, include, fx_income_floor_step)"
        " values ('a1', 'A', 'UAH', 'o1', 'spending', true, 5)"
    )
    conn.execute(
        "insert into transactions (id, account_id, date, time, amount, currency, direction, description, comment, source)"
        " values ('t1', 'a1', '2026-10-01', '2026-10-01T10:00:00Z', 1, 'UAH', 'expense', 'x', '', 'bank')"
    )
    conn.execute("insert into categories (name, created_by) values ('food', 'import')")


def _insert(conn, table, row):
    columns = ", ".join(row)
    marks = ", ".join(["%s"] * len(row))
    conn.execute(f"insert into {table} ({columns}) values ({marks})", tuple(row.values()))


def _ledger(conn, **bad):
    row = {
        "transaction_id": "t1", "part": 0, "date": "2026-10-01", "account_id": "a1", "category": "food",
        "subcategory": "", "amount": -1, "currency": "UAH", "status": "kept", "reason": None,
        "decided_by": "rule:r1", "direction": "expense", "via": None, "budget_month": "2026-10",
        "amount_uah": -1, "rate": 1, "rate_kind": "sell",
    }
    _insert(conn, "ledger_entries", {**row, **bad})


def _summary(conn, **bad):
    row = {
        "budget_month": "2026-10", "currency": "UAH", "income": 0, "total_actual": 0,
        "cycle_start": "2026-10-01", "cycle_end": None, "cycle_open": True, "days_total": None,
        "days_left": None, "cash_in_hand": None, "built_for": "2026-10-02",
    }
    _insert(conn, "month_summaries", {**row, **bad})


def _plan(conn, **bad):
    row = {
        "id": "p1", "budget_month": "2026-10", "category": "food", "subcategory": "", "currency": "UAH",
        "amount": 1, "source": None, "handed_over": False,
    }
    _insert(conn, "plan_lines", {**row, **bad})


def _fx(conn, **bad):
    row = {"id": "f1", "date": "2026-10-01", "rate": 41, "kind": "sell", "method": "m"}
    _insert(conn, "fx_rates", {**row, **bad})


def _refused(conn, error, write, **bad):
    _parents(conn)
    with pytest.raises(error):
        write(conn, **bad)


def test_ledger_transaction_must_exist(conn):
    _refused(conn, psycopg.errors.ForeignKeyViolation, _ledger, transaction_id="nope")


def test_ledger_account_must_exist(conn):
    _refused(conn, psycopg.errors.ForeignKeyViolation, _ledger, account_id="nope")


def test_ledger_category_must_exist(conn):
    _refused(conn, psycopg.errors.ForeignKeyViolation, _ledger, category="nope")


def test_plan_line_category_must_exist(conn):
    _refused(conn, psycopg.errors.ForeignKeyViolation, _plan, category="nope")


def test_valid_rows_are_accepted(conn):
    _parents(conn)
    _ledger(conn)
    _summary(conn)
    _plan(conn)
    _fx(conn)


def test_expense_cannot_be_positive(conn):
    _refused(conn, psycopg.errors.CheckViolation, _ledger, amount=1)


def test_income_cannot_be_negative(conn):
    _refused(conn, psycopg.errors.CheckViolation, _ledger, direction="income", amount=-1)


@pytest.mark.parametrize("rate", [-1, 0])
def test_fx_rate_must_be_positive(conn, rate):
    _refused(conn, psycopg.errors.CheckViolation, _fx, rate=rate)


def test_ledger_rate_must_be_positive(conn):
    _refused(conn, psycopg.errors.CheckViolation, _ledger, rate=-1)


def test_ledger_rate_kind_must_be_sell_or_official(conn):
    _refused(conn, psycopg.errors.CheckViolation, _ledger, rate_kind="midpoint")


@pytest.mark.parametrize("write", [_ledger, _summary, _plan], ids=["ledger_entries", "month_summaries", "plan_lines"])
@pytest.mark.parametrize("bad", [{"budget_month": "2026-13"}, {"currency": "usd"}], ids=["budget_month", "currency"])
def test_month_and_currency_shape(conn, write, bad):
    _refused(conn, psycopg.errors.CheckViolation, write, **bad)


def test_ledger_subcategory_cannot_be_null(conn):
    _refused(conn, psycopg.errors.NotNullViolation, _ledger, subcategory=None)


def test_created_at_on_rules_and_rulings(conn):
    rows = conn.execute(
        "select table_name, data_type, is_nullable from information_schema.columns"
        " where column_name = 'created_at' and table_name in ('rules', 'rulings') order by table_name"
    ).fetchall()
    assert rows == [
        {"table_name": "rules", "data_type": "timestamp with time zone", "is_nullable": "NO"},
        {"table_name": "rulings", "data_type": "timestamp with time zone", "is_nullable": "NO"},
    ]


_INDEXES = [
    ("accounts_owner_idx", "accounts", "owner"),
    ("transactions_account_id_idx", "transactions", "account_id"),
    ("rulings_transaction_id_idx", "rulings", "transaction_id"),
    ("ledger_entries_account_id_idx", "ledger_entries", "account_id"),
    ("ledger_entries_category_idx", "ledger_entries", "category"),
    ("plan_lines_category_idx", "plan_lines", "category"),
]


@pytest.mark.parametrize(("name", "table", "column"), _INDEXES, ids=[i[0] for i in _INDEXES])
def test_index_exists_and_is_led_by_its_column(conn, name, table, column):
    rows = conn.execute(
        "select a.attname from pg_class c join pg_index i on i.indexrelid = c.oid"
        " join pg_attribute a on a.attrelid = i.indrelid and a.attnum = i.indkey[0]"
        " where c.relname = %s and i.indrelid = %s::regclass",
        (name, table),
    ).fetchall()
    assert [r["attname"] for r in rows] == [column]


_ROWS = {
    "owners": {"id": "o1", "display": "O", "counterparty_strings": [], "budget": True},
    "people": {"id": "pe1", "display": "P", "opening_balance": 0, "note": None},
    "accounts": {"id": "a1", "name": "A", "currency": "UAH", "owner": "o1", "role": "spending", "include": True,
                 "fx_income_floor_step": 5},
    "categories": {"name": "food", "created_by": "import"},
    "rules": {"id": "r1", "kind": "categorize", "priority": 1, "ordinal": 0, "match": "{}", "result": "{}",
              "active": True, "created_by": "operator"},
    "rulings": {"id": "g1", "transaction_id": "t1", "kind": "category", "payload": "{}", "created_by": "operator"},
}


def test_round_trip_keeps_every_row(db_url, conn):
    _parents(conn)
    for table in ("people", "rules", "rulings"):
        _insert(conn, table, _ROWS[table])
    _ledger(conn)
    _summary(conn)
    _plan(conn)
    _fx(conn)
    tables = [*_ROWS, "transactions", "ledger_entries", "month_summaries", "plan_lines", "fx_rates"]

    def counts():
        return {t: conn.execute(f"select count(*) as n from {t}").fetchone()["n"] for t in tables}

    before = counts()
    assert all(n == 1 for n in before.values())
    config = Config(str(db._ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", db_url)
    try:
        command.downgrade(config, _BEFORE)
        db.migrate(db_url)
    finally:
        db.migrate(db_url)
    assert counts() == before


def test_save_ledger_stores_no_subcategory_as_empty_and_reads_it_back_as_none(conn):
    _parents(conn)
    entry = LedgerEntry(
        "t1", 0, date(2026, 10, 1), "a1", "food", None, Decimal("-1.00"), "UAH", "kept", None, "rule:r1",
        "expense", None, None, None, None, None,
    )
    db.save_ledger(conn, (entry,), summaries=(), built_for=date(2026, 10, 2))
    assert conn.execute("select subcategory from ledger_entries").fetchone() == {"subcategory": ""}
    assert db.load_ledger(conn) == (entry,)
