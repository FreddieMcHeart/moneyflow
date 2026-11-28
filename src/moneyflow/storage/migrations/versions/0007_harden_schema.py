"""harden the schema: checks and foreign keys (not valid), indexes, created_at, empty subcategory

Revision ID: 0007_harden_schema
Revises: 0006_plan_lines
"""

from alembic import op

revision = "0007_harden_schema"
down_revision = "0006_plan_lines"
branch_labels = None
depends_on = None

_LOCK = "set local lock_timeout = '5s'"
_MONTH = "'^[0-9]{4}-(0[1-9]|1[0-2])$'"
_SIGN = "(direction = 'expense' and amount <= 0) or (direction in ('income', 'reimbursement') and amount >= 0)"
_SHAPED = ("ledger_entries", "month_summaries", "plan_lines")

# (table, name, expression): every check is added not valid here and validated by 0008.
_CHECKS = [
    ("ledger_entries", "ledger_entries_subcategory_not_null", "subcategory is not null"),
    ("ledger_entries", "ledger_entries_sign_check", _SIGN),
    ("fx_rates", "fx_rates_rate_check", "rate > 0"),
    ("ledger_entries", "ledger_entries_rate_check", "rate > 0"),
    ("ledger_entries", "ledger_entries_rate_kind_check", "rate_kind in ('sell', 'official')"),
    *[(t, f"{t}_currency_check", "currency ~ '^[A-Z]{3}$'") for t in _SHAPED],
    *[(t, f"{t}_budget_month_check", f"budget_month ~ {_MONTH}") for t in _SHAPED],
]

# (table, name, column, references, suffix)
_FKS = [
    ("ledger_entries", "ledger_entries_transaction_id_fkey", "transaction_id", "transactions (id)", ""),
    ("ledger_entries", "ledger_entries_account_id_fkey", "account_id", "accounts (id)", ""),
    ("ledger_entries", "ledger_entries_category_fkey", "category", "categories (name)", ""),
    ("plan_lines", "plan_lines_category_fkey", "category", "categories (name)", " deferrable initially deferred"),
]

_INDEXES = [
    ("accounts_owner_idx", "accounts", "owner"),
    ("transactions_account_id_idx", "transactions", "account_id"),
    ("rulings_transaction_id_idx", "rulings", "transaction_id"),
    ("ledger_entries_account_id_idx", "ledger_entries", "account_id"),
    ("ledger_entries_category_idx", "ledger_entries", "category"),
    ("plan_lines_category_idx", "plan_lines", "category"),
]


def upgrade() -> None:
    op.execute(_LOCK)
    op.execute("update ledger_entries set subcategory = '' where subcategory is null")
    op.execute("alter table ledger_entries alter column subcategory set default ''")
    for table, name, expression in _CHECKS:
        op.execute(f"alter table {table} add constraint {name} check ({expression}) not valid")
    for table, name, column, references, suffix in _FKS:
        op.execute(
            f"alter table {table} add constraint {name} foreign key ({column}) references {references}{suffix} not valid"
        )
    for table in ("rules", "rulings"):
        op.execute(f"alter table {table} add column created_at timestamptz not null default now()")
    for name, table, column in _INDEXES:
        op.execute(f"create index {name} on {table} ({column})")


def downgrade() -> None:
    # created_at is written by the database itself, not an operator input, so nothing refuses here.
    op.execute(_LOCK)
    for name, _table, _column in _INDEXES:
        op.execute(f"drop index {name}")
    for table in ("rules", "rulings"):
        op.execute(f"alter table {table} drop column created_at")
    for table, name, _column, _references, _suffix in _FKS:
        op.execute(f"alter table {table} drop constraint {name}")
    for table, name, _expression in _CHECKS:
        # 0008 already dropped the subcategory check
        op.execute(f"alter table {table} drop constraint if exists {name}")
    op.execute("alter table ledger_entries alter column subcategory drop default")
