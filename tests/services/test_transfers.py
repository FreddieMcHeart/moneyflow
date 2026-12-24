"""MF-36/T2 spec section 5, Write: record and undo on a real store; AC2, AC3, AC4 numbers. Mock data only.

Seed: January 2026 cycle from 5 January (income account "inc"), cash account "cash" from 1 January holding 1000.00,
Alice owing 500.00 (opening), Bob owing 0.00, a bank card "acc1". Today is 2026-01-31.
"""

import dataclasses
import re
from datetime import date, datetime
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.core.kinds import debt
from moneyflow.core.kinds.investment import position
from moneyflow.core.model import BalanceRate, BankBalance, BuildRefused, Transfer
from moneyflow.core.transfers import expand
from moneyflow.services import cash_edits, category_edit, not_counted, queries, transfers
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import TODAY, account, attribute_ruling, debt_account, investment_account, owner, ruling, tx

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
    _refused_writes_nothing(seeded, f"only cash <-> debt and cash <-> investment are supported ({kinds})", frm, to, "10.00")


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


# ---------------------------------------------------------------- MF-40/T2: cash <-> investment

LOOK_ALIKE = "Fund already has this movement: 2 500.00 on 2026-01-15, Black card. Nothing was recorded"


def bank(tid, amount, day, *, sub="Fund", category="Investments"):
    """A bank row on the card; `category=None` leaves it unresolved."""
    money = D(amount)
    row = tx(tid, direction="expense" if money < 0 else "income", amount=str(abs(money)), day=day)
    return row, category, sub


