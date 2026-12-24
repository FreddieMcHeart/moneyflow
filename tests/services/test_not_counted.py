"""The refusal table of MF-48 spec section 3, on the store. Mock data only."""

import pytest

from moneyflow.core.model import BuildRefused
from moneyflow.services import not_counted
from moneyflow.storage import store
from tests.core._builders import TODAY
from tests.services import test_cash_edits, test_transfers
from tests.services.not_counted_seed import MARK, plant_ruling, seed, written

ALREADY = "already not counted"
NOT_POSSIBLE = "this transaction can't be left out"
MONTH = "this income is set as the income of 2026-01, it can't be left out"
# in the order the kinds are looked up
KINDS = (("split", "split"), ("reimbursement", "reimbursement"), ("debt", "debt"), ("white_card", "white-card"),
         ("counted_on", "counted-on"))


def _entry_text(kind):
    return f"this transaction has a {kind} entry, remove that first"


@pytest.fixture
def seeded(store_conn):
    seed(store_conn)
    return store_conn


def _refused(conn, transaction_id, text):
    before = written(conn)
    with pytest.raises(store.CannotLeaveOut) as refusal:
        not_counted.leave_out(conn, transaction_id, "mine", today=TODAY)
    assert str(refusal.value) == text
    assert written(conn) == before


def _plant_kind(conn, transaction_id, kind):
    plant_ruling(conn, f"{kind}:{transaction_id}", transaction_id, kind, {})


def _plant_mark(conn, transaction_id):
    plant_ruling(conn, MARK + transaction_id, transaction_id, "exclude", {"reason": "not-counted", "note": "old"})


def test_an_unknown_transaction_is_refused(seeded):
    before = written(seeded)
    with pytest.raises(store.NoSuchTransaction):
        not_counted.leave_out(seeded, "nope", "mine", today=TODAY)
    assert written(seeded) == before


def test_a_marked_row_is_already_not_counted(seeded):
    _plant_mark(seeded, "t2")
    _refused(seeded, "t2", ALREADY)


@pytest.mark.parametrize(("transaction_id", "reason"), [("t3", "hold"), ("t7", "account-not-included")])
def test_a_row_excluded_for_another_reason_names_it(seeded, transaction_id, reason):
    _refused(seeded, transaction_id, f"this transaction is already not counted: {reason}")


@pytest.mark.parametrize(("kind", "named"), KINDS, ids=[k for k, _ in KINDS])
def test_a_row_with_an_entry_of_a_kind_names_it(seeded, kind, named):
    _plant_kind(seeded, "t2", kind)
    _refused(seeded, "t2", _entry_text(named))


def test_an_income_with_a_month_is_refused_naming_the_month(seeded):
    _refused(seeded, "salary", MONTH)


@pytest.mark.parametrize("transaction_id", ["m1", "t4"], ids=["manual", "import-ruled"])
def test_a_manual_or_import_ruled_row_cannot_be_left_out(seeded, transaction_id):
    _refused(seeded, transaction_id, NOT_POSSIBLE)


def test_a_cash_edit_row_cannot_be_left_out(store_conn):
    test_cash_edits.seed(store_conn)
    test_cash_edits.made(store_conn, "700.00", kind="spending", category="Food", subcategory="Cafe")
    [row] = [e for e in store.load_ledger(store_conn) if e.account_id == "cash"]
    _refused(store_conn, row.transaction_id, NOT_POSSIBLE)


def test_a_transfer_row_cannot_be_left_out(store_conn):
    test_transfers.seed(store_conn)
    test_transfers.record(store_conn, "cash", "alice", "100.00")
    [row] = [e for e in store.load_ledger(store_conn) if e.account_id == "cash"]
    _refused(store_conn, row.transaction_id, NOT_POSSIBLE)


# ---------------------------------------------------------------- where two rows of the table apply


def test_already_marked_comes_before_the_kinds(seeded):
    _plant_mark(seeded, "t2")
    _plant_kind(seeded, "t2", "split")
    _refused(seeded, "t2", ALREADY)


def test_excluded_comes_before_the_kinds(seeded):
    _plant_kind(seeded, "t3", "split")
    _refused(seeded, "t3", "this transaction is already not counted: hold")


@pytest.mark.parametrize(("first", "second"), list(zip(KINDS, KINDS[1:])), ids=[k for k, _ in KINDS[:-1]])
def test_the_kinds_are_looked_up_in_order(seeded, first, second):
    _plant_kind(seeded, "t2", second[0])
    _plant_kind(seeded, "t2", first[0])
    _refused(seeded, "t2", _entry_text(first[1]))


def test_the_kinds_come_before_the_month(seeded):
    _plant_kind(seeded, "salary", "counted_on")
    _refused(seeded, "salary", _entry_text("counted-on"))


def test_a_transaction_with_one_part_excluded_is_not_already_not_counted(seeded):
    _plant_kind(seeded, "t2", "split")
    part = seeded.db.ledger_entries.find_one({"transaction_id": "t2"})
    seeded.db.ledger_entries.insert_one({**part, "_id": "t2#gift", "part": "gift", "status": "excluded", "reason": "hold"})
    _refused(seeded, "t2", _entry_text("split"))


def test_the_write_refuses_a_row_that_changed_since_the_check(seeded):
    _plant_mark(seeded, "t2")
    before = written(seeded)
    with pytest.raises(store.CannotLeaveOut, match=ALREADY), seeded.client.start_session() as session, session.start_transaction():
        store.set_not_counted(seeded, "t2", "mine", session=session)
    assert written(seeded) == before


# ---------------------------------------------------------------- the build and the undo


def test_a_refusal_of_the_build_passes_its_reason_through(seeded, monkeypatch):
    def refuse(inputs):
        raise BuildRefused("mock refusal", None)

    monkeypatch.setattr("moneyflow.core.build.build", refuse)
    before = written(seeded)
    with pytest.raises(BuildRefused, match="mock refusal"):
        not_counted.leave_out(seeded, "t2", "mine", today=TODAY)
    assert written(seeded) == before


def test_undo_on_an_unknown_transaction_is_refused(seeded):
    with pytest.raises(store.NoSuchTransaction):
        not_counted.count_again(seeded, "nope", today=TODAY)


@pytest.mark.parametrize("transaction_id", ["t2", "t3"], ids=["kept", "excluded-by-another-ruling"])
def test_undo_with_no_operator_mark_is_refused(seeded, transaction_id):
    before = written(seeded)
    with pytest.raises(store.Counted):
        not_counted.count_again(seeded, transaction_id, today=TODAY)
    assert written(seeded) == before
