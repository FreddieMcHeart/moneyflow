from decimal import Decimal

from moneyflow.core.model import PlanLine
from moneyflow.storage import db, store


def test_load_plan_lines_empty(conn):
    assert db.load_plan_lines(conn) == ()


def test_load_plan_lines_ordered_by_id(conn):
    db.replace_imported(
        conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"),
        people=(), fx_rates=(),
        plan_lines=(
            PlanLine("b", "2026-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
            PlanLine("a", "2026-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        ), category_colours={},
    )
    assert db.load_plan_lines(conn) == (
        PlanLine("a", "2026-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        PlanLine("b", "2026-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
    )


def test_store_load_plan_lines_empty(store_conn):
    assert store.load_plan_lines(store_conn) == ()


def test_store_load_plan_lines_ordered_by_id_on_both_backends(store_conn):
    store.replace_imported(
        store_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"),
        people=(), fx_rates=(),
        plan_lines=(
            PlanLine("b", "2099-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
            PlanLine("a", "2099-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        ), category_colours={},
    )
    assert store.load_plan_lines(store_conn) == (
        PlanLine("a", "2099-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        PlanLine("b", "2099-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
    )
