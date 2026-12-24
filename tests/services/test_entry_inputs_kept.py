"""What a remove or a replace of a person or an account keeps: rules that name it, and its stored fields.

The seed and helpers are those of test_entry_inputs.
"""

import pytest

from moneyflow.services import entries
from tests.services.test_change import assert_results_are_a_fresh_build
from tests.services.test_entry_inputs import (
    CASES, a_rule, an_account, conn, do_set, everything, remove, set_, stored,  # noqa: F401  (conn is a fixture)
)

PERSON_RULE = ("person_return", {"description_equals": "no such row"}, {"person": "Bob", "category": "food"})
ACCOUNT_RULE = ("categorize", {"account": "spare"}, {"category": "food"})


@pytest.mark.parametrize("active", [True, False], ids=["active", "inactive"])
@pytest.mark.parametrize(("kind", "key", "named"), [
    ("person", "Bob", PERSON_RULE), ("account", "spare", ACCOUNT_RULE),
], ids=["person", "account"])
def test_what_a_rule_names_is_not_removed(conn, kind, key, named, active):  # noqa: F811
    set_(conn, "person", CASES["person"][1])
    rule_kind, match, result = named
    set_(conn, "rule", a_rule("r-names-it", rule_kind, match, result, priority=5, active=active))
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match=r"\br-names-it\b"):
        remove(conn, kind, key)
    assert everything(conn) == before


def test_a_replaced_account_keeps_its_note(conn):  # noqa: F811
    conn.db.accounts.update_one({"_id": "spare"}, {"$set": {"note": "kept note"}})
    do_set(conn, "account", an_account("spare", name="Other name"))
    found = stored(conn, "account", "spare")
    assert (found["name"], found["note"]) == ("Other name", "kept note")
    assert_results_are_a_fresh_build(conn)


def test_a_replaced_person_keeps_what_set_does_not_take(conn):  # noqa: F811
    kept = {
        "currency": "EUR", "owner": "p", "role": "other", "include": True, "pull": "on-demand",
        "token_env": "X_TOKEN",
    }
    conn.db.accounts.update_one({"_id": "alice"}, {"$set": kept})
    step = stored(conn, "person", "alice")["fx_income_floor_step"]
    conn.db.accounts.update_one({"_id": "alice"}, {"$set": {"fx_income_floor_step": type(step)("7.00")}})
    do_set(conn, "person", {"name": "alice", "opening_balance": "20.00"})
    found = stored(conn, "person", "alice")
    assert str(found["opening_balance"]) == "20.00"
    assert {name: found[name] for name in kept} == kept
    assert str(found["fx_income_floor_step"]) == "7.00"


@pytest.mark.parametrize(("field", "value"), [("currency", "USD"), ("owner", "p")])
def test_currency_and_owner_of_a_used_account_are_refused_by_the_command(conn, field, value):  # noqa: F811
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match=rf"\b{field}\b.*can't change"):
        do_set(conn, "account", an_account("extra", **{field: value}))
    assert everything(conn) == before
