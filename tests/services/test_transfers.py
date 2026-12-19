"""MF-36/T2 spec section 5, Write: record and undo on a real store; AC2, AC3, AC4 numbers. Mock data only.

Seed: January 2026 cycle from 5 January (income account "inc"), cash account "cash" from 1 January holding 1000.00,
Alice owing 500.00 (opening), Bob owing 0.00, a bank card "acc1". Today is 2026-01-31.
"""

import dataclasses
import re
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.kinds import debt
from moneyflow.core.model import BuildRefused, Transfer
from moneyflow.core.transfers import expand
from moneyflow.services import queries, transfers
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import TODAY, account, attribute_ruling, debt_account, owner, tx

NOW = datetime(2026, 1, 20, 14, 30)
D = Decimal


def seed(conn, *, alice="500.00", cash_currency="UAH", build=True):
    cash = dataclasses.replace(
        account("cash", currency=cash_currency, kind="cash", cash_from=date(2026, 1, 1)), cash_opening=D("1000.00"))
    salary = tx("salary", account_id="inc", direction="income", amount="500.00", day=5, hour=9)
    store.replace_imported(
        conn, owners=(owner(),),
        accounts=(account("acc1"), account("inc", role="income"), cash, debt_account("alice", "Alice", alice),
                  debt_account("bob", "Bob", "0.00")),
        transactions=(salary,), rules=(),
        rulings=(dataclasses.replace(attribute_ruling("salary", "2026-01"), created_by="import"),),
        categories=("Debts", "Food"), fx_rates=(), category_colours={})
    if build:
        rebuild(conn, today=TODAY)


def record(conn, frm, to, amount, *, day=20, note="note"):
    return transfers.record(
        conn, date=date(2026, 1, day), from_account=frm, to_account=to, amount=D(amount), note=note, today=TODAY,
        now=datetime(2026, 1, day, 14, 30))


def numbers(conn, person="alice"):
    """(person's balance, cash in hand today, the person's Debts line in the 2026-01 cycle)."""
    balance = debt.balances(expand(store.load_inputs(conn, today=TODAY)))[person]
    cash = queries.month_summary(conn, None, today=TODAY).cash_in_hand
    line = sum((e.amount for e in store.load_ledger(conn)
                if (e.category, e.subcategory, e.budget_month, e.status) == ("Debts", person.title(), "2026-01", "kept")),
               D(0))
    return balance, cash, line


def stored(conn):
    return store.load_inputs(conn, today=TODAY).transfers


@pytest.fixture
def seeded(store_conn):
    seed(store_conn)
    return store_conn


# ---------------------------------------------------------------- record


def test_record_returns_and_stores_the_transfer(seeded):
    t = record(seeded, "alice", "cash", "200.00", note="back")
    assert re.fullmatch(r"[0-9a-f]{32}", t.id)
    assert t == Transfer(
        id=t.id, date=date(2026, 1, 20), time=datetime(2026, 1, 20, 14, 30), from_account="alice", to_account="cash",
        amount=D("200.00"), currency="UAH", note="back", created_at=NOW)
    assert stored(seeded) == (t,)


def test_record_time_is_the_date_with_the_time_of_day_of_now(seeded):
    t = record(seeded, "alice", "cash", "10.00", day=12)
    assert t.time == datetime(2026, 1, 12, 14, 30)  # a past-dated transfer sorts on its own day
    assert t.created_at == datetime(2026, 1, 12, 14, 30)


def test_record_adds_the_ledger_row_transfer_id(seeded):
    t = record(seeded, "alice", "cash", "200.00")
    row = next(e for e in store.load_ledger(seeded) if e.transaction_id == f"transfer:{t.id}")
    assert (row.status, row.category, row.subcategory, row.direction) == ("kept", "Debts", "Alice", "reimbursement")


def test_ac2_a_repayment_moves_balance_cash_and_the_debts_line_by_exactly_the_amount(seeded):
    before = numbers(seeded)
    assert before == (D("500.00"), D("1000.00"), D(0))
    record(seeded, "alice", "cash", "200.00")
    assert numbers(seeded) == (D("300.00"), D("1200.00"), D("200.00"))


def test_ac2_undo_restores_the_three_numbers_and_the_ledger(seeded):
    before, ledger = numbers(seeded), store.load_ledger(seeded)
    t = record(seeded, "alice", "cash", "200.00")
    transfers.undo(seeded, t.id, today=TODAY)
    assert numbers(seeded) == before
    assert store.load_ledger(seeded) == ledger
    assert stored(seeded) == ()