def seed_inv(conn, *rows, opening="0.00"):
    """The MF-36 seed's cash and salary, plus two investment accounts and bank rows on "Black card".

    Callable again on the same store: that is "the bank row is imported after the transfer".
    """
    cash = dataclasses.replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=D("1000.00"))
    salary = tx("salary", account_id="inc", direction="income", amount="500.00", day=5, hour=9)
    ruled = [dataclasses.replace(ruling(f"override:{t.id}", t.id, category, sub), created_by="import")
             for t, category, sub in rows if category is not None]
    store.replace_imported(
        conn, owners=(owner(),),
        accounts=(dataclasses.replace(account("acc1"), name="Black card"), account("inc", role="income"), cash,
                  investment_account("fund", "Fund", opening), investment_account("bonds", "Bonds"),
                  debt_account("alice", "Alice", "500.00")),
        transactions=(salary, *(t for t, _, _ in rows)), rules=(),
        rulings=(dataclasses.replace(attribute_ruling("salary", "2026-01"), created_by="import"), *ruled),
        categories=("Debts", "Food", "Investments"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)


def record_ok(conn, frm, to, amount, **kw):
    try:
        return record(conn, frm, to, amount, **kw)
    except BuildRefused as exc:
        raise AssertionError(f"refused: {exc}") from exc


def inv_position(conn):
    fund = next(a for a in store.load_inputs(conn, today=TODAY).accounts if a.id == "fund")
    return position(fund, store.load_ledger(conn))


def inv_numbers(conn):
    """(cash in hand, the Investments / Fund line of the 2026-01 cycle, the Fund balance)."""
    cash = queries.month_summary(conn, None, today=TODAY).cash_in_hand
    line = sum((e.amount for e in store.load_ledger(conn)
                if (e.category, e.subcategory, e.budget_month, e.status) == ("Investments", "Fund", "2026-01", "kept")),
               D(0))
    return cash, line, inv_position(conn).balance


def chip(conn, transfer_id):
    return next(r for r in transfers.listing(conn, today=TODAY) if r["id"] == transfer_id)["same_as_bank_row"]


def _refused_with(conn, text, *args, **kw):
    before, ledger = stored(conn), store.load_ledger(conn)
    with pytest.raises(BuildRefused) as refusal:
        record(conn, *args, **kw)
    assert str(refusal.value) == text
    assert (stored(conn), store.load_ledger(conn)) == (before, ledger)


def test_t2_ac3_a_contribution_moves_cash_line_and_balance_and_undo_restores_them(store_conn):
    seed_inv(store_conn)
    before, ledger = inv_numbers(store_conn), store.load_ledger(store_conn)
    assert before == (D("1000.00"), D(0), D(0))
    t = record_ok(store_conn, "cash", "fund", "200.00")
    assert inv_numbers(store_conn) == (D("800.00"), D("-200.00"), D("200.00"))
    transfers.undo(store_conn, t.id, today=TODAY)
    assert inv_numbers(store_conn) == before
    assert store.load_ledger(store_conn) == ledger
    assert stored(store_conn) == ()


def test_t2_ac3_a_withdrawal_moves_the_three_numbers_the_other_way_and_undo_restores_them(store_conn):
    seed_inv(store_conn, opening="300.00")
    before = inv_numbers(store_conn)
    t = record_ok(store_conn, "fund", "cash", "200.00")
    assert inv_numbers(store_conn) == (D("1200.00"), D("200.00"), D("100.00"))
    transfers.undo(store_conn, t.id, today=TODAY)
    assert inv_numbers(store_conn) == before


@pytest.mark.parametrize("frm,to,row_amount", [("cash", "fund", "-2500.00"), ("fund", "cash", "2500.00")])
def test_t2_ac4_a_movement_already_on_record_is_refused_and_nothing_is_written(store_conn, frm, to, row_amount):
    seed_inv(store_conn, bank("b1", row_amount, 15), opening="9000.00")
    _refused_with(store_conn, LOOK_ALIKE, frm, to, "2500.00", day=15)


@pytest.mark.parametrize("sub,category", [("Fund", None), ("Bonds", "Investments")])
def test_t2_ac4_an_unresolved_or_elsewhere_booked_row_does_not_refuse(store_conn, sub, category):
    seed_inv(store_conn, bank("b1", "-200.00", 15, sub=sub, category=category))
    record_ok(store_conn, "cash", "fund", "200.00", day=15)
    assert len(stored(store_conn)) == 1


def test_t2_ac4_an_earlier_transfer_does_not_refuse_the_same_movement(store_conn):
    seed_inv(store_conn)
    record_ok(store_conn, "cash", "fund", "200.00", day=15)
    record_ok(store_conn, "cash", "fund", "200.00", day=15)
    assert inv_numbers(store_conn)[2] == D("400.00")


@pytest.mark.parametrize("row_day,shown", [(15, date(2026, 1, 15)), (14, date(2026, 1, 14)), (16, date(2026, 1, 16))])
def test_t2_ac4_a_bank_row_imported_later_within_a_day_sets_the_chip(store_conn, row_day, shown):
    seed_inv(store_conn)
    t = record_ok(store_conn, "cash", "fund", "200.00", day=15)
    seed_inv(store_conn, bank("b1", "-200.00", row_day))
    assert chip(store_conn, t.id) == shown


@pytest.mark.parametrize("row_day", [13, 17])
def test_t2_ac4_a_bank_row_two_days_away_sets_no_chip(store_conn, row_day):
    seed_inv(store_conn)
    t = record_ok(store_conn, "cash", "fund", "200.00", day=15)
    seed_inv(store_conn, bank("b1", "-200.00", row_day))
    assert chip(store_conn, t.id) is None


def test_t2_ac4_a_transfer_accepted_with_a_near_date_has_the_chip_at_once(store_conn):
    seed_inv(store_conn, bank("b1", "-200.00", 14))
    t = record_ok(store_conn, "cash", "fund", "200.00", day=15)
    assert chip(store_conn, t.id) == date(2026, 1, 14)


def test_t2_ac4_the_same_day_is_shown_before_the_earlier_day(store_conn):
    seed_inv(store_conn)
    t = record_ok(store_conn, "cash", "fund", "200.00", day=15)
    seed_inv(store_conn, bank("b0", "-200.00", 14), bank("b1", "-200.00", 15), bank("b2", "-200.00", 16))
    assert chip(store_conn, t.id) == date(2026, 1, 15)


def test_t2_ac4_the_earlier_day_is_shown_before_the_later_day(store_conn):
    seed_inv(store_conn)
    t = record_ok(store_conn, "cash", "fund", "200.00", day=15)
    seed_inv(store_conn, bank("b2", "-200.00", 16), bank("b0", "-200.00", 14))
    assert chip(store_conn, t.id) == date(2026, 1, 14)


def test_t2_ac5_taking_out_more_than_the_balance_is_refused_and_nothing_is_written(store_conn):
    seed_inv(store_conn, opening="1100.00")
    _refused_with(store_conn, "Fund holds 1 100.00, can't take out 1 600.00. Nothing was recorded",
                  "fund", "cash", "1600.00")


def test_t2_ac5_one_cent_over_the_balance_is_refused(store_conn):
    seed_inv(store_conn, opening="100.00")
    _refused_with(store_conn, "Fund holds 100.00, can't take out 100.01. Nothing was recorded", "fund", "cash", "100.01")


def test_t2_ac5_taking_out_exactly_the_balance_is_allowed(store_conn):
    seed_inv(store_conn, bank("b1", "-200.00", 10), opening="100.00")
    record_ok(store_conn, "fund", "cash", "300.00")
    assert (inv_position(store_conn).balance, inv_position(store_conn).over_withdrawn) == (D(0), D(0))


def test_t2_ac5_the_balance_is_over_the_whole_ledger_whatever_the_transfer_date(store_conn):
    seed_inv(store_conn, bank("b1", "-200.00", 25))
    record_ok(store_conn, "fund", "cash", "200.00", day=10)
    assert inv_position(store_conn).balance == D(0)


def test_t2_ac5_undoing_a_contribution_is_allowed_when_it_leaves_the_balance_below_zero(store_conn):
    seed_inv(store_conn)
    put_in = record_ok(store_conn, "cash", "fund", "200.00", day=10)
    record_ok(store_conn, "fund", "cash", "200.00", day=20)
    transfers.undo(store_conn, put_in.id, today=TODAY)
    assert inv_position(store_conn).over_withdrawn == D("200.00")


def test_t2_the_look_alike_text_wins_when_both_refusals_apply(store_conn):
    seed_inv(store_conn, bank("b1", "2500.00", 15))
    _refused_with(store_conn, LOOK_ALIKE, "fund", "cash", "2500.00", day=15)


def test_t2_a_debt_transfer_has_no_chip(store_conn):
    seed_inv(store_conn)
    t = record_ok(store_conn, "alice", "cash", "200.00", day=15)
    seed_inv(store_conn, bank("b1", "200.00", 15))
    assert chip(store_conn, t.id) is None


# ---------------------------------------------------------------- MF-39/T2: balances and the total


_READ = datetime(2026, 1, 30, 18, 5)


def _balance_seed(conn):
    cash = dataclasses.replace(
        account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=D("1250.00"))
    store.replace_imported(
        conn, owners=(dataclasses.replace(owner(), display="Sam"),),
        accounts=(account("card", role="income"), account("usd", currency="USD"), cash,
                  debt_account("alex", "Alex", "2200.00")),
        transactions=(tx("salary", account_id="card", direction="income", amount="500.00", day=5, hour=9),), rules=(),
        rulings=(dataclasses.replace(attribute_ruling("salary", "2026-01"), created_by="import"),),
        categories=("Debts", "Food"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)
    store.save_balances(
        conn, (BankBalance("card", D("12500.00"), "UAH", _READ, None),
               BankBalance("usd", D("985.00"), "USD", _READ, None)),
        (BalanceRate("USD", D("45.0000"), date(2026, 1, 30)),))


def _moved(conn):
    result = transfers.accounts(conn, today=TODAY)
    rows = {r["id"]: r["balance"] for r in result.get("accounts", ())}
    return rows, result.get("total", {}).get("amount")


def test_accounts_returns_every_row_and_the_total(store_conn):
    _balance_seed(store_conn)
    result = transfers.accounts(store_conn, today=TODAY)
    assert [(r["id"], r["kind"], r["owner"], r["balance"], r["balance_uah"], r["stale"])
            for r in result.get("accounts", ())] == [
        ("card", "bank", "Sam", D("12500.00"), D("12500.00"), False),
        ("usd", "bank", "Sam", D("985.00"), D("44325.00"), False),
        ("cash", "cash", "Sam", D("1250.00"), D("1250.00"), False),
        ("alex", "debt", "Sam", D("2200.00"), D("2200.00"), False),
    ]
    assert result.get("total", {}).get("amount") == D("60275.00")


def test_a_cash_to_person_transfer_moves_two_rows_and_leaves_the_total(store_conn):
    _balance_seed(store_conn)
    before_rows, before_total = _moved(store_conn)
    record(store_conn, "cash", "alex", "100.00")
    rows, total = _moved(store_conn)
    assert before_total == total == D("60275.00")
    assert {k: (before_rows.get(k), v) for k, v in rows.items() if before_rows.get(k) != v} == {
        "cash": (D("1250.00"), D("1150.00")), "alex": (D("2200.00"), D("2300.00"))}


# ---------------------------------------------------------------- MF-40/T3: investment rows on the Accounts page


def _rows(conn):
    result = transfers.accounts(conn, today=TODAY)
    return {r["id"]: r for r in result["accounts"]}, result["total"]


def _inv(opening, contributed, withdrawn, over_withdrawn):
    return {"opening": D(opening), "contributed": D(contributed), "withdrawn": D(withdrawn),
            "over_withdrawn": D(over_withdrawn)}


def test_t3_an_investment_row_has_its_balance_and_parts_and_counts_in_the_total(store_conn):
    seed_inv(store_conn, bank("b1", "-25000.00", 10), bank("b2", "12000.00", 12), opening="5000.00")
    rows, total = _rows(store_conn)
    fund = rows["fund"]
    assert (fund["balance"], fund["balance_uah"], fund.get("investment")) == (
        D("18000.00"), D("18000.00"), _inv("5000.00", "25000.00", "12000.00", "0.00"))
    assert {k["kind"]: k["amount"] for k in total["by_kind"]}.get("investment") == D("18000.00")
    assert "fund" not in total["left_out"]
    # cash 1000.00, Alice 500.00, Fund 18000.00, Bonds 0.00
    assert total["amount"] == D("19500.00")


def test_t3_taking_out_more_than_put_in_shows_zero_and_the_difference(store_conn):
    seed_inv(store_conn, bank("b1", "-1000.00", 10), bank("b2", "2250.00", 12))
    fund = _rows(store_conn)[0]["fund"]
    assert (fund["balance"], fund.get("investment")) == (D(0), _inv("0", "1000.00", "2250.00", "1250.00"))


def test_t3_cash_to_investment_moves_the_two_rows_and_leaves_the_total(store_conn):
    seed_inv(store_conn, opening="100.00")
    before_rows, before_total = _rows(store_conn)
    record_ok(store_conn, "cash", "fund", "200.00")
    rows, total = _rows(store_conn)
    assert {k: (before_rows[k]["balance"], r["balance"]) for k, r in rows.items()
            if before_rows[k]["balance"] != r["balance"]} == {
        "cash": (D("1000.00"), D("800.00")), "fund": (D("100.00"), D("300.00"))}
    assert total["amount"] == before_total["amount"]


def test_t3_bank_cash_and_debt_rows_have_a_null_investment(store_conn):
    seed_inv(store_conn)
    rows = _rows(store_conn)[0]
    assert {k: r.get("investment", "no key") for k, r in rows.items() if r["kind"] != "investment"} == {
        "acc1": None, "inc": None, "cash": None, "alice": None}


# ---------------------------------------------------------------- MF-46/T4: balances from the stored totals


def _balances(conn, today=TODAY):
    return {r["id"]: r["balance"] for r in transfers.accounts(conn, today=today)["accounts"]}


def test_accounts_gives_the_numbers_of_the_full_build(store_conn):
    seed_inv(store_conn, bank("b1", "-250.00", 10), bank("b2", "90.00", 12), opening="1000.00")
    record_ok(store_conn, "alice", "cash", "200.00", day=11)  # a debt transfer, cash in
    record_ok(store_conn, "cash", "alice", "30.00", day=12)  # cash out
    record_ok(store_conn, "cash", "fund", "40.00", day=13)
    cash_edits.record(
        store_conn, counted=D("1000.00"), expected=D("1130.00"), kind="spending", category="Food", subcategory=None,
        today=TODAY, now=NOW)
    cash_edits.record(
        store_conn, counted=D("995.00"), expected=D("1000.00"), kind="correction", category=None, subcategory=None,
        today=TODAY, now=NOW)
    inputs = store.load_inputs(store_conn, today=TODAY)
    full = dict(debt.balances(expand(inputs)))
    full["cash"] = queries.month_summary(store_conn, None, today=TODAY).cash_in_hand
    assert (full["alice"], full["cash"], inv_position(store_conn).balance) == (
        D("330.00"), D("995.00"), D("1200.00"))
    got = _balances(store_conn)
    assert (got["alice"], got["cash"]) == (full["alice"], full["cash"])
    assert _rows(store_conn)[0]["fund"]["investment"] == _inv("1000.00", "290.00", "90.00", "0.00")
    assert got["fund"] == inv_position(store_conn).balance


def test_an_atm_withdrawal_and_a_correction_are_in_the_cash_balance(store_conn):
    seed_inv(store_conn, (dataclasses.replace(tx("atm", amount="300.00", day=14), mcc=6011), None, None))
    assert _balances(store_conn)["cash"] == D("1300.00")
    cash_edits.record(
        store_conn, counted=D("1250.00"), expected=D("1300.00"), kind="correction", category=None, subcategory=None,
        today=TODAY, now=NOW)
    assert _balances(store_conn)["cash"] == D("1250.00")


def test_a_cash_movement_dated_after_today_counts_only_from_its_day(store_conn):
    later = tx("later", account_id="cash", amount="50.00", day=3, month=2)
    seed_inv(store_conn, (later, "Food", None))
    assert _balances(store_conn)["cash"] == D("1000.00")
    assert _balances(store_conn, date(2026, 2, 2))["cash"] == D("1000.00")
    assert _balances(store_conn, date(2026, 2, 3))["cash"] == D("950.00")


@pytest.mark.parametrize("account_id,expected", [("alice", "777.00"), ("fund", "777.00")])
def test_a_changed_opening_balance_shows_with_no_rebuild(store_conn, account_id, expected):
    seed_inv(store_conn, opening="100.00")
    store_conn.db.accounts.update_one({"_id": account_id}, {"$set": {"opening_balance": Decimal128("777.00")}})
    assert _balances(store_conn)[account_id] == D(expected)


@pytest.mark.parametrize("cash_from", [None, datetime(2026, 2, 1)], ids=["no start", "starts after today"])
def test_cash_that_has_not_started_has_no_balance(seeded, cash_from):
    seeded.db.accounts.update_one({"_id": "cash"}, {"$set": {"cash_from": cash_from}})
    assert _balances(seeded)["cash"] is None


def _seed_without_cycles(conn, *accounts):
    store.replace_imported(
        conn, owners=(owner(),), accounts=accounts, transactions=(), rules=(), rulings=(), categories=("Debts",),
        fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)


def test_accounts_with_cash_and_no_cycle_are_refused(store_conn):
    cash = dataclasses.replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=D("1000.00"))
    _seed_without_cycles(store_conn, cash)
    with pytest.raises(BuildRefused) as refused:
        transfers.accounts(store_conn, today=TODAY)
    assert str(refused.value) == str(BuildRefused("no open cycle", None))


def test_accounts_with_no_cash_account_and_no_cycle_open(store_conn):
    _seed_without_cycles(store_conn, account("acc1"), debt_account("alice", "Alice", "5.00"))
    assert _balances(store_conn)["alice"] == D("5.00")


_OLD = str(BuildRefused("the stored results are from an older version, run: python -m moneyflow rebuild", None))


def _refusal_of(read, conn):
    with pytest.raises(BuildRefused) as refused:
        read(conn, today=TODAY)
    return str(refused.value)


@pytest.mark.parametrize("read", [transfers.accounts, transfers.listing], ids=["accounts", "transfers"])
def test_results_of_an_older_shape_refuse_the_page(seeded, read):
    seeded.db.build_state.update_one({"_id": "ledger"}, {"$set": {"shape": 1}})
    assert _refusal_of(read, seeded) == _OLD


def test_results_of_an_older_shape_do_not_close_the_cash_edits(seeded):
    seeded.db.build_state.update_one({"_id": "ledger"}, {"$set": {"shape": 1}})
    assert cash_edits.listing(seeded, today=TODAY) == []


@pytest.mark.parametrize("account_id", ["cash", "alice", "fund"])
def test_a_missing_totals_document_refuses_the_accounts(store_conn, account_id):
    seed_inv(store_conn)
    assert store_conn.db.account_totals.delete_one({"_id": account_id}).deleted_count == 1
    assert _refusal_of(transfers.accounts, store_conn) == _OLD


# ---------------------------------------------------------------- a bank row marked as not counted (MF-48/T1)


def test_a_marked_bank_row_leaves_the_investment_and_the_chip_and_its_undo_brings_both_back(store_conn):
    def shown():
        rows = transfers.accounts(store_conn, today=TODAY)["accounts"]
        return chip(store_conn, t.id), {r["id"]: r["balance"] for r in rows}

    seed_inv(store_conn)
    t = record_ok(store_conn, "cash", "fund", "200.00", day=15)
    seed_inv(store_conn, bank("b1", "-200.00", 15, category=None))
    category_edit.set_category(store_conn, "b1", "Investments", "Fund", today=TODAY)
    before, balances = shown()
    assert before == date(2026, 1, 15)

    not_counted.leave_out(store_conn, "b1", "mine", today=TODAY)
    assert shown() == (None, balances | {"fund": balances["fund"] - D("200.00")})

    not_counted.count_again(store_conn, "b1", today=TODAY)
    assert shown() == (before, balances)
