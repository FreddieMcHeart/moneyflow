from datetime import date

import pytest

from moneyflow.core.build import build
from moneyflow.core.model import BuildRefused
from decimal import Decimal

from moneyflow.core.kinds import debt
from tests.core._builders import account, debt_account, debt_ruling, inputs, ruling, tx
from tests.settings_helpers import in_currency
from dataclasses import replace

CATS = frozenset({"Debts", "Fuel"})
ALICE = debt_account("alice", "Alice", "0")


def _build(txs, rulings, debts=(ALICE,), accounts=()):
    ins = inputs(transactions=txs, rulings=rulings, categories=CATS, accounts=(*(accounts or (account(),)), *debts))
    return {(e.transaction_id, e.part): e for e in build(ins)}


def test_debt_lent_is_expense_under_person():
    got = _build((tx(amount="50.00"),), (debt_ruling("t1", "alice", "lent", id="d1"),))[("t1", 0)]
    assert (got.status, got.direction, got.category, got.subcategory) == ("kept", "expense", "Debts", "Alice")
    assert (got.decided_by, got.via, got.amount) == ("ruling:d1", "ruling:d1", -50)


def test_debt_repaid_is_reimbursement():
    txs = (tx("t1", amount="50.00"), tx("t2", amount="30.00", direction="income", day=2))
    got = _build(txs, (debt_ruling("t1", "alice", "lent", id="d1"), debt_ruling("t2", "alice", "repaid", id="d2")))[("t2", 0)]
    assert (got.direction, got.category, got.subcategory, got.amount) == ("reimbursement", "Debts", "Alice", 30)


def test_debt_non_uah_refuses():
    with pytest.raises(BuildRefused):
        _build((tx(currency="USD"),), (debt_ruling("t1", "alice", "lent", id="d1"),), accounts=(account(currency="USD"),))


def test_debt_unknown_person_refuses():
    with pytest.raises(BuildRefused):
        _build((tx(),), (debt_ruling("t1", "bob", "lent", id="d1"),))


def test_debt_unknown_kind_refuses():
    with pytest.raises(BuildRefused):
        _build((tx(),), (debt_ruling("t1", "alice", "gift", id="d1"),))


def test_debt_kind_against_wrong_direction_refuses():
    with pytest.raises(BuildRefused):
        _build((tx(direction="income"),), (debt_ruling("t1", "alice", "lent", id="d1"),))


def test_debt_balance_below_zero_refuses():
    txs = (tx("t1", amount="50.00"), tx("t2", amount="60.00", direction="income", day=2))
    with pytest.raises(BuildRefused):
        _build(txs, (debt_ruling("t1", "alice", "lent", id="d1"), debt_ruling("t2", "alice", "repaid", id="d2")))


def test_debt_balance_is_checked_in_date_order():
    # repaid 60 comes before lent 50 in time: the running balance dips below zero even though the total is fine
    txs = (tx("t2", amount="70.00", day=2), tx("t1", amount="60.00", direction="income", day=1))
    with pytest.raises(BuildRefused):
        _build(txs, (debt_ruling("t1", "alice", "repaid", id="d1"), debt_ruling("t2", "alice", "lent", id="d2")))


def test_debt_opening_balance_covers_a_repayment():
    bob = debt_account("bob", "Bob", "100")
    got = _build((tx(amount="60.00", direction="income"),), (debt_ruling("t1", "bob", "repaid", id="d1"),), debts=(bob,))
    assert got[("t1", 0)].category == "Debts"


def test_category_and_debt_ruling_on_one_entry_refuse():
    with pytest.raises(BuildRefused):
        _build((tx(),), (debt_ruling("t1", "alice", "lent", id="d1"), ruling("c1", "t1", "Fuel")))


def test_debt_repayment_down_to_exactly_zero_is_allowed():
    txs = (tx("t1", amount="50.00"), tx("t2", amount="50.00", direction="income", day=2))
    got = _build(txs, (debt_ruling("t1", "alice", "lent", id="d1"), debt_ruling("t2", "alice", "repaid", id="d2")))
    assert got[("t2", 0)].category == "Debts"


