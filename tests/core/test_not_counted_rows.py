"""The "Not counted" list of the Transactions page (MF-48/T1, spec section 3). Mock data only."""

from datetime import date
from decimal import Decimal as D

from moneyflow.core import screens
from moneyflow.core.reports import CycleDays
from tests.core.test_screens import entry, usd

NAMES = {"acc1": "Main card"}
CYCLE = CycleDays("2026-01", date(2026, 1, 5), date(2026, 2, 4), False, 31, 0)


def marked(tid="t1", *, row=None, description="shop", comment="", note="mine", category=None, **fields):
    row = row or entry(tid, status="excluded", category=None, **fields)
    return screens.MarkedRow(entry=row, description=description, comment=comment, note=note, category=category)


def listed(rows, view="ALL", category=None, text=None, cycle=CYCLE):
    return screens.not_counted_rows(rows, cycle, view, category, text, account_names=NAMES)


def ids(rows, **kwargs):
    return [r.transaction_id for r in listed(rows, **kwargs)]


def test_the_first_and_last_day_of_the_cycle_are_in_and_their_neighbours_are_out():
    rows = (
        marked("before", day=4), marked("first", day=5), marked("last", day=4, month="2026-02"),
        marked("after", day=5, month="2026-02"),
    )
    assert ids(rows) == ["last", "first"]


def test_the_open_cycle_has_no_last_day():
    cycle = CycleDays("2026-01", date(2026, 1, 5), None, True, 31, 10)
    rows = (marked("before", day=4), marked("late", day=28, month="2026-03"))
    assert ids(rows, cycle=cycle) == ["late"]


def test_each_currency_view_shows_its_own_rows_and_all_shows_both():
    rows = (marked("hryvnia", day=7), marked(row=usd("dollar", "-10.00", "-410.00", day=6, status="excluded")))
    assert ids(rows, view="UAH") == ["hryvnia"]
    assert ids(rows, view="USD") == ["dollar"]
    assert ids(rows, view="ALL") == ["hryvnia", "dollar"]


def test_the_category_filter_uses_the_stored_category_and_leaves_out_a_row_with_none():
    rows = (marked("food", category="Food"), marked("rent", category="Rent"), marked("none"))
    assert ids(rows, category="Food") == ["food"]
    assert ids(rows) == ["food", "none", "rent"]


def test_the_text_filter_looks_in_the_description_and_the_comment_whatever_the_case():
    rows = (
        marked("d", description="Coffee Shop"), marked("c", description="Taxi", comment="for COFFEE"),
        marked("o", description="Rent"),
    )
    assert ids(rows, text="coffee") == ["c", "d"]
    assert ids(rows, text="SHOP") == ["d"]


def test_rows_are_newest_first_then_by_id_then_part():
    rows = (marked("b", day=8), marked("old", day=6), marked("new", day=9), marked("a", day=8))
    assert ids(rows) == ["new", "a", "b", "old"]


def test_a_row_carries_the_signed_amount_in_its_own_currency_and_the_note():
    row = usd("dollar", "-10.00", "-410.00", day=6, status="excluded", category=None)
    assert listed((marked(row=row, description="Online", note="a present"),)) == (screens.NotCountedRow(
        transaction_id="dollar", date=date(2026, 1, 6), description="Online", account="Main card",
        amount=D("-10.00"), currency="USD", note="a present"),)


def test_the_page_carries_the_rows_it_is_given():
    row = screens.NotCountedRow("t1", date(2026, 1, 6), "shop", "Main card", D("-1.00"), "UAH", "mine")
    page = screens.transactions_screen(
        (), "2026-01", "ALL", None, None, account_names=NAMES, not_counted=(row,), income_accounts=frozenset())
    assert page.not_counted == (row,)
