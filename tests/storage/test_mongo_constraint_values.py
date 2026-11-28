"""The Python checks equal the Postgres constraints: names and value sets are read from the migrated test database."""

import re

from moneyflow.storage import mongo_checks

_QUOTED = re.compile(r"'([^']*)'::text")


def test_every_check_constraint_has_the_same_values_in_mongo_checks(conn):
    rows = conn.execute(
        "select conname, pg_get_constraintdef(oid) as definition from pg_constraint"
        " where contype = 'c' and conrelid in ('ledger_entries'::regclass, 'month_summaries'::regclass)"
    ).fetchall()
    assert {r["conname"] for r in rows} == {n for n in mongo_checks.CHECKS if n.startswith(("ledger_entries", "month_summaries"))}
    for row in rows:
        name, quoted = row["conname"], _QUOTED.findall(row["definition"])
        if name in mongo_checks.CHECK_VALUES:
            assert set(quoted) == mongo_checks.CHECK_VALUES[name], name
        elif name in mongo_checks.CHECK_PATTERNS:
            assert quoted == [mongo_checks.CHECK_PATTERNS[name]], name
        else:
            assert quoted == [], name  # rate_check: a bare comparison, nothing quoted


_INPUT_TABLES = "'owners'::regclass, 'accounts'::regclass, 'transactions'::regclass, 'rules'::regclass, 'rulings'::regclass, 'categories'::regclass, 'people'::regclass, 'fx_rates'::regclass, 'plan_lines'::regclass"


def test_every_input_check_constraint_has_the_same_values_in_mongo_checks(conn):
    rows = conn.execute(
        "select conname, pg_get_constraintdef(oid) as definition from pg_constraint"
        f" where contype = 'c' and conrelid in ({_INPUT_TABLES})"
    ).fetchall()
    known = set(mongo_checks.CHECK_VALUES) | set(mongo_checks.CHECK_PATTERNS) | mongo_checks.BARE_CHECKS
    assert {r["conname"] for r in rows} == {n for n in known if not n.startswith(("ledger_entries", "month_summaries"))}
    for row in rows:
        name, quoted = row["conname"], _QUOTED.findall(row["definition"])
        if name in mongo_checks.CHECK_VALUES:
            assert set(quoted) == mongo_checks.CHECK_VALUES[name], name
        elif name in mongo_checks.CHECK_PATTERNS:
            assert quoted == [mongo_checks.CHECK_PATTERNS[name]], name
        else:
            assert quoted == [], name


def test_every_foreign_key_and_unique_name_exists_in_postgres(conn):
    fks = {r["conname"] for r in conn.execute("select conname from pg_constraint where contype = 'f'").fetchall()}
    assert fks == mongo_checks.FOREIGN_KEYS
    indexes = {r["indexname"] for r in conn.execute("select indexname from pg_indexes where indexdef like 'CREATE UNIQUE%'").fetchall()}
    assert mongo_checks.UNIQUE_KEYS <= indexes
    pkeys = {r["conname"] for r in conn.execute("select conname from pg_constraint where contype = 'p'").fetchall()}
    assert {f"{t}_pkey" for t in mongo_checks.INPUT_COLLECTIONS} <= pkeys