def test_debt_outside_cycle_refuses():
    from tests.core._builders import attribute_ruling

    accounts = (account("acc1"), account("inc", role="income"))
    salary = tx("s", account_id="inc", direction="income", amount="500.00", day=10, hour=9)
    with pytest.raises(BuildRefused, match=r"debt on t1 is outside every budget cycle \(2026-01-02, first cycle starts 2026-01-10\)"):
        _build((salary, tx("t1", amount="50.00", day=2)), (attribute_ruling("s", "2026-01"), debt_ruling("t1", "alice", "lent", id="d1")), accounts=accounts)


def test_debt_inside_cycle_builds():
    from tests.core._builders import attribute_ruling

    accounts = (account("acc1"), account("inc", role="income"))
    salary = tx("s", account_id="inc", direction="income", amount="500.00", day=10, hour=9)
    got = _build((salary, tx("t1", amount="50.00", day=12)), (attribute_ruling("s", "2026-01"), debt_ruling("t1", "alice", "lent", id="d1")), accounts=accounts)
    assert got[("t1", 0)].budget_month == "2026-01"


# MF-36/T1: debts read debt accounts, not people

def _ins(txs, rulings, debts, accounts=None):
    return inputs(transactions=txs, rulings=rulings, categories=CATS, accounts=(*(accounts or (account(),)), *debts))


def _built(txs, rulings, debts, accounts=None):
    try:
        return {(e.transaction_id, e.part): e for e in build(_ins(txs, rulings, debts, accounts))}
    except BuildRefused as exc:
        pytest.fail(f"build refused: {exc.reason}")


def test_t1_debt_ruling_names_a_debt_account_and_refuses_a_bank_or_cash_account():
    got = _built((tx(amount="50.00"),), (debt_ruling("t1", "alice", "lent", id="d1"),), (debt_account("alice"),))[("t1", 0)]
    assert (got.status, got.category) == ("kept", "Debts")
    for not_debt in ("acc1", "cash"):
        accounts = (account(), account("cash", kind="cash", cash_from=date(2026, 1, 1)))
        with pytest.raises(BuildRefused) as refusal:
            build(_ins((tx(amount="50.00"),), (debt_ruling("t1", not_debt, "lent", id="d1"),), (debt_account("alice"),), accounts))
        assert refusal.value.reason == f"debt ruling d1: unknown person {not_debt}"


def test_t1_debts_subcategory_is_the_account_name():
    got = _built((tx(amount="50.00"),), (debt_ruling("t1", "alice", "lent", id="d1"),), (debt_account("alice", "Alice Smith"),))
    assert (got[("t1", 0)].category, got[("t1", 0)].subcategory) == ("Debts", "Alice Smith")


def test_t1_check_balances_message_names_the_person_and_the_balance():
    txs = (tx("t1", amount="50.00"), tx("t2", amount="60.00", direction="income", day=2))
    rulings = (debt_ruling("t1", "alice", "lent", id="d1"), debt_ruling("t2", "alice", "repaid", id="d2"))
    with pytest.raises(BuildRefused) as refusal:
        build(_ins(txs, rulings, (debt_account("alice", "Alice", "0"),)))
    assert refusal.value.reason == "repaid 60.00 is more than Alice owes (50.00 before this row)"


def test_t1_balances_opening_only():
    ins = _ins((), (), (debt_account("alice", "Alice", "100.00"), debt_account("bob", "Bob", "40.50")))
    assert debt.balances(ins) == {"alice": Decimal("100.00"), "bob": Decimal("40.50")}


def test_t1_balances_opening_plus_lent_minus_repaid():
    txs = (tx("t1", amount="50.00"), tx("t2", amount="30.00", direction="income", day=2), tx("t3", amount="5.00", day=3))
    rulings = (debt_ruling("t1", "alice", "lent"), debt_ruling("t2", "alice", "repaid"), debt_ruling("t3", "bob", "lent"))
    ins = _ins(txs, rulings, (debt_account("alice", "Alice", "100.00"), debt_account("bob", "Bob", "0")))
    assert debt.balances(ins) == {"alice": Decimal("120.00"), "bob": Decimal("5.00")}


