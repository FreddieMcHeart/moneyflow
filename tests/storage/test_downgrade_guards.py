"""Old downgrades refuse while a table they drop holds operator rows (F4)."""
import pytest
from alembic import command
from alembic.config import Config

from moneyflow.storage import db

_OWNER = "insert into owners (id, display, counterparty_strings, budget) values ('o1', 'O', '{}', true)"
_ACCOUNT_V1 = "insert into accounts (id, name, currency, owner, role, include) values ('a1', 'A', 'UAH', 'o1', 'spending', true)"
_TRANSACTION_V1 = (
    "insert into transactions (id, account_id, date, time, amount, currency, direction, description, comment)"
    " values ('t1', 'a1', '2026-10-01', '2026-10-01T10:00:00Z', 1, 'UAH', 'expense', 'x', '')"
)
_RULE = (
    "insert into rules (id, kind, priority, ordinal, match, result, active, created_by)"
    " values ('r1', 'categorize', 1, 1, '{}', '{}', true, 'operator')"
)
_RULING = "insert into rulings (id, transaction_id, kind, payload, created_by) values ('g1', 't1', 'category', '{}', 'operator')"
_CATEGORY = "insert into categories (name, created_by) values ('food', 'operator')"
_FX_RATE = "insert into fx_rates (id, date, rate, kind, method) values ('f1', '2026-10-01', 40, 'sell', 'm')"
_PLAN_LINE = (
    "insert into plan_lines (id, budget_month, category, subcategory, currency, amount)"
    " values ('p1', '2026-10', 'food', '', 'UAH', 1)"
)

# (revision the table exists at, revision before it, table, statements that put one row in it with its parents)
_V1 = ("0001_phase0", "base")
_CASES = [
    (*_V1, "accounts", [_ACCOUNT_V1]),
    (*_V1, "transactions", [_ACCOUNT_V1, _TRANSACTION_V1]),
    (*_V1, "rules", [_RULE]),
    (*_V1, "rulings", [_ACCOUNT_V1, _TRANSACTION_V1, _RULING]),
    (*_V1, "categories", [_CATEGORY]),
    ("0002_exclude_inputs", "0001_phase0", "owners", [_OWNER]),
    ("0003_classify_inputs", "0002_exclude_inputs", "people", [
        "insert into people (id, display, opening_balance) values ('p1', 'P', 0)"]),
    ("0004_cycle_fx_inputs", "0003_classify_inputs", "fx_rates", [_FX_RATE]),
    ("0006_plan_lines", "0005_month_summaries", "plan_lines", [_CATEGORY, _PLAN_LINE]),
]


def _step(url, verb, revision):
    config = Config(str(db._ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url)
    getattr(command, verb)(config, revision)


@pytest.mark.parametrize(("revision", "previous", "table", "statements"), _CASES, ids=[c[2] for c in _CASES])
def test_downgrade_refuses_while_table_holds_rows(db_url, conn, revision, previous, table, statements):
    try:
        _step(db_url, "downgrade", revision)
        for statement in statements:
            conn.execute(statement)
        with pytest.raises(RuntimeError, match=f"1 row\\(s\\) in {table}"):
            _step(db_url, "downgrade", previous)
        assert conn.execute("select version_num from alembic_version").fetchone()["version_num"] == revision
        assert conn.execute(f"select count(*) as n from {table}").fetchone()["n"] == 1
    finally:
        db.migrate(db_url)
