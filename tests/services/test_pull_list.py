"""`pull_list`: the accounts for the download scripts, in the shape of their accounts.yaml (MF-48/T5). Synthetic data."""

import dataclasses
import json
from datetime import date
from decimal import Decimal

import pytest

from moneyflow.services.pull_list import pull_list
from moneyflow.storage import store
from tests.core._builders import account, debt_account, investment_account, owner, tx
from tests.store_rows import insert_row


@pytest.fixture
def conn(store_conn):
    cash = dataclasses.replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=Decimal("1.00"))
    store.replace_imported(
        store_conn,
        owners=(owner(counterparty_strings=("orig", "o. r.")), owner("p", budget=False, counterparty_strings=("partner",))),
        accounts=(
            dataclasses.replace(account("zeta", currency="USD"), owner="p", include=False, pull="on-demand",
                                token_env="P_TEST_TOKEN", name="Zeta card"),
            dataclasses.replace(account("acc1", role="income"), pull="always", token_env="O_TEST_TOKEN"),
            dataclasses.replace(account("hand"), pull="never"),
            cash, debt_account(), investment_account(),
        ),
        transactions=(tx("late", day=9, month=2), tx("early", day=3)),
        rules=(), rulings=(), categories=("food",), fx_rates=(), category_colours={})
    return store_conn


def listed(conn) -> dict:
    result = pull_list(conn)
    assert set(result) == {"owners", "budget_owner", "accounts"}
    return result


def by_id(conn) -> dict:
    return {a["id"]: a for a in listed(conn)["accounts"]}


def test_owners_and_the_budget_owner(conn):
    result = listed(conn)
    assert result["budget_owner"] == "o"
    assert result["owners"] == {
        "o": {"display": "o", "counterparty_strings": ["orig", "o. r."]},
        "p": {"display": "p", "counterparty_strings": ["partner"]},
    }


def test_only_bank_and_cash_accounts_sorted_by_id(conn):
    assert [a["id"] for a in listed(conn)["accounts"]] == ["acc1", "cash", "hand", "zeta"]


def test_an_account_has_its_stored_fields(conn):
    assert by_id(conn)["zeta"] == {
        "id": "zeta", "name": "Zeta card", "currency": "USD", "owner": "p", "role": "main", "include": False,
        "token_env": "P_TEST_TOKEN", "type": "bank", "pull": "on-demand", "last_date": None,
    }


def test_the_type_is_manual_when_there_is_no_token_name(conn):
    assert {i: (a["type"], a["token_env"]) for i, a in by_id(conn).items()} == {
        "acc1": ("bank", "O_TEST_TOKEN"), "cash": ("manual", None), "hand": ("manual", None),
        "zeta": ("bank", "P_TEST_TOKEN"),
    }


def test_pull_is_as_stored(conn):
    assert {i: a["pull"] for i, a in by_id(conn).items()} == {
        "acc1": "always", "cash": "never", "hand": "never", "zeta": "on-demand"}


def test_last_date_is_the_newest_row_or_null(conn):
    assert {i: a["last_date"] for i, a in by_id(conn).items()} == {
        "acc1": "2026-02-09", "cash": None, "hand": None, "zeta": None}


def test_last_date_is_of_a_bank_row_not_of_one_added_by_hand(store_conn, conn):
    """The next pull starts there: a later row added by hand would make it skip the bank's rows."""
    insert_row(store_conn, "transactions", dataclasses.asdict(tx("hand1", day=20, month=2, source="manual")))
    assert by_id(conn)["acc1"]["last_date"] == "2026-02-09"


def test_it_prints_as_json(conn):
    result = listed(conn)
    assert json.loads(json.dumps(result)) == result