def test_t1_balances_reads_rulings_as_they_are_in_time_order_without_refusing():
    # repaid 60 on day 1 comes before lent 70 on day 2: check_balances would refuse, balances just reports 10
    txs = (tx("t1", amount="60.00", direction="income", day=1), tx("t2", amount="70.00", day=2))
    rulings = (debt_ruling("t2", "alice", "lent"), debt_ruling("t1", "alice", "repaid"))
    assert debt.balances(_ins(txs, rulings, (debt_account("alice", "Alice", "0"),))) == {"alice": Decimal("10.00")}


def test_t1_debt_accounts_in_inputs_change_no_other_ledger_row():
    txs = (
        tx("t1", amount="50.00"), tx("t2", amount="12.00", day=2), tx("t3", amount="7.00", day=3),
        tx("t4", amount="90.00", direction="income", day=4),
    )
    base = _built(txs, (), ())
    debts = (debt_account("alice", "Alice", "10"), debt_account("bob", "Bob", "0"))
    with_debts = _built(txs, (debt_ruling("t1", "alice", "lent", id="d1"),), debts)
    assert (with_debts[("t1", 0)].category, with_debts[("t1", 0)].subcategory) == ("Debts", "Alice")
    assert {k: v for k, v in with_debts.items() if k[0] != "t1"} == {k: v for k, v in base.items() if k[0] != "t1"}


# MF-54/T2: the code of a refusal


def test_a_repayment_over_the_debt_has_the_code_debt_over():
    txs = (tx("t1", amount="50.00"), tx("t2", amount="60.00", direction="income", day=2))
    rulings = (debt_ruling("t1", "alice", "lent", id="d1"), debt_ruling("t2", "alice", "repaid", id="d2"))
    with pytest.raises(BuildRefused) as refusal:
        build(_ins(txs, rulings, (ALICE,)))
    assert (refusal.value.code, refusal.value.transaction_id) == ("debt_over", "t2")


def test_a_debt_outside_every_cycle_has_the_code_not_in_a_month():
    from tests.core._builders import attribute_ruling

    accounts = (account("acc1"), account("inc", role="income"))
    salary = tx("s", account_id="inc", direction="income", amount="500.00", day=10, hour=9)
    rulings = (attribute_ruling("s", "2026-01"), debt_ruling("t1", "alice", "lent", id="d1"))
    with pytest.raises(BuildRefused) as refusal:
        build(_ins((salary, tx("t1", amount="50.00", day=2)), rulings, (ALICE,), accounts))
    assert (refusal.value.code, refusal.value.transaction_id) == ("not_in_a_month", "t1")


def test_a_refusal_with_no_code_has_none_and_no_group():
    with pytest.raises(BuildRefused) as refusal:
        build(_ins((tx(amount="50.00"),), (debt_ruling("t1", "nobody", "lent", id="d1"),), (ALICE,)))
    assert (refusal.value.code, refusal.value.group) == (None, ())


# ---------------------------------------------------------------- the base currency (MF-50/T3)

EUR = in_currency("EUR")
ALICE_EUR = replace(ALICE, currency="EUR")


def _eur_build(txs, rulings, accounts):
    ins = inputs(transactions=txs, rulings=rulings, categories=CATS, accounts=accounts, settings=EUR)
    try:
        return {e.transaction_id: e for e in build(ins)}
    except BuildRefused as refusal:
        pytest.fail(f"refused: {refusal.reason}")


def test_a_debt_in_the_base_currency_works():
    got = _eur_build(
        (tx(currency="EUR", amount="50.00"),), (debt_ruling("t1", "alice", "lent", id="d1"),),
        (account(currency="EUR"), ALICE_EUR))["t1"]
    assert (got.category, got.subcategory, got.amount_uah) == ("Debts", "Alice", Decimal("-50.00"))


def test_a_debt_in_uah_is_refused_with_a_base_of_eur():
    ins = inputs(
        transactions=(tx(),), rulings=(debt_ruling("t1", "alice", "lent", id="d1"),), categories=CATS,
        accounts=(account(), ALICE_EUR), settings=EUR)
    with pytest.raises(BuildRefused, match="debts are EUR only"):
        build(ins)


def test_with_a_base_of_uah_the_refusal_of_a_debt_reads_as_before():
    with pytest.raises(BuildRefused) as caught:
        _build((tx(currency="USD"),), (debt_ruling("t1", "alice", "lent", id="d1"),), accounts=(account(currency="USD"),))
    assert caught.value.reason == "debt on a USD transaction, debts are UAH only"
