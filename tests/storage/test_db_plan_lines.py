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


# ---------------------------------------------------------------- set_plan_amount (MF-19/T1, spec 5 and 6)


def _seed_plan(store_conn, *lines):
    store.replace_imported(
        store_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"),
        people=(), fx_rates=(), plan_lines=lines, category_colours={},
    )


def test_set_plan_amount_updates_the_line_keeping_its_id_and_handed_over_and_marks_it_app(store_conn):
    _seed_plan(store_conn, PlanLine("2099-01|Food|Cafe|UAH", "2099-01", "Food", "Cafe", "UAH", Decimal("100.00"), "template", True))
    stored = store.set_plan_amount(store_conn, "2099-01", "Food", "Cafe", "UAH", Decimal("250.50"))
    expected = PlanLine("2099-01|Food|Cafe|UAH", "2099-01", "Food", "Cafe", "UAH", Decimal("250.50"), "app", True)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_keeps_a_custom_id_on_update(store_conn):
    _seed_plan(store_conn, PlanLine("page-7", "2099-01", "Food", "Cafe", "UAH", Decimal("100.00"), None, False))
    stored = store.set_plan_amount(store_conn, "2099-01", "Food", "Cafe", "UAH", Decimal("0.00"))
    expected = PlanLine("page-7", "2099-01", "Food", "Cafe", "UAH", Decimal("0.00"), "app", False)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_inserts_a_missing_line_with_the_import_id_form_source_app_and_not_handed_over(store_conn):
    _seed_plan(store_conn)
    stored = store.set_plan_amount(store_conn, "2099-02", "Food", "Cafe", "USD", Decimal("12.00"))
    expected = PlanLine("2099-02|Food|Cafe|USD", "2099-02", "Food", "Cafe", "USD", Decimal("12.00"), "app", False)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_inserts_a_line_with_no_subcategory_as_an_empty_string(store_conn):
    _seed_plan(store_conn)
    stored = store.set_plan_amount(store_conn, "2099-02", "Rent", "", "UAH", Decimal("800.00"))
    expected = PlanLine("2099-02|Rent||UAH", "2099-02", "Rent", "", "UAH", Decimal("800.00"), "app", False)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_touches_only_the_line_of_its_own_key(store_conn):
    uah = PlanLine("a", "2099-01", "Food", "Cafe", "UAH", Decimal("100.00"), "template", True)
    usd = PlanLine("b", "2099-01", "Food", "Cafe", "USD", Decimal("5.00"), "template", True)
    other_month = PlanLine("c", "2099-02", "Food", "Cafe", "UAH", Decimal("100.00"), "template", True)
    _seed_plan(store_conn, uah, usd, other_month)
    store.set_plan_amount(store_conn, "2099-01", "Food", "Cafe", "UAH", Decimal("1.00"))
    assert store.load_plan_lines(store_conn) == (
        PlanLine("a", "2099-01", "Food", "Cafe", "UAH", Decimal("1.00"), "app", True), usd, other_month)


def test_replace_imported_without_plan_lines_leaves_an_app_saved_line_unchanged_GUARD(store_conn):
    """Guard test, not red: the stub writes nothing, so this passes on it. It pins spec 5 on both backends."""
    saved = PlanLine("2099-01|Food|Cafe|UAH", "2099-01", "Food", "Cafe", "UAH", Decimal("250.50"), "app", False)
    _seed_plan(store_conn, saved)
    store.replace_imported(
        store_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"),
        people=(), fx_rates=(), plan_lines=None, category_colours={},
    )
    assert store.load_plan_lines(store_conn) == (saved,)