def test_ac3_a_loan_moves_the_three_numbers_the_other_way(seeded):
    record(seeded, "cash", "alice", "100.00")
    assert numbers(seeded) == (D("600.00"), D("900.00"), D("-100.00"))


def test_ac3_undo_of_a_loan_restores_the_three_numbers(seeded):
    before = numbers(seeded)
    t = record(seeded, "cash", "alice", "100.00")
    transfers.undo(seeded, t.id, today=TODAY)
    assert numbers(seeded) == before


def test_two_people_do_not_move_each_others_numbers(seeded):
    record(seeded, "cash", "bob", "40.00")
    assert numbers(seeded, "alice") == (D("500.00"), D("960.00"), D(0))
    assert numbers(seeded, "bob") == (D("40.00"), D("960.00"), D("-40.00"))


# ---------------------------------------------------------------- undo


def test_undo_of_an_unknown_id_is_no_such_transfer(seeded):
    with pytest.raises(transfers.NoSuchTransfer):
        transfers.undo(seeded, "nope", today=TODAY)


def test_undo_of_a_loan_a_later_repayment_needs_is_refused_and_nothing_moves(store_conn):
    seed(store_conn, alice="0.00")
    lent = record(store_conn, "cash", "alice", "100.00", day=10)
    record(store_conn, "alice", "cash", "100.00", day=20)
    before, ledger, rows = numbers(store_conn), store.load_ledger(store_conn), stored(store_conn)
    with pytest.raises(BuildRefused) as refusal:
        transfers.undo(store_conn, lent.id, today=TODAY)
    assert "repaid 100.00 is more than Alice owes (0.00 before this row)" in str(refusal.value)
    assert (numbers(store_conn), store.load_ledger(store_conn), stored(store_conn)) == (before, ledger, rows)


def test_undo_of_a_repayment_is_allowed_after_a_later_loan(store_conn):
    seed(store_conn, alice="0.00")
    record(store_conn, "cash", "alice", "100.00", day=10)
    repaid = record(store_conn, "alice", "cash", "100.00", day=20)
    transfers.undo(store_conn, repaid.id, today=TODAY)
    assert numbers(store_conn)[0] == D("100.00")


# ---------------------------------------------------------------- refusals write nothing


def _refused_writes_nothing(conn, message, *args, **kw):
    before, ledger = stored(conn), store.load_ledger(conn)
    with pytest.raises(BuildRefused) as refusal:
        record(conn, *args, **kw)
    assert message in str(refusal.value)
    assert (stored(conn), store.load_ledger(conn)) == (before, ledger)


def test_a_repayment_above_the_balance_is_refused_naming_the_person_and_the_balance(seeded):
    _refused_writes_nothing(seeded, "repaid 600.00 is more than Alice owes (500.00 before this row)", "alice", "cash", "600.00")


def test_a_repayment_above_the_balance_that_a_loan_first_raised_is_allowed_up_to_the_new_balance(seeded):
    record(seeded, "cash", "alice", "100.00", day=10)
    record(seeded, "alice", "cash", "600.00", day=20)
    assert numbers(seeded)[0] == D("0.00")


@pytest.mark.parametrize("frm,to,kinds", [("acc1", "alice", "bank -> debt"), ("alice", "acc1", "debt -> bank"),
                                          ("cash", "acc1", "cash -> bank"), ("acc1", "cash", "bank -> cash"),
                                          ("alice", "bob", "debt -> debt")])
def test_a_pair_other_than_cash_and_debt_is_refused_and_nothing_is_written(seeded, frm, to, kinds):
    _refused_writes_nothing(seeded, f"only cash <-> debt is supported ({kinds})", frm, to, "10.00")


def test_a_non_uah_cash_account_is_refused_and_nothing_is_written(store_conn):
    seed(store_conn, cash_currency="USD", build=False)
    with pytest.raises(BuildRefused) as refusal:
        record(store_conn, "alice", "cash", "10.00")
    assert "debts are UAH only" in str(refusal.value)
    assert stored(store_conn) == ()


def test_a_transfer_dated_before_the_cash_account_starts_is_refused_and_nothing_is_written(seeded):
    before = stored(seeded)
    with pytest.raises(BuildRefused) as refusal:
        transfers.record(
            seeded, date=date(2025, 12, 31), from_account="alice", to_account="cash", amount=D("10.00"), note=None,
            today=TODAY, now=NOW)
    assert "is before the cash account starts (2026-01-01)" in str(refusal.value)
    assert stored(seeded) == before
