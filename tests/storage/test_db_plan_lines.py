from decimal import Decimal

from moneyflow.core.model import PlanLine
from moneyflow.storage import db


def test_load_plan_lines_empty(conn):
    assert db.load_plan_lines(conn) == ()


def test_load_plan_lines_ordered_by_id(conn):
    db.replace_imported(
        conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"),
        people=(), fx_rates=(),
        plan_lines=(
            PlanLine("b", "2026-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
            PlanLine("a", "2026-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        ),
    )
    assert db.load_plan_lines(conn) == (
        PlanLine("a", "2026-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        PlanLine("b", "2026-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
    )
