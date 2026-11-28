"""validate the constraints 0007 added not valid, then make ledger_entries.subcategory not null

Revision ID: 0008_validate_constraints
Revises: 0007_harden_schema
"""

from alembic import op

revision = "0008_validate_constraints"
down_revision = "0007_harden_schema"
branch_labels = None
depends_on = None

_LOCK = "set local lock_timeout = '5s'"
_SHAPED = ("ledger_entries", "month_summaries", "plan_lines")

# Same order as 0007's tables: the checks, then the foreign keys.
_VALIDATE = [
    ("ledger_entries", "ledger_entries_subcategory_not_null"),
    ("ledger_entries", "ledger_entries_sign_check"),
    ("fx_rates", "fx_rates_rate_check"),
    ("ledger_entries", "ledger_entries_rate_check"),
    ("ledger_entries", "ledger_entries_rate_kind_check"),
    *[(t, f"{t}_currency_check") for t in _SHAPED],
    *[(t, f"{t}_budget_month_check") for t in _SHAPED],
    ("ledger_entries", "ledger_entries_transaction_id_fkey"),
    ("ledger_entries", "ledger_entries_account_id_fkey"),
    ("ledger_entries", "ledger_entries_category_fkey"),
    ("plan_lines", "plan_lines_category_fkey"),
]


def upgrade() -> None:
    op.execute(_LOCK)
    for table, name in _VALIDATE:
        op.execute(f"alter table {table} validate constraint {name}")
    # Postgres 12+ skips the table scan: the validated check already proves it.
    op.execute("alter table ledger_entries alter column subcategory set not null")
    op.execute("alter table ledger_entries drop constraint ledger_entries_subcategory_not_null")


def downgrade() -> None:
    # A validated constraint cannot be un-validated; 0007's downgrade drops them all anyway.
    op.execute(_LOCK)
    op.execute("alter table ledger_entries alter column subcategory drop not null")
    op.execute(
        "alter table ledger_entries add constraint ledger_entries_subcategory_not_null"
        " check (subcategory is not null) not valid"
    )
