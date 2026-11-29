"""The Python checks equal the Postgres constraints: names and value sets are read from the migrated test database."""

import re

from moneyflow.storage import mongo_checks

_QUOTED = re.compile(r"'([^']*)'::text")


def test_every_check_constraint_has_the_same_values_in_mongo_checks(conn):
    rows = conn.execute(
        "select conname, pg_get_constraintdef(oid) as definition from pg_constraint"
        " where contype = 'c' and conrelid in ('ledger_entries'::regclass, 'month_summaries'::regclass)"
    ).fetchall()
    assert {r["conname"] for r in rows} == mongo_checks.CHECKS
    for row in rows:
        name, quoted = row["conname"], _QUOTED.findall(row["definition"])
        if name in mongo_checks.CHECK_VALUES:
            assert set(quoted) == mongo_checks.CHECK_VALUES[name], name
        elif name in mongo_checks.CHECK_PATTERNS:
            assert quoted == [mongo_checks.CHECK_PATTERNS[name]], name
        else:
            assert quoted == [], name  # rate_check: a bare comparison, nothing quoted
