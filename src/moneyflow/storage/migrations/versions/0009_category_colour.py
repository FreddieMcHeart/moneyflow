"""categories.colour: an optional lower-case #rrggbb colour per category

Revision ID: 0009_category_colour
Revises: 0008_validate_constraints
"""

from alembic import op

revision = "0009_category_colour"
down_revision = "0008_validate_constraints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "alter table categories add column colour text null"
        " constraint categories_colour_check check (colour ~ '^#[0-9a-f]{6}$')"
    )


def downgrade() -> None:
    op.execute("alter table categories drop column colour")
